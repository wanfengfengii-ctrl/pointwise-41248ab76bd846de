from contextlib import contextmanager
from http.client import HTTPConnection, HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from inspect import signature
import json
from threading import Thread
from urllib.parse import urlsplit

from screening_store import Problem, connect, initialize, pack


class Unreachable(Exception):
    pass


class LocalClient:
    def __init__(self, url):
        address = urlsplit(url)
        if (address.scheme != 'http' or address.hostname != '127.0.0.1'
                or address.username is not None or address.password is not None
                or address.path not in ('', '/') or address.query or address.fragment
                or not address.port):
            raise ValueError('expected http://127.0.0.1:<port>')
        self.port = address.port

    def call(self, route, payload):
        connection = HTTPConnection('127.0.0.1', self.port, timeout=2)
        try:
            connection.request('POST', route, pack(payload).encode('utf-8'),
                               {'Content-Type': 'application/json'})
            response = connection.getresponse()
            http_status = response.status
            reply = json.loads(response.read())
        except (OSError, HTTPException, ValueError) as exc:
            raise Unreachable(f'no usable response for {route}') from exc
        finally:
            connection.close()
        if isinstance(reply, dict):
            if http_status == 200 and reply.get('ok') is True and 'result' in reply:
                return reply['result']
            if http_status in (400, 404, 409) and reply.get('ok') is False:
                error = reply.get('error')
                if isinstance(error, dict) and isinstance(error.get('code'), str):
                    raise Problem(error['code'], error.get('message', error['code']))
        raise Unreachable(f'invalid response for {route}')


class JsonHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    def read_body(self):
        try:
            size = int(self.headers.get('Content-Length', '0'))
            if size <= 0:
                raise ValueError('empty body')
            body = json.loads(self.rfile.read(size).decode('utf-8'))
        except (ValueError, RecursionError) as exc:
            raise Problem('invalid', 'a JSON object is required') from exc
        if not isinstance(body, dict):
            raise Problem('invalid', 'a JSON object is required')
        return body

    def do_POST(self):
        try:
            action = self.server.routes.get(self.path)
            if action is None:
                raise Problem('not_found', 'unknown endpoint')
            body = self.read_body()
            with connect(self.server.db_path) as db:
                try:
                    bound = signature(action).bind(db, **body)
                except TypeError as exc:
                    raise Problem('invalid', str(exc)) from exc
                result = action(*bound.args, **bound.kwargs)
        except Problem as exc:
            http_status = {'invalid': 400, 'not_found': 404}.get(exc.code, 409)
            self.send_json(http_status, {'ok': False, 'error': {
                'code': exc.code, 'message': str(exc)}})
        else:
            self.send_json(200, {'ok': True, 'result': result})

    def send_json(self, status, payload):
        data = pack(payload).encode('utf-8')
        try:
            self.send_response(status)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Content-Length', str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True


def bind_server(db_path, schema, port, handler, routes):
    initialize(db_path, schema)
    server = ThreadingHTTPServer(('127.0.0.1', port), handler)
    server.db_path = db_path
    server.routes = routes
    return server


def server_url(server):
    return f'http://127.0.0.1:{server.server_port}'


@contextmanager
def running_server(server):
    thread = Thread(target=server.serve_forever, kwargs={'poll_interval': 0.05})
    thread.start()
    try:
        yield server
    finally:
        server.shutdown()
        server.server_close()
        thread.join()
