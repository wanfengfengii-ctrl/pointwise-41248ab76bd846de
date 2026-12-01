import argparse
from pathlib import Path

from console.http import ConsoleHandler, serve_console
from projection.http import serve_projection
from screening_http import running_server, server_url


class VenueHandler(ConsoleHandler):
    def do_GET(self):
        if self.path != "/health":
            self.send_error(404)
            return
        self.send_json(200, {"ok": True, "result": {"projection_url": self.server.projection_url}})


def main():
    parser = argparse.ArgumentParser(description="Run the screening console and projection API")
    parser.add_argument("--host", choices=("127.0.0.1",), default="127.0.0.1")
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--directory", type=Path, default=Path("."))
    args = parser.parse_args()

    with running_server(serve_projection(args.directory / "live.sqlite3", 0)) as projection:
        projection_url = server_url(projection)
        with serve_console(args.directory / "console.sqlite3", projection_url, args.port) as console:
            console.RequestHandlerClass = VenueHandler
            console.projection_url = projection_url
            print(f"console={server_url(console)} projection={projection_url}", flush=True)
            try:
                console.serve_forever()
            except KeyboardInterrupt:
                return


if __name__ == "__main__":
    main()
