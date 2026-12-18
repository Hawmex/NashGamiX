"""Loopback-only game editor. No client path is ever passed to the filesystem."""

import argparse
import json
import webbrowser
from collections import OrderedDict
from contextlib import suppress
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from itertools import product
from multiprocessing import get_context
from pathlib import Path
from secrets import token_urlsafe
from threading import Lock
from time import perf_counter

from .backends import available_backends
from .examples import example_names, example_text
from .game import parse_game
from .options import add_server_options, solve_game, solver_options, support_count
from .verify import verify_solution

_MAX_BODY = 1024 * 1024
_MAX_ENUMERATION = 10_000
_TIMEOUT = 60
_STATIC = Path(__file__).with_name("static")

_ASSETS = {
    "/index.html": "text/html; charset=utf-8",
    "/app.js": "text/javascript; charset=utf-8",
    "/controls.js": "text/javascript; charset=utf-8",
    "/style.css": "text/css; charset=utf-8",
    "/icon.svg": "image/svg+xml",
}


def _preset(kind):
    """Generate an editable matching-pennies game from one set of quoted labels."""

    rows, columns = ("A", "B"), ("X", "Y")
    tables = {"tensor": ("T",), "bimatrix": ("A", "B"), "matrix": ("A",)}
    labels = ["{" + ", ".join(map(json.dumps, group)) + "}" for group in (rows, columns)]
    lines = [json.dumps(kind), "S = (" + ", ".join(labels) + ")"]

    for name in tables[kind]:
        lines.append(f"{name} = [")

        for (i, row), (j, column) in product(enumerate(rows), enumerate(columns)):
            payoff = 1 if i == j else -1
            value = {"T": (payoff, -payoff), "A": payoff, "B": -payoff}[name]

            lines.append(f"  ({json.dumps(row)}, {json.dumps(column)}): {value},")

        lines.append("]")

    return "\n".join(lines) + "\n"


_PRESETS = {kind: _preset(kind) for kind in ("tensor", "bimatrix", "matrix")}


def _options(game, data, count):
    solver, mode = data.get("solver"), data.get("mode")

    if mode == "support_enumeration" and count > _MAX_ENUMERATION:
        raise ValueError(
            f"The editor enumerates at most {_MAX_ENUMERATION:,} support profiles. "
            "Choose a specific support profile or use the command line."
        )

    fields = {key: value for key, value in data.items() if key not in {"text", "solver", "mode"}}

    return solver, solver_options(game, solver, mode, fields)


def _preview(game, solver, kwargs):
    start = perf_counter()
    solution = solve_game(game, solver, kwargs)

    return {
        "elapsed_ms": round((perf_counter() - start) * 1000, 2),
        "solution": solution.to_dict(),
        "verification": verify_solution(game, solution),
        "plain": str(solution),
        "_typst": solution.to_typst(),
    }


def _pdf(source):
    import typst

    return typst.compile(source.encode("utf-8"))


def _worker(output, function, args):
    """Run expensive symbolic work outside the HTTP server's process."""

    try:
        output.send((200, function(*args)))
    except (ValueError, RuntimeError, ArithmeticError) as exc:
        output.send((422, {"error": str(exc)}))
    except Exception as exc:
        output.send((500, {"error": f"Could not finish the calculation. {exc}"}))
    finally:
        output.close()


def _calculate(function, *args):
    # Spawn rather than fork from a request thread. A thread timeout alone
    # would leave nonlinear algebra running in the background.
    ctx = get_context("spawn")
    reader, writer = ctx.Pipe(duplex=False)

    with reader, writer:
        child = ctx.Process(target=_worker, args=(writer, function, args), daemon=True)

        child.start()
        writer.close()

        try:
            if not reader.poll(_TIMEOUT):
                return 504, {
                    "error": f"The editor stopped this run after {_TIMEOUT} seconds. "
                    "Try a smaller game or use the command line."
                }

            return reader.recv()
        except EOFError:
            return 500, {"error": "The calculation stopped unexpectedly."}
        finally:
            child.join(0.1)

            if child.is_alive():
                child.kill()
                child.join()

            child.close()


