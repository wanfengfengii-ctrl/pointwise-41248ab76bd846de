from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from console.http import serve_console
from projection.http import ProjectionHandler, serve_projection
from screening_http import LocalClient, running_server, server_url
from screening_store import Problem, pack


class FaultProjectionHandler(ProjectionHandler):
    def do_POST(self):
        if self.path in self.server.blocked:
            self.close_connection = True
            return
        super().do_POST()

    def send_json(self, status, payload):
        if status == 200 and self.path in self.server.drop_once:
            self.server.drop_once.remove(self.path)
            self.close_connection = True
            return
        super().send_json(status, payload)


class Venue:
    def __init__(self, test):
        self.storage = TemporaryDirectory(prefix='screening-test-')
        test.addCleanup(self.storage.cleanup)
        self.root = Path(self.storage.name)
        self.blocked = set()
        self.drop_once = set()
        self.console_stack = ExitStack()
        self.projection_stack = ExitStack()
        test.addCleanup(self.close)
        self.reopen()

    def close(self):
        self.stop_console()
        self.projection_stack.close()

    def stop_console(self):
        self.console_stack.close()

    def start_console(self):
        server = serve_console(self.root / 'console.db', self.projection_url, 0)
        self.console_stack.enter_context(running_server(server))
        self.console_client = LocalClient(server_url(server))

    def reopen(self):
        self.close()
        server = serve_projection(self.root / 'projection.db', 0)
        server.RequestHandlerClass = FaultProjectionHandler
        server.blocked = self.blocked
        server.drop_once = self.drop_once
        self.projection_stack.enter_context(running_server(server))
        self.projection_url = server_url(server)
        self.projection_client = LocalClient(self.projection_url)
        self.start_console()

    def c(self, path, **body):
        return self.console_client.call(path, body)

    def p(self, path, **body):
        return self.projection_client.call(path, body)

    def edition(self, dialogue=((4, 6),), window=(2, 4), script='桥下灯影缓缓亮起。'):
        self.c('/film/register', film_id='F', duration=8)
        return self.c('/release', film_id='F', dialogue=dialogue, narrations=[
            {'script_id': 'AD1', 'text': script, 'start_window': window, 'length': 2},
            {'script_id': 'AD2', 'text': '孩子举起灯笼。', 'start_window': [6, 7],
             'length': 1, 'required': False},
        ])

    def approve(self, edition_id):
        self.c('/preview', edition_id=edition_id, script_id='AD1')
        return self.c('/approve', edition_id=edition_id)['approval_id']

    def open(self, screening_id='S', edition=None, rewind_enabled=None):
        if edition is None:
            edition = self.edition()
        approval = self.approve(edition['edition_id'])
        body = {'approval_id': approval, 'screening_id': screening_id}
        if rewind_enabled is not None:
            body['rewind_enabled'] = rewind_enabled
        return self.c('/open', **body)

    def open_rewind(self, screening_id='S', edition=None):
        return self.open(screening_id, edition, rewind_enabled=True)

    def order(self, cue_id='Q1', script_id='AD1', screening_id='S'):
        return self.c('/order', screening_id=screening_id, cue_id=cue_id, script_id=script_id)

    def calibrate(self, offsets, evidence_id='rough', screening_id='S'):
        return self.p('/calibrate', screening_id=screening_id, evidence_id=evidence_id, offsets=offsets)

    def tick(self, beat, cue_id=None, screening_id='S'):
        return self.p('/tick', screening_id=screening_id, local_beat=beat, cue_id=cue_id)

    def rewind(self, rewind_id, target_film_beat, screening_id='S'):
        return self.p('/rewind', screening_id=screening_id, rewind_id=rewind_id,
                      target_film_beat=target_film_beat)

    def scene(self, screening_id='S'):
        return self.p('/internal/screening', screening_id=screening_id)

    def playout(self, cue_id='Q1', screening_id='S'):
        return self.p('/internal/result', screening_id=screening_id, cue_id=cue_id)

    def status(self, cue_id='Q1', screening_id='S'):
        return self.c('/status', screening_id=screening_id, cue_id=cue_id)

    def seal(self, screening_id='S'):
        return self.c('/seal', screening_id=screening_id)


class VenueTest(unittest.TestCase):
    def setUp(self):
        self.venue = Venue(self)

    def assert_problem(self, code, function, *args, **kwargs):
        with self.assertRaises(Problem) as raised:
            function(*args, **kwargs)
        self.assertEqual(raised.exception.code, code)
        return raised.exception.code


def scenario(case_id, input_data, expected, actual, downstream_expected, downstream_actual, paths, oracle):
    print('POINTWISE_SCENARIO ' + pack({
        'case_id': case_id, 'input': input_data, 'expected': expected, 'actual': actual,
        'downstream_expected': downstream_expected, 'downstream_actual': downstream_actual,
        'code_paths': paths, 'oracle': oracle,
    }))
