import argparse

from closeout.readback import read
from closeout.seal import seal
from console.dispatch import order
from console.reconcile import status
from program.drafts import get_draft, save_draft
from program.films import get_film, register_film
from program.releases import get_edition, release
from program.seed import seed_sample_catalog
from rehearsal.approval import approve_edition
from rehearsal.preview import preview
from rehearsal.sessions import open_screening
from screening_http import JsonHandler, LocalClient, bind_server
from screening_store import CONSOLE_SCHEMA, Problem, connect, initialize, pack


class ConsoleHandler(JsonHandler):
    server_version = 'ScreeningConsole/1'


class ProjectionClient(LocalClient):
    def install(self, screening_id, edition, rewind_enabled=False):
        return self.call('/internal/install', {'screening_id': screening_id, 'edition': edition,
                                               'rewind_enabled': rewind_enabled})

    def accept(self, cue):
        return self.call('/internal/accept', cue)

    def playout(self, screening_id, cue_id):
        return self.call('/internal/result', {'screening_id': screening_id, 'cue_id': cue_id})

    def final(self, screening_id):
        return self.call('/internal/final', {'screening_id': screening_id})


def serve_console(db_path, projection_url, port=8765):
    projection = ProjectionClient(projection_url)

    def register(db, film_id, duration):
        return register_film(db, film_id, duration)

    def edit(db, draft_id, film_id, dialogue, narrations):
        return save_draft(db, draft_id, film_id, dialogue, narrations)

    def publish(db, film_id, dialogue, narrations):
        return release(db, film_id, dialogue, narrations)

    def open_session(db, approval_id, screening_id, rewind_enabled=False):
        return open_screening(db, approval_id, screening_id, projection.install, rewind_enabled)

    def place_order(db, screening_id, cue_id, script_id):
        return order(db, screening_id, cue_id, script_id, projection)

    def cue_status(db, screening_id, cue_id):
        return status(db, screening_id, cue_id, projection)

    def close(db, screening_id):
        return seal(db, screening_id, projection)

    routes = {
        '/film/register': register, '/film': get_film, '/draft/save': edit, '/draft': get_draft,
        '/release': publish, '/edition': get_edition, '/seed': seed_sample_catalog,
        '/preview': preview, '/approve': approve_edition, '/open': open_session,
        '/order': place_order, '/status': cue_status, '/seal': close, '/read': read,
    }
    return bind_server(db_path, CONSOLE_SCHEMA, port, ConsoleHandler, routes)


def main(argv=None):
    parser = argparse.ArgumentParser(description='Accessible screening console')
    commands = parser.add_subparsers(dest='command', required=True)
    server_parser = commands.add_parser('serve')
    server_parser.add_argument('--db', required=True)
    server_parser.add_argument('--port', type=int, default=8765)
    server_parser.add_argument('--projection', required=True)
    seed_parser = commands.add_parser('seed')
    seed_parser.add_argument('--db', required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == 'seed':
            initialize(args.db, CONSOLE_SCHEMA)
            with connect(args.db) as db:
                print(pack(seed_sample_catalog(db)))
        else:
            with serve_console(args.db, args.projection, args.port) as server:
                server.serve_forever()
    except (Problem, ValueError) as exc:
        parser.exit(1, f'{exc}\n')
    except KeyboardInterrupt:
        return 0
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
