"""Local HTTP runner that lets Open WebUI start research runs: python -m research_agent.runner

Listens on 127.0.0.1 only. Containers reach it through the gateway, so every request is treated as
hostile until it shows the token (RESEARCH_RUNNER_TOKEN in .env). One run at a time.
"""

import hmac
import json
import os
import re
import secrets
import signal
import subprocess
import sys
import threading
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .config import env_value

AGENT_DIR = Path(__file__).resolve().parents[1]
MAX_BODY = 16 * 1024
MAX_QUESTION = 2000
LOG_LINES = 20
KEEP_JOBS = 10
REPORT_MODELS = ("gpt-oss:20b", "qwen3.5:9b")
RANGES = {"rounds": (1, 5), "max_sources": (1, 30), "max_total_sources": (1, 60)}
JOB_PATH = re.compile(r"/research/([0-9a-f]{16})(/cancel)?")
UNSAFE_CHARS = re.compile(r"[\x00-\x1f\x7f\ud800-\udfff]")


def validate(body) -> dict:
    """The checked request, or ValueError with a message for the user."""
    if not isinstance(body, dict):
        raise ValueError("the request must be a JSON object")
    if set(body) - {"question", "report_model", "docs", *RANGES}:
        raise ValueError("unknown setting in the request")

    question = body.get("question")
    if not isinstance(question, str):
        raise ValueError("question must be text")
    question = " ".join(question.split())
    if not 1 <= len(question) <= MAX_QUESTION:
        raise ValueError(f"the question must be 1 to {MAX_QUESTION} characters long")
    if UNSAFE_CHARS.search(question) or not any(c.isalnum() for c in question):
        raise ValueError("the question must be plain text")
    job = {"question": question}

    for name, (low, high) in RANGES.items():
        if name in body:
            if type(body[name]) is not int or not low <= body[name] <= high:
                raise ValueError(f"{name} must be a whole number from {low} to {high}")
            job[name] = body[name]

    if "report_model" in body:
        if body["report_model"] not in REPORT_MODELS:
            raise ValueError(f"report_model must be one of: {', '.join(REPORT_MODELS)}")
        job["report_model"] = body["report_model"]

    docs = body.get("docs", [])
    if not isinstance(docs, list) or len(docs) > 5 or not all(
            isinstance(d, str) and d.strip() and len(d) <= 100 and not UNSAFE_CHARS.search(d) for d in docs):
        raise ValueError("docs must be a list of up to 5 collection names")
    job["docs"] = docs
    return job


def build_command(job: dict, out: Path) -> list[str]:
    cmd = [sys.executable, "-m", "research_agent", f"--out={out}"]
    for name in (*RANGES, "report_model"):
        if name in job:
            cmd.append(f"--{name.replace('_', '-')}={job[name]}")
    cmd += [f"--docs={d}" for d in job["docs"]]
    return cmd + ["--", job["question"]]   # after "--" nothing is read as an option


class Job:
    def __init__(self, out: Path, proc: subprocess.Popen):
        self.out, self.proc = out, proc
        self.state, self.report, self.error = "running", None, None
        self.cancelled = False
        self.log = deque(maxlen=LOG_LINES)