class _Handler(BaseHTTPRequestHandler):
    timeout = 10

    def log_message(self, *args):
        # Do not log request data or game contents.
        pass

    def _reply(self, status, body, content_type="application/json; charset=utf-8"):
        if not isinstance(body, bytes):
            body = json.dumps(body, allow_nan=False).encode("utf-8")

        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")

        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
            "base-uri 'none'; frame-ancestors 'none'; object-src 'none'; form-action 'none'",
        )

        if content_type == "application/pdf":
            self.send_header("Content-Disposition", 'attachment; filename="nashgamix.pdf"')

        self.end_headers()

        if self.command != "HEAD":
            self.wfile.write(body)

    def send_error(self, code, message=None, explain=None):
        self._reply(code, {"error": message or self.responses[code][0]})

    def _local(self):
        port = self.server.server_port
        hosts = self.headers.get_all("Host", [])
        origins = self.headers.get_all("Origin", [])

        return (
            len(hosts) == 1
            and hosts[0] in (f"127.0.0.1:{port}", f"localhost:{port}")
            and (not origins or origins == [f"http://{hosts[0]}"])
        )

    def do_GET(self):
        if not self._local():
            return self.send_error(403)

        path = self.path.partition("?")[0]

        if path == "/":
            path = "/index.html"

        if path in _ASSETS:
            try:
                body = (_STATIC / path[1:]).read_bytes()
            except OSError:
                return self.send_error(404, "This editor asset is missing from the installation.")

            return self._reply(200, body, _ASSETS[path])

        if path == "/api/config":
            return self._reply(
                200,
                {
                    "examples": example_names(),
                    "presets": _PRESETS,
                    "backends": available_backends(),
                    "mip_backends": available_backends(mip=True),
                },
            )

        if path.startswith("/api/examples/"):
            name = path.removeprefix("/api/examples/")

            if name in example_names():
                return self._reply(200, {"text": example_text(name)})

        if path.startswith("/api/pdf/"):
            source = self.server.previews.get(path.removeprefix("/api/pdf/"))

            if source is None:
                return self.send_error(404, "This preview expired. Solve again to export it.")

            return self._run(_pdf, source)

        self.send_error(404)

    def _reject_post(self, status, message=None):
        self.send_error(status, message)

        # Windows can reset a connection with unread request data before the
        # client receives the error. Discard a bounded amount without parsing it.
        length = self.headers.get("Content-Length", "")

        if not length.isdecimal():
            return

        remaining = min(int(length[:10]), 2 * _MAX_BODY)

        with suppress(OSError):
            self.connection.settimeout(0.25)

            while remaining and (chunk := self.rfile.read(min(remaining, 65536))):
                remaining -= len(chunk)

    def do_POST(self):
        if not self._local():
            return self._reject_post(403)

        if self.path not in ("/api/parse", "/api/solve"):
            return self._reject_post(404)

        if self.headers.get_content_type() != "application/json":
            return self._reject_post(415, "Send application/json.")

        lengths = self.headers.get_all("Content-Length", [])

        if "Transfer-Encoding" in self.headers or len(lengths) != 1 or not lengths[0].isdecimal():
            return self._reject_post(400, "A single Content-Length is required.")

        if len(lengths[0]) > 10 or int(lengths[0]) > _MAX_BODY:
            return self._reject_post(413, "The editor accepts up to 1 MiB per request.")

        try:
            data = json.loads(self.rfile.read(int(lengths[0])).decode("utf-8"))

            if not isinstance(data, dict) or not isinstance(data.get("text"), str):
                raise ValueError("Provide game text as a JSON string in the text field.")

            game = parse_game(data["text"])
            count = support_count(game)

            if self.path == "/api/parse":
                # Object arrays avoid padding every entry to the longest payoff.
                tables = None

                if game.T.size <= 20_000:
                    values = game.T.copy()
                    values.flat[:] = [str(x) for x in game.T.flat]
                    tables = values.tolist()

                return self._reply(
                    200,
                    {
                        "kind": game.kind,
                        "strategy_sets": game.strategy_sets,
                        "applicable_solvers": game.applicable_solvers,
                        "support_count": count,
                        "tables": tables,
                    },
                )

            solver, kwargs = _options(game, data, count)
        except (ValueError, RecursionError) as exc:
            return self.send_error(400, str(exc))

        self._run(_preview, game, solver, kwargs)

    def _run(self, function, *args):
        if not self.server.busy.acquire(blocking=False):
            return self.send_error(429, "Another calculation is running. Please wait.")

        try:
            status, body = _calculate(function, *args)

            if status == 200 and function is _preview:
                # Keep the original typeset result even when a backend has
                # multiple optima. The client can never submit Typst code.
                token = token_urlsafe(24)
                self.server.previews[token] = body.pop("_typst")

                if len(self.server.previews) > 8:
                    self.server.previews.popitem(last=False)

                body["pdf_token"] = token
        except (OSError, RuntimeError) as exc:
            return self.send_error(500, f"Could not run a calculation. {exc}")
        finally:
            self.server.busy.release()

        if isinstance(body, bytes):
            return self._reply(status, body, "application/pdf")

        self._reply(status, body)


def make_server(port=0):
    """Bind the editor to IPv4 loopback only. Port zero requests a free port."""

    server = ThreadingHTTPServer(("127.0.0.1", port), _Handler)
    server.busy = Lock()
    server.previews = OrderedDict()

    return server


def serve(open_browser=True, port=0):
    """Run the editor until Ctrl+C, optionally opening the default browser."""

    with make_server(port) as server:
        url = f"http://127.0.0.1:{server.server_port}/"

        print(f"NashGamiX is running at {url}  Press Ctrl+C to stop.", flush=True)

        if open_browser:
            webbrowser.open(url)

        with suppress(KeyboardInterrupt):
            server.serve_forever()


def main(argv=None):
    parser = argparse.ArgumentParser(description="Run the local NashGamiX editor.")

    add_server_options(parser)

    args = parser.parse_args(argv)

    try:
        serve(open_browser=not args.no_browser, port=args.port or 0)
    except (OSError, OverflowError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
