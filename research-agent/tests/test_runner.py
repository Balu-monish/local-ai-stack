import asyncio
import importlib.util
import json
import socket
import sys
import threading
import time
import types
import urllib.error
import urllib.request
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from research_agent import runner

TOKEN = "t" * 64
ROOT = Path(__file__).resolve().parents[2]
WRITE_REPORT = """
import pathlib, sys
d = pathlib.Path(sys.argv[1]) / "20260101-000000-q"
d.mkdir(parents=True)
(d / "report.md").write_text("# Report ![x](http://a/b.png) <img src=x>", encoding="utf-8")
print("Done in 0.1 min")
"""
FAIL = "print('STOPPED: Tor is not working.'); print('more'); raise SystemExit(2)"
HANG = "import time; print('=== Round 1', flush=True); time.sleep(60)"


@pytest.fixture
def server(tmp_path, monkeypatch):
    s = runner.Server(0, TOKEN, runner.Jobs(tmp_path / "runs"))
    s.requests = []

    def child(script):
        def command(job, out):
            s.requests.append(job)
            return [sys.executable, "-c", script, str(out)]
        monkeypatch.setattr(runner, "build_command", command)

    s.child = child
    s.url = f"http://127.0.0.1:{s.server_port}"
    child(WRITE_REPORT)
    threading.Thread(target=s.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
    yield s
    s.shutdown()
    s.jobs.shutdown()
    s.server_close()


def call(server, method, path, body=None, token=TOKEN, **headers):
    if body is not None and not isinstance(body, bytes):
        body = json.dumps(body).encode()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(server.url + path, body, headers, method=method)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(request, timeout=5) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        return e.code, json.load(e)


def until(check):
    for _ in range(500):
        if result := check():
            return result
        time.sleep(0.02)
    pytest.fail("timed out")


def finish(server, job_id):
    def ended():
        status = call(server, "GET", f"/research/{job_id}")[1]
        return status["state"] != "running" and status
    return until(ended)


@pytest.mark.parametrize("token", [None, "", "wrong", TOKEN + "x", "\u00e9" * 64])
def test_auth(server, token):
    assert call(server, "POST", "/research", {"question": "q"}, token)[0] == 401
    assert call(server, "GET", "/research/" + "0" * 16, token=token)[0] == 401
    assert not server.requests


@pytest.mark.parametrize("origin", ["http://localhost:3000", "null", ""])
def test_origin_is_refused(server, origin):
    assert call(server, "POST", "/research", {"question": "q"}, Origin=origin)[0] == 403
    assert not server.requests


@pytest.mark.parametrize("token", ["", "x" * 31])
def test_needs_a_long_token(tmp_path, token):
    with pytest.raises(ValueError):
        runner.Server(0, token, runner.Jobs(tmp_path))


@pytest.mark.parametrize("body", [
    b"", b"not json", b"\xff", b"[" * 16000, [], {},
    {"question": ""}, {"question": "  \n"}, {"question": 5}, {"question": "--"},
    {"question": "x" * 2001}, {"question": "a\x00b"}, {"question": "a\ud800b"},
    {"question": "q", "rounds": 0}, {"question": "q", "rounds": 6}, {"question": "q", "rounds": True},
    {"question": "q", "rounds": "2"}, {"question": "q", "max_sources": 31},
    {"question": "q", "max_total_sources": 61}, {"question": "q", "report_model": "other"},
    {"question": "q", "report_model": ["gpt-oss:20b"]}, {"question": "q", "docs": "x"},
    {"question": "q", "docs": ["x"] * 6}, {"question": "q", "docs": ["x" * 101]}, {"question": "q", "docs": [1]},
    {"question": "q", "out": "C:/"},
])
def test_validation(server, body):
    assert call(server, "POST", "/research", body)[0] == 400
    assert not server.requests


def test_body_cap_and_unknown_paths(server):
    assert call(server, "POST", "/research", b"", **{"Content-Length": "16385"})[0] == 413
    for method, path in [("GET", "/"), ("GET", "/research"), ("GET", "/research/../.env"),
                         ("GET", "/research/" + "0" * 16), ("POST", f"/research/{'0' * 16}/cancel")]:
        assert call(server, method, path)[0] == 404


@pytest.mark.parametrize("question", ["--no-save", "-h", "--out=/tmp/x", "-- --no-save", '" & calc & "'])
def test_question_is_never_an_option(question, tmp_path, monkeypatch):
    pytest.importorskip("trafilatura")
    from research_agent import __main__ as cli

    class Stop(Exception):
        pass

    seen = {}

    class Agent:
        def __init__(self, cfg, log):
            seen["cfg"], self.docs = cfg, None
            self.web = types.SimpleNamespace(check_tor=lambda: "x")

        def run(self, q):
            seen["question"] = q
            raise Stop

    job = runner.validate({"question": question, "rounds": 2, "docs": ["--no-save"]})
    cmd = runner.build_command(job, tmp_path / "ui-1")
    assert cmd[1:3] == ["-m", "research_agent"]
    monkeypatch.setattr(cli, "ResearchAgent", Agent)
    monkeypatch.setattr(sys, "argv", cmd[2:])
    with pytest.raises(Stop):
        cli.main()
    assert seen["question"] == question
    assert seen["cfg"].save_run and seen["cfg"].max_rounds == 2
    assert seen["cfg"].doc_collections == ["--no-save"]
    assert len(list((tmp_path / "ui-1").iterdir())) == 1


def test_success(server, capfd):
    code, reply = call(server, "POST", "/research", {"question": "secret topic", "rounds": 1})
    assert code == 202
    status = finish(server, reply["id"])
    assert status["state"] == "done" and status["report"].startswith("# Report")
    assert status["log"] == ["Done in 0.1 min"]
    out = capfd.readouterr()
    assert "secret topic" not in out.out + out.err


def test_failure(server):
    server.child(FAIL)
    status = finish(server, call(server, "POST", "/research", {"question": "q"})[1]["id"])
    assert (status["state"], status["error"]) == ("failed", "STOPPED: Tor is not working.")
    assert status["report"] is None


def test_busy_then_cancel(server):
    server.child(HANG)
    job_id = call(server, "POST", "/research", {"question": "q"})[1]["id"]
    assert call(server, "POST", "/research", {"question": "q2"})[0] == 409
    assert call(server, "GET", f"/research/{job_id}")[1]["state"] == "running"
    assert call(server, "POST", f"/research/{job_id}/cancel")[0] == 200
    assert finish(server, job_id)["state"] == "cancelled"
    server.child(WRITE_REPORT)
    assert call(server, "POST", "/research", {"question": "q3"})[0] == 202


def test_shutdown_stops_the_child(server):
    server.child(HANG)
    job_id = call(server, "POST", "/research", {"question": "q"})[1]["id"]
    server.jobs.shutdown()
    assert server.jobs.jobs[job_id].proc.poll() is not None


@pytest.fixture
def pipe(server, monkeypatch):
    class BaseModel:
        def __init__(self, **values):
            self.__dict__.update(values)

    stub = types.SimpleNamespace(BaseModel=BaseModel, Field=lambda default=None, **_: default)
    monkeypatch.setitem(sys.modules, "pydantic", stub)
    monkeypatch.setenv("http_proxy", "http://127.0.0.1:1")
    spec = importlib.util.spec_from_file_location("research_pipe", ROOT / "open-webui-functions/research.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    p = module.Pipe()
    p.valves = p.Valves(RUNNER_URL=server.url, RUNNER_TOKEN=TOKEN, POLL_SECONDS=0.02)
    return p


def ask(text):
    return {"messages": [{"role": "user", "content": "old"}, {"role": "assistant", "content": "a"},
                         {"role": "user", "content": text}]}


def test_pipe_task_starts_nothing(server, pipe):
    task_body = {"messages": [{"role": "user", "content": "Why is the sky blue? " * 9}]}
    reply = asyncio.run(pipe.pipe(ask("### Task:"), __task__="title_generation", __task_body__=task_body))
    title = json.loads(reply)["title"]
    assert title.startswith("Why is the sky blue?") and len(title) <= 60
    assert asyncio.run(pipe.pipe(ask("x"), __task__="tags_generation")) == "old"
    assert not server.requests


def test_pipe_happy_path(server, pipe):
    events = []

    async def emit(event):
        events.append(event["data"])

    reply = asyncio.run(pipe.pipe(ask([{"type": "text", "text": "--no-save"}]), __event_emitter__=emit))
    assert reply == "# Report [x](http://a/b.png) &lt;img src=x>"
    assert server.requests == [{"question": "--no-save", "rounds": 3, "max_sources": 12,
                                "report_model": "gpt-oss:20b", "docs": []}]
    assert events[0]["done"] is False and events[-1] == {"description": "Research: done", "done": True}


def test_pipe_messages(server, pipe):
    run = lambda **kw: asyncio.run(pipe.pipe(ask("q"), **kw))
    assert "attached files" in run(__files__=[{"type": "file"}])
    assert not server.requests
    pipe.valves.RUNNER_TOKEN = "wrong"
    assert "token" in run()
    pipe.valves.RUNNER_TOKEN = TOKEN
    server.child(FAIL)
    assert "Tor is not working" in run()
    server.child(HANG)
    call(server, "POST", "/research", {"question": "q"})
    assert "already going" in run()
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        pipe.valves.RUNNER_URL = f"http://127.0.0.1:{s.getsockname()[1]}"
        assert "start-research-runner.ps1" in run()


def test_pipe_cancel_stops_the_run(server, pipe):
    server.child(HANG)

    async def go():
        task = asyncio.create_task(pipe.pipe(ask("q")))
        while not server.jobs.jobs:
            await asyncio.sleep(0.01)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(go())
    job = next(iter(server.jobs.jobs.values()))
    until(lambda: job.state == "cancelled")
