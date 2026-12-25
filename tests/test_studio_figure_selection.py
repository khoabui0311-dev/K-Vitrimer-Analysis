"""The ticks of the Figure tab in the project: removed samples leave it, and an empty choice is never opened as "all"."""
import json

import pytest

from vitrifit_dma.workspace import Workspace


def demo(kind):
    ws = Workspace()
    ws.load_demo()
    return ws, ws.tensile if kind == "tensile" else ws


def reopened(ws, kind):
    new = Workspace()
    new.load_project(json.loads(json.dumps(ws.to_project())))
    return new.tensile if kind == "tensile" else new


@pytest.mark.parametrize("kind", ["dma", "tensile"])
def test_a_removed_sample_leaves_the_figure(kind):
    ws, target = demo(kind)
    first, second, *_ = target.order
    target.set_figure_format(target.figure_format, [first, second])
    target.remove(first)
    assert target.figure_samples == [second]
    assert len(target.figure_inputs()[0]) == 1
    assert reopened(ws, kind).figure_samples == [second]


@pytest.mark.parametrize("kind", ["dma", "tensile"])
def test_no_tick_is_not_every_tick(kind):
    ws, target = demo(kind)
    assert target.figure_samples is None and reopened(ws, kind).figure_samples is None  # never chosen: all included samples
    target.set_figure_format(target.figure_format, [])
    assert reopened(ws, kind).figure_samples == []
    target.set_figure_format(target.figure_format, target.order[:1])
    target.remove(target.order[0])  # the only ticked one
    assert target.figure_samples == [] and reopened(ws, kind).figure_samples == []


def test_a_request_of_a_closed_project_is_refused_on_both_servers():
    """Review F3 / S2: a late request of project 1 stored its ticks in project 2."""
    import json
    import threading
    import urllib.error
    import urllib.request
    from fastapi.testclient import TestClient
    from vitrifit2.api import app
    from vitrifit_dma.server import make_server

    def check(send):
        first = send("POST", "demo", {}, None)[1]["project_token"]
        body = {"format": None, "samples": [], "figure_kind": "dma"}
        assert send("POST", "groups", {"enabled": True, "groups": []}, first)[0] == 200
        project = send("GET", "project", None, first)[1]
        opened = send("POST", "project", project, first)[1]["state"]
        assert opened["project_token"] != first
        for method, path, data in (("POST", "figure/preview", body), ("POST", "figure/export", body), ("GET", "project", None),
                                   ("POST", "tensile/groups", {"enabled": False}), ("DELETE", "sample/Film%20A-1", None)):
            status, reply = send(method, path, data, first)
            assert status == 409 and "another project" in reply["error"], path
        now = send("GET", "state", None, first)[1]                       # reading the open project is how a page recovers
        assert now == opened
        assert send("GET", "project", None, now["project_token"])[0] == 200
        assert send("POST", "new", {}, None)[1]["project_token"] != now["project_token"]

    with TestClient(app, base_url="http://127.0.0.1") as c:
        def through_app(method, path, data, token):
            r = c.request(method, "/api/mechanical-studio/api/" + path, json=data, headers={"X-VitriFit-Project": token} if token else {})
            return r.status_code, r.json()
        check(through_app)
    server = make_server(port=0)
    server = server[0] if isinstance(server, tuple) else server
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        def alone(method, path, data, token):
            r = urllib.request.Request(f"http://127.0.0.1:{server.server_address[1]}/api/{path}", method=method,
                                       data=None if data is None else json.dumps(data).encode(),
                                       headers={"X-VitriFit-Project": token} if token else {})
            try:
                with urllib.request.urlopen(r) as reply:
                    return reply.status, json.loads(reply.read())
            except urllib.error.HTTPError as exc:
                return exc.code, json.loads(exc.read())
        check(alone)
    finally:
        server.shutdown()
        server.server_close()
