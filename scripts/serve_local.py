#!/usr/bin/env python3
"""serve_local.py - serve the built app and proxy /api on ONE origin.

Why: the built app uses base /foil-cfd-site/. A public HTTPS page (GitHub Pages)
cannot call a local http solver because of mixed-content and Private Network
Access rules. Serving the files and proxying /api from the same http origin makes
the browser treat the solver as same-origin: no CORS, no PNA prompt, no mixed
content.

usage:
  python3 scripts/serve_local.py --listen 127.0.0.1:4399 \
      --dist dist --base /foil-cfd-site/ --api http://127.0.0.1:8002

Bind to loopback by default. Use --listen <tailnet-ip>:<port> only for a
WireGuard/Tailscale address, never 0.0.0.0.
"""
from __future__ import annotations

import argparse
import http.server
import mimetypes
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path


PROXY_TIMEOUT = float(os.environ.get("FOIL_PROXY_TIMEOUT", "1800"))


class Server(http.server.ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address, handler, *, dist: Path, base: str, api: str):
        super().__init__(address, handler)
        self.dist = dist
        self.base = base if base.endswith("/") else base + "/"
        self.api = api.rstrip("/")


class Handler(http.server.BaseHTTPRequestHandler):
    server: Server

    def log_message(self, fmt: str, *args) -> None:
        sys.stderr.write("[serve_local] " + (fmt % args) + "\n")

    def _send(self, code: int, body: bytes, ctype: str, extra: dict | None = None) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for key, value in (extra or {}).items():
            self.send_header(key, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _proxy(self) -> None:
        length = int(self.headers.get("content-length", "0") or 0)
        body = self.rfile.read(length) if length else None
        target = self.server.api + self.path
        req = urllib.request.Request(target, data=body, method=self.command)
        for key in ("content-type", "accept", "range"):
            value = self.headers.get(key)
            if value:
                req.add_header(key, value)
        try:
            resp = urllib.request.urlopen(req, timeout=PROXY_TIMEOUT)
            code, data = resp.status, resp.read()
            ctype = resp.headers.get("content-type", "application/json")
        except urllib.error.HTTPError as exc:
            code, data = exc.code, exc.read()
            ctype = exc.headers.get("content-type", "application/json")
        except Exception as exc:  # noqa: BLE001 - surface the transport error
            code, data, ctype = 502, str(exc).encode(), "text/plain; charset=utf-8"
        self._send(code, data, ctype)

    def _static(self) -> None:
        path = self.path.split("?", 1)[0].split("#", 1)[0]
        base = self.server.base
        if path == "/":
            rel = "index.html"
        else:
            if not path.startswith(base):
                self._send(404, b"Not found. Try " + base.encode(), "text/plain")
                return
            rel = path[len(base):] or "index.html"
        root = self.server.dist.resolve()
        fp = (root / rel).resolve()
        if root not in fp.parents and fp != root:
            self._send(403, b"Forbidden", "text/plain")
            return
        if not fp.is_file():
            if "." in Path(rel).name:
                self._send(404, b"Not found", "text/plain")
                return
            fp = root / "index.html"  # single-page-app route
        try:
            data = fp.read_bytes()
        except OSError:
            self._send(404, b"Not found", "text/plain")
            return
        ctype = mimetypes.guess_type(str(fp))[0] or "application/octet-stream"
        self._send(200, data, ctype)

    def _route(self) -> None:
        if self.path.startswith("/api/"):
            self._proxy()
        elif self.command in ("GET", "HEAD"):
            self._static()
        else:
            self._send(405, b"Method not allowed", "text/plain")

    do_GET = _route
    do_HEAD = _route
    do_POST = _route
    do_OPTIONS = _route


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dist", default="dist", help="built site directory")
    parser.add_argument("--base", default="/foil-cfd-site/", help="URL base path")
    parser.add_argument("--api", default="http://127.0.0.1:8002", help="backend origin")
    parser.add_argument("--listen", default="127.0.0.1:4399", help="host:port to bind")
    args = parser.parse_args(argv)

    dist = Path(args.dist).resolve()
    if not (dist / "index.html").is_file():
        sys.stderr.write(f"[serve_local] no build at {dist}/index.html; run npm run build\n")
        return 2

    host, _, port_text = args.listen.rpartition(":")
    host = host or "127.0.0.1"
    try:
        port = int(port_text)
    except ValueError:
        sys.stderr.write(f"[serve_local] bad --listen {args.listen!r}\n")
        return 2

    server = Server((host, port), Handler, dist=dist, base=args.base, api=args.api)
    url = f"http://{host}:{port}{server.base}"
    sys.stderr.write(f"[serve_local] serving {dist} at {url}\n")
    sys.stderr.write(f"[serve_local] proxying /api -> {server.api}\n")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        sys.stderr.write("\n[serve_local] stopped\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
