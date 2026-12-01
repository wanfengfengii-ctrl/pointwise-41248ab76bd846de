import argparse

from projection.admission import accept_handoff
from projection.calibration import calibrate
from projection.clock import describe_live_screening, install_screening
from projection.playout import get_playout_result, read_final_screening, tick
from projection.rewind import rewind
from screening_http import JsonHandler, bind_server
from screening_store import PROJECTION_SCHEMA


class ProjectionHandler(JsonHandler):
    server_version = 'ScreeningProjection/1'


def serve_projection(db_path, port=8766):
    routes = {
        '/calibrate': calibrate, '/tick': tick, '/rewind': rewind,
        '/internal/install': install_screening, '/internal/screening': describe_live_screening,
        '/internal/accept': accept_handoff, '/internal/result': get_playout_result,
        '/internal/final': read_final_screening,
    }
    return bind_server(db_path, PROJECTION_SCHEMA, port, ProjectionHandler, routes)


def main(argv=None):
    parser = argparse.ArgumentParser(description='Accessible screening projection endpoint')
    parser.add_argument('--db', required=True)
    parser.add_argument('--port', type=int, default=8766)
    args = parser.parse_args(argv)
    with serve_projection(args.db, args.port) as server:
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            return 0
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
