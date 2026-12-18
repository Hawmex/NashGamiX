"""Use real loopback requests without opening the system browser."""

import json
from http.client import HTTPConnection
from socket import MSG_PEEK
from threading import Thread

import pytest

from nashgamix import read_game, web
from nashgamix.examples import example_text


@pytest.fixture(scope="module")
def server():
    with web.make_server() as httpd:
        assert httpd.server_address[0] == "127.0.0.1"

        thread = Thread(target=httpd.serve_forever, daemon=True)

        thread.start()

        try:
            yield httpd
        finally:
            httpd.shutdown()
            thread.join()


def _request(server, path, data=None, status=200, **headers):
    connection = HTTPConnection(*server.server_address, timeout=70)

    if data is not None:
        headers.setdefault("Content-Type", "application/json")
        headers.setdefault("Origin", f"http://127.0.0.1:{server.server_port}")

        data = json.dumps(data).encode()

    try:
        connection.request("GET" if data is None else "POST", path, data, headers)

        response = connection.getresponse()
        payload = response.read()

        assert response.status == status, payload[:500]
        assert response.getheader("Access-Control-Allow-Origin") is None
        assert response.getheader("Cache-Control") == "no-store"

        if response.headers.get_content_type() == "application/json":
            body = json.loads(payload)

            if status >= 400:
                assert body["error"]

            return body

        assert status == 200

        return payload
    finally:
        connection.close()


@pytest.mark.parametrize(
    "path", ["/", "/index.html", "/app.js", "/controls.js", "/style.css", "/icon.svg"]
)
def test_static_files(server, path):
    assert _request(server, path)


def test_config_examples_and_parse(server):
    config = _request(server, "/api/config")

    assert "morra" in config["examples"]
    assert config["backends"][0] == config["mip_backends"][0] == "cbc"

    for name in config["examples"]:
        data = _request(server, f"/api/examples/{name}")

        assert data["text"] == example_text(name)

        parsed = _request(server, "/api/parse", data)

        assert "tensor" in parsed["applicable_solvers"]

        if name == "morra":
            assert parsed["kind"] == "matrix" and parsed["support_count"] == 225
            assert parsed["applicable_solvers"] == ["tensor", "bimatrix", "matrix"]
            assert parsed["strategy_sets"][0] == ["11", "12", "21", "22"]
            assert parsed["tables"][1][0][1] == "-2"
        elif name == "three-player":
            assert parsed["support_count"] == 27 and parsed["tables"][2][1][1][1] == "3"


@pytest.mark.parametrize(
    "kind,mode",
    [
        ("tensor", "support_enumeration"),
        ("bimatrix", "no_support_restriction"),
        ("matrix", "maximin"),
    ],
)
def test_new_game_presets_round_trip(server, tmp_path, kind, mode):
    # Save the exact text served to the New game dialog, then open and solve it.
    source = _request(server, "/api/config")["presets"][kind]
    path = tmp_path / "untitled.game"

    path.write_text(source, encoding="utf-8")

    game = read_game(path)

    assert game.kind == kind
    assert game.strategy_sets == (("A", "B"), ("X", "Y"))
    assert game.T.tolist() == [[[1, -1], [-1, 1]], [[-1, 1], [1, -1]]]

    data = {"text": path.read_text(encoding="utf-8")}
    parsed = _request(server, "/api/parse", data)

    assert parsed["applicable_solvers"] == ["tensor", "bimatrix", "matrix"]

    result = _request(server, "/api/solve", {**data, "solver": kind, "mode": mode})

    assert result["verification"]["status"] == "passed"

    (eq,) = result["solution"]["equilibria"]

    assert eq["support_profile"] == [["A", "B"], ["X", "Y"]]


def test_backend_capabilities(server, monkeypatch):
    def available(*, mip=False):
        return ["cbc"] if mip else ["cbc", "lp_only"]

    monkeypatch.setattr(web, "available_backends", available)

    config = _request(server, "/api/config")

    assert config["backends"] == ["cbc", "lp_only"]
    assert config["mip_backends"] == ["cbc"]


