"""``aaslint gui``: a small localhost web interface on top of the CLI.

The backend adds no linter logic. Every endpoint either calls the CLI
(``python -m aaslint … --json``, no shell) in the project folder or reads and
writes files that the CLI uses anyway. The page itself is static
(``static/``, vanilla JS, one module per tab).

Binds to 127.0.0.1 only.
"""
from __future__ import annotations

import argparse
import json
import mimetypes
import subprocess
import sys
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

STATIC = Path(__file__).resolve().parent / "static"


class CliError(Exception):
    def __init__(self, message: str, status: int = HTTPStatus.BAD_GATEWAY):
        super().__init__(message)
        self.status = status


def run_cli(root: Path, *args: str, timeout: float = 120) -> Any:
    """Run ``aaslint <args>`` in ``root`` and return its parsed JSON stdout.

    Exit code 1 means "findings" for some commands and still carries JSON;
    anything without parseable JSON output is an error.
    """
    proc = subprocess.run([sys.executable, "-m", "aaslint", *args], cwd=root,
                          capture_output=True, text=True, timeout=timeout)
    try:
        return json.loads(proc.stdout)
    except json.JSONDecodeError:
        message = proc.stderr.strip() or proc.stdout.strip() or f"exit code {proc.returncode}"
        raise CliError(f"aaslint {args[0]}: {message}") from None


class Handler(BaseHTTPRequestHandler):
    root: Path = Path.cwd()  # set by make_server

    def log_message(self, fmt: str, *args: Any) -> None:  # keep the terminal quiet
        pass

    # -- responses -------------------------------------------------------
    def _send(self, status: int, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, data: Any, status: int = HTTPStatus.OK) -> None:
        self._send(status, json.dumps(data, ensure_ascii=False).encode(), "application/json")

    def _static(self, rel: str) -> None:
        path = (STATIC / rel).resolve()
        if not path.is_relative_to(STATIC) or not path.is_file():
            self._json({"error": "not found"}, HTTPStatus.NOT_FOUND)
            return
        ctype = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype.endswith("javascript"):
            ctype += "; charset=utf-8"
        self._send(HTTPStatus.OK, path.read_bytes(), ctype)

    # -- routing ---------------------------------------------------------
    def do_GET(self) -> None:  # noqa: N802
        url = urlparse(self.path)
        query = {k: v[-1] for k, v in parse_qs(url.query).items()}
        if url.path == "/":
            self._static("index.html")
        elif url.path.startswith("/static/"):
            self._static(url.path.removeprefix("/static/"))
        elif url.path.startswith("/api/"):
            route = API_GET.get(url.path.removeprefix("/api/"))
            if route is None:
                self._json({"error": "unknown endpoint"}, HTTPStatus.NOT_FOUND)
                return
            try:
                self._json(route(self.root, query))
            except CliError as ex:
                self._json({"error": str(ex)}, ex.status)
            except subprocess.TimeoutExpired:
                self._json({"error": "the CLI call timed out"}, HTTPStatus.GATEWAY_TIMEOUT)
        else:
            self._json({"error": "not found"}, HTTPStatus.NOT_FOUND)


# -- endpoints: each one is a CLI call or a file read -------------------------

def api_status(root: Path, query: dict[str, str]) -> dict[str, Any]:
    """Version and tags of the question/view set, from ``aaslint check --json``."""
    args = ["check", "--json"] + (["--tag", query["tag"]] if query.get("tag") else [])
    res = run_cli(root, *args)
    return {k: res.get(k) for k in ("version", "tag", "tags", "errors", "warnings")}


def api_runs(root: Path, query: dict[str, str]) -> list[dict[str, Any]]:
    args = ["runs", "--json"] + (["--tag", query["tag"]] if query.get("tag") else [])
    return run_cli(root, *args)


API_GET = {"status": api_status, "runs": api_runs}


def make_server(root: Path, port: int) -> ThreadingHTTPServer:
    handler = type("BoundHandler", (Handler,), {"root": root.resolve()})
    return ThreadingHTTPServer(("127.0.0.1", port), handler)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="aaslint gui",
                                     description="Local web interface (127.0.0.1 only)")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--open", action="store_true", help="Open the page in the browser")
    args = parser.parse_args(argv)

    root = Path.cwd()
    if not (root / "questions").is_dir():
        print("aaslint gui: run it in the project folder (no questions/ here)", file=sys.stderr)
        return 2
    try:
        server = make_server(root, args.port)
    except OSError as ex:
        print(f"aaslint gui: port {args.port}: {ex.strerror}", file=sys.stderr)
        return 2
    url = f"http://127.0.0.1:{server.server_address[1]}/"
    print(f"aaslint gui on {url}  (Ctrl+C to stop)", flush=True)
    if args.open:
        import webbrowser

        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0
