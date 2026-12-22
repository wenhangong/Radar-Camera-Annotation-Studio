"""Serve the editor, verified media, and journal API on IPv4 loopback."""
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import sqlite3
from urllib.parse import urlsplit

from .common import encode, require
from .dataset import load, safe
from .demo import demo
from .export import files, package
from .store import Store

HERE = Path(__file__).resolve().parent
ASSETS = {"index.html":"text/html", "style.css":"text/css", "app.js":"text/javascript",
          "viewer.js":"text/javascript", "shortcuts.js":"text/javascript"}


class Server(ThreadingHTTPServer):
    request_queue_size = 64
    daemon_threads = True

    def __init__(self, ds, port):
        self.ds = ds
        self.store = Store(ds)
        self.static = encode(dict(dataset=ds.dataset, voyage=ds.voyage, member=ds.member,
                                  demo=ds.demo, snapshot=ds.snapshot, frames=ds.frames))
        super().__init__(("127.0.0.1", port), Handler)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, data, mime="application/json", status=200, name=""):
        if not isinstance(data, bytes):
            data = encode(data)
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; "
                         "object-src 'none'; base-uri 'none'; form-action 'none'")
        if name:
            self.send_header("Content-Disposition", f'attachment; filename="{name}"')
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def allowed(self):
        host = self.headers.get("Host", "")
        return (host in {f"{h}:{self.server.server_port}" for h in ("localhost", "127.0.0.1")}
                and self.headers.get("Origin") in (None, "http://" + host))

    def do_GET(self):
        if not self.allowed():
            return self.reply({"error":"Use the local application"}, status=403)
        try:
            self.route()
        except (BrokenPipeError, ConnectionResetError):
            pass
        except (ValueError, KeyError, OSError):
            self.reply({"error":"Unavailable or changed source"}, status=404)

    def route(self):
        srv = self.server
        ds = srv.ds
        path = urlsplit(self.path).path
        asset = path[1:] or "index.html"
        if asset in ASSETS:
            return self.reply(safe(HERE / "web", asset).read_bytes(), ASSETS[asset]+"; charset=utf-8")
        if path == "/api/frames":
            return self.reply(srv.static)
        if path == "/api/state":
            return self.reply(srv.store.load())
        m = re.fullmatch(r"/image/([a-f0-9]{64})/(camera|radar)/([0-9]{4})", path)
        if m:
            snap, sensor, g = m.groups()
            require(snap == ds.snapshot and g in ds.rows, "Unknown image")
            return self.reply(ds.image(g, sensor), "image/svg+xml" if ds.demo else "image/png")
        if path.startswith("/export/"):
            name = path.removeprefix("/export/")
            contents = files(ds, srv.store.load(True))
            if name == "all.zip":
                return self.reply(package(contents), "application/zip", name="studio.zip")
            return self.reply(contents[name], "text/csv" if name.endswith(".csv") else "application/json",
                              name=name)
        self.reply({"error":"Unknown route"}, status=404)

    def do_POST(self):
        if not self.allowed():
            return self.reply({"error":"Use the local application"}, status=403)
        try:
            require(self.path == "/api/edit" and self.headers.get_content_type() == "application/json",
                    "Invalid request")
            size = int(self.headers["Content-Length"])
            require(0 < size <= 128 * 1024 * 1024, "Invalid request size")
            data = json.loads(self.rfile.read(size))
            self.reply(self.server.store.write(data))
        except (BrokenPipeError, ConnectionResetError):
            pass
        except (ValueError, TypeError, KeyError, AttributeError, IndexError, OverflowError) as exc:
            self.reply(dict(error=str(exc)), status=409)
        except (sqlite3.Error, OSError):
            self.reply(dict(error="Journal write failed. Check free space and permissions."), status=503)


def main():
    parser = argparse.ArgumentParser(description="Personal radar and camera annotation studio")
    parser.add_argument("--port", type=int, default=8798)
    parser.add_argument("--background", action="store_true", help="Detach after the listener is ready")
    parser.add_argument("--data-root", type=Path, help="Read-only folder with camera JSON and paired CSV")
    parser.add_argument("--media-root", type=Path, help="Read-only member folder containing camera/")
    parser.add_argument("--matches", type=Path, help="Optional CSV file with radar suggestions")
    parser.add_argument("--frames", help="Inclusive source key range, e.g. 0347:0407")
    for option in ("dataset", "voyage", "member"):
        parser.add_argument("--" + option)
    args = parser.parse_args()
    if args.data_root:
        if not (args.dataset and args.voyage and args.member):
            parser.error("Supply --dataset, --voyage and --member with --data-root")
        ds = load(args.data_root, args.dataset, args.voyage, args.member,
                  args.media_root, args.matches, args.frames)
    else:
        if any(v for k, v in vars(args).items() if k != "port"):
            parser.error("Missing --data-root")
        ds = demo()
    folder = HERE.parent / "data"
    require(folder.resolve() == folder, "Refusing redirected output")
    folder.mkdir(mode=0o700, exist_ok=True)
    ds.db = folder / (ds.snapshot + ".sqlite3")
    for f in folder.glob(ds.db.name+"*"):
        require(f.resolve() == f and f.is_file() and f.stat().st_nlink == 1, "Unsafe journal path")
    with Server(ds, args.port) as app:
        print(f"Radar–Camera Studio · {ds.dataset}/{ds.voyage}/{ds.member} · {len(ds.frames)} frames"
              f" · http://localhost:{app.server_port}/ · {ds.db}", flush=True)
        try:
            app.serve_forever()
        except KeyboardInterrupt:
            pass