@pytest.mark.parametrize(
    "solver, mode, params",
    [
        ("matrix", "maximin", {"backend": "cbc"}),
        ("bimatrix", "no_support_restriction", {}),
        ("bimatrix", "support_length_upper_bound", {"K": [2, 2]}),
        ("bimatrix", "allowed_pure_strategies_profile", {"allowed": [["12", "21"]] * 2}),
        ("bimatrix", "excluded_pure_strategies_profile", {"excluded": [["11", "22"]] * 2}),
        ("tensor", "specific_support_profile", {"Q": [["12", "21"]] * 2}),
        ("tensor", "support_enumeration", {}),
    ],
)
def test_web_solve(server, solver, mode, params):
    data = {"text": example_text("morra"), "solver": solver, "mode": mode, **params}
    result = _request(server, "/api/solve", data)

    assert result["solution"]["solver"] == solver and result["solution"]["mode"] == mode

    (eq,) = result["solution"]["equilibria"]

    assert eq["support_profile"] == [["12", "21"], ["12", "21"]]
    assert result["verification"]["status"] == "passed"
    assert result["elapsed_ms"] >= 0 and "σ[1](12)" in result["plain"]
    assert "_typst" not in result
    assert result["pdf_token"] in server.previews


def test_pdf_uses_stored_preview(server):
    data = {"text": example_text("three-player"), "solver": "tensor", "mode": "support_enumeration"}
    result = _request(server, "/api/solve", data)

    assert len(result["solution"]["equilibria"]) == 6

    token = result["pdf_token"]

    assert "6 Nash equilibria" in server.previews[token]

    pdf = _request(server, "/api/pdf/" + token)

    assert pdf.startswith(b"%PDF-")

    _request(server, "/api/pdf/expired", status=404)
    _request(server, "/api/pdf", {"source": "not accepted"}, status=404)


def test_rejected_post_returns_error_before_body_arrives(server):
    """A client may send the headers and body in separate writes."""

    connection = HTTPConnection(*server.server_address, timeout=5)

    try:
        connection.putrequest("POST", "/api/pdf")
        connection.putheader("Content-Length", "2")
        connection.endheaders()

        assert connection.sock.recv(1, MSG_PEEK)

        connection.send(b"{}")

        response = connection.getresponse()

        assert response.status == 404
        assert json.loads(response.read())["error"] == "Not Found"
    finally:
        connection.close()


def test_preview_cache_is_bounded(server, monkeypatch):
    data = {"text": example_text("morra"), "solver": "matrix", "mode": "maximin"}

    # Avoid nine slow process launches for this HTTP cache policy check.
    monkeypatch.setattr(web, "_calculate", lambda *_: (200, {"_typst": "example"}))

    tokens = [_request(server, "/api/solve", data)["pdf_token"] for _ in range(9)]

    assert len(set(tokens)) == 9
    assert list(server.previews) == tokens[1:]

    _request(server, "/api/pdf/" + tokens[0], status=404)


def test_web_solver_validation(server):
    data = {
        "text": example_text("morra"),
        "solver": "bimatrix",
        "mode": "support_length_upper_bound",
        "K": [0, 1],
    }

    assert "K" in _request(server, "/api/solve", data, status=422)["error"]


def test_local_access_and_unsafe_input_rejected(server):
    _request(server, "/api/config", status=403, Host="example.invalid")
    _request(server, "/api/parse", {}, status=403, Origin="https://example.invalid")
    _request(server, "/api/parse", {}, status=415, **{"Content-Type": "text/plain"})
    _request(server, "/api/parse", {"text": "a" * 2**20}, status=413)

    for path in ("/../web.py", "/api/examples/../web", "/api/examples/unknown"):
        _request(server, path, status=404)

    error = _request(server, "/api/parse", {"text": "invalid"}, status=400)

    assert "line 1" in error["error"]


@pytest.mark.parametrize(
    "fields",
    [
        {"solver": "matrix", "mode": "maximin"},
        {"solver": "tensor", "mode": "specific_support_profile"},
        {"solver": "tensor", "mode": "specific_support_profile", "Q": [["T", "T"]]},
        {"solver": "tensor", "mode": "support_enumeration", "backend": "cbc"},
        {"solver": "tensor", "mode": "maximin"},
        {"solver": "tensor", "mode": "support_enumeration", "path": "ignored.game"},
    ],
)
def test_invalid_options(server, fields):
    _request(server, "/api/solve", {"text": example_text("three-player"), **fields}, status=400)


def test_editor_limits_leave_server_responsive(server, monkeypatch):
    data = {"text": example_text("morra"), "solver": "tensor", "mode": "support_enumeration"}

    with server.busy:
        _request(server, "/api/solve", data, status=429)

    with monkeypatch.context() as settings:
        settings.setattr(web, "_MAX_ENUMERATION", 100)
        _request(server, "/api/solve", data, status=400)

    monkeypatch.setattr(web, "_TIMEOUT", 0)
    _request(server, "/api/solve", data, status=504)

    assert not server.busy.locked()
    assert _request(server, "/api/config")["examples"]