class Jobs:
    def __init__(self, runs: Path = AGENT_DIR / "runs"):
        self.runs = runs
        self.jobs: dict[str, Job] = {}
        self.lock = threading.Lock()

    def start(self, request: dict) -> str | None:
        """The new job's id, or None if a run is already going."""
        with self.lock:
            if any(j.state == "running" for j in self.jobs.values()):
                return None
            job_id = secrets.token_hex(8)
            out = self.runs / f"ui-{job_id}"   # the agent makes one dated folder inside this
            proc = subprocess.Popen(
                build_command(request, out), cwd=AGENT_DIR, stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
                env={**os.environ, "PYTHONIOENCODING": "utf-8"})
            job = self.jobs[job_id] = Job(out, proc)
            for old in list(self.jobs)[:-KEEP_JOBS]:
                del self.jobs[old]
        threading.Thread(target=self._watch, args=(job_id, job), daemon=True).start()
        print(f"run {job_id} started", flush=True)
        return job_id

    def _watch(self, job_id: str, job: Job):
        for line in job.proc.stdout:
            if line.strip():
                with self.lock:
                    job.log.append(line.strip().replace(str(AGENT_DIR), "research-agent")[:500])
        code = job.proc.wait()
        report = None
        try:
            path = next(job.out.glob("*/report.md"), None)
            report = path and path.read_text(encoding="utf-8")
        except (OSError, ValueError):
            pass
        with self.lock:
            if job.cancelled:
                job.state = "cancelled"
            elif code == 0 and report:
                job.state, job.report = "done", report
            else:
                job.state = "failed"
                stopped = [line for line in job.log if line.startswith("STOPPED:")]
                job.error = (stopped or list(job.log) or [f"the run ended with code {code}"])[-1]
        print(f"run {job_id} {job.state}", flush=True)

    def status(self, job_id: str) -> dict | None:
        with self.lock:
            job = self.jobs.get(job_id)
            return job and {"state": job.state, "log": list(job.log), "report": job.report, "error": job.error}

    def cancel(self, job_id: str):
        with self.lock:
            job = self.jobs.get(job_id)
            if job and job.state == "running":
                job.cancelled = True
                job.proc.terminate()

    def shutdown(self):
        for job_id, job in list(self.jobs.items()):
            self.cancel(job_id)
            try:
                job.proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                job.proc.kill()


class Handler(BaseHTTPRequestHandler):
    timeout = 10
    server_version, sys_version = "research-runner", ""

    def log_message(self, *args):
        pass   # requests are never logged

    def _reply(self, code: int, data: dict):
        body = json.dumps(data).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _handle(self):
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = -1
        if length < 0:
            return self._reply(400, {"error": "bad Content-Length"})
        if length > MAX_BODY:
            return self._reply(413, {"error": "request too large"})
        # Read before any refusal: closing with unread data can lose the reply on Windows
        raw = self.rfile.read(length)

        if self.headers.get("Origin") is not None:
            return self._reply(403, {"error": "requests from web pages are not allowed"})
        expected = f"Bearer {self.server.token}".encode()
        if not hmac.compare_digest((self.headers.get("Authorization") or "").encode(), expected):
            return self._reply(401, {"error": "wrong or missing token"})

        if self.path == "/research" and self.command == "POST":
            return self._start(raw)
        match = JOB_PATH.fullmatch(self.path)
        if match and (self.command == "POST") == bool(match[2]):
            if match[2]:
                self.server.jobs.cancel(match[1])
            status = self.server.jobs.status(match[1])
            if status:
                return self._reply(200, status)
        self._reply(404, {"error": "not found"})

    do_GET = do_POST = _handle

    def _start(self, raw: bytes):
        try:
            request = validate(json.loads(raw))
        except (json.JSONDecodeError, UnicodeDecodeError, RecursionError):
            return self._reply(400, {"error": "the request is not valid JSON"})
        except ValueError as e:
            return self._reply(400, {"error": str(e)})
        try:
            job_id = self.server.jobs.start(request)
        except OSError:
            return self._reply(500, {"error": "the research agent could not be started"})
        if job_id is None:
            return self._reply(409, {"error": "a research run is already going"})
        self._reply(202, {"id": job_id})


class Server(ThreadingHTTPServer):
    allow_reuse_address = os.name != "nt"   # on Windows this would let a second program share the port

    def __init__(self, port: int, token: str, jobs: Jobs):
        if len(token) < 32:
            raise ValueError("RESEARCH_RUNNER_TOKEN in .env is missing or shorter than 32 characters")
        self.token, self.jobs = token, jobs
        super().__init__(("127.0.0.1", port), Handler)


def main() -> int:
    port = int(os.getenv("RA_RUNNER_PORT", "8765"))
    try:
        server = Server(port, env_value("RESEARCH_RUNNER_TOKEN"), Jobs())
    except ValueError as e:
        print(f"Not started: {e}. Run scripts\\install-functions.ps1 to create one.")
        return 1
    except OSError as e:
        print(f"Not started: port {port} can't be opened ({e}). Is the runner already running?")
        return 1
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    print(f"Research runner ready on 127.0.0.1:{port}. Keep this window open; Ctrl+C stops it.", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.jobs.shutdown()
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
