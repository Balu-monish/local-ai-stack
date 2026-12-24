"""
title: Research
description: Runs the local research agent on your message and returns a cited report. Pick "Research" as the model. Needs the runner on the PC: scripts/start-research-runner.ps1.
version: 1.0.0
"""

import asyncio
import json
import re
import urllib.error
import urllib.request
from contextlib import suppress
from http.client import HTTPException

from pydantic import BaseModel, Field

NOT_RUNNING = (
    "The research runner isn't answering. On the PC, run `.\\scripts\\start-research-runner.ps1`, "
    "keep its window open, then resend."
)
REFUSED = {
    401: "The research runner refused the token. Run `.\\scripts\\install-functions.ps1`, restart the runner, then resend.",
    409: "A research run is already going. Wait for it to finish, then resend.",
}


class RunnerDown(Exception):
    pass


def _text(message: dict) -> str:
    content = message.get("content")
    if not isinstance(content, str):
        content = " ".join(p.get("text") or "" for p in content or [] if isinstance(p, dict))
    return content.strip()


def _safe(report: str) -> str:
    """The report quotes web pages: no images or HTML, which the browser would load outside Tor."""
    return re.sub(r"<(?=[a-z/!])(?!https?://)", "&lt;", report.replace("![", "["), flags=re.I)


class Pipe:
    class Valves(BaseModel):
        RUNNER_URL: str = Field(default="http://host.docker.internal:8765", description="The runner, via the gateway.")
        RUNNER_TOKEN: str = Field(
            default="",
            description="RESEARCH_RUNNER_TOKEN from .env (set by install-functions.ps1).",
            json_schema_extra={"input": {"type": "password"}},
        )
        ROUNDS: int = Field(default=3, ge=1, le=5, description="Max rounds; 1 = no gap rounds.")
        MAX_SOURCES: int = Field(default=12, ge=1, le=30, description="Pages read in round 1.")
        REPORT_MODEL: str = Field(default="gpt-oss:20b", description="gpt-oss:20b or qwen3.5:9b.")
        POLL_SECONDS: int = Field(default=5, ge=1, le=60, description="How often progress is checked.")

    def __init__(self):
        self.valves = self.Valves()

    # ------------------------------------------------------------------ runner
    def _call(self, method: str, path: str, payload: dict | None = None) -> tuple[int, dict]:
        request = urllib.request.Request(
            self.valves.RUNNER_URL.rstrip("/") + path,
            method=method,
            data=json.dumps(payload).encode() if payload is not None else None,
            headers={"Authorization": f"Bearer {self.valves.RUNNER_TOKEN}", "Content-Type": "application/json"},
        )
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # local call: never via Tor
        try:
            try:
                with opener.open(request, timeout=15) as r:
                    return r.status, json.load(r)
            except urllib.error.HTTPError as e:
                with e:
                    return e.code, json.load(e)
        except (OSError, HTTPException, ValueError) as e:
            raise RunnerDown(type(e).__name__)

    async def _wait(self, job_id: str, status) -> str:
        misses, shown = 0, ""
        while True:
            await asyncio.sleep(self.valves.POLL_SECONDS)
            try:
                code, job = await asyncio.to_thread(self._call, "GET", f"/research/{job_id}")
                misses = 0
            except RunnerDown:
                misses += 1
                if misses < 5:
                    continue
                await status("Research: lost contact with the runner")
                return NOT_RUNNING
            if code != 200:
                await status("Research: stopped")
                return REFUSED.get(code, "The runner no longer knows this run (was it restarted?). Resend to start again.")
            if job["state"] == "done":
                await status("Research: done")
                return _safe(job["report"])
            if job["state"] != "running":
                await status(f"Research: {job['state']}")
                return f"The research run was {job['state']}." if job["state"] == "cancelled" else (
                    f"The research run failed: {_safe(job.get('error') or 'no reason given')}")
            line = job["log"][-1] if job["log"] else "starting"
            if line != shown:
                shown = line
                await status(f"Research: {line[:200]}", done=False)

    # ------------------------------------------------------------------ hook
    async def pipe(self, body: dict, __event_emitter__=None, __task__=None, __task_body__=None, __files__=None) -> str:
        if __task__:
            # Titles, tags etc. are asked of the chat's model: answer without starting a run
            messages = (__task_body__ or {}).get("messages") or body.get("messages") or []
            first = next((_text(m) for m in messages if m.get("role") == "user"), "")
            title = " ".join(first.split())[:60] or "Research"
            return json.dumps({"title": title}) if str(__task__) == "title_generation" else title

        async def status(text, done=True):
            if __event_emitter__:
                await __event_emitter__({"type": "status", "data": {"description": text, "done": done}})

        # Open WebUI pastes text from attachments and web search into the message, and the question
        # becomes web queries
        if __files__:
            return "Research uses only your question. Remove attached files, turn off Web Search, then resend."
        question = next((_text(m) for m in reversed(body.get("messages") or []) if m.get("role") == "user"), "")
        request = {
            "question": question,
            "rounds": self.valves.ROUNDS,
            "max_sources": self.valves.MAX_SOURCES,
            "report_model": self.valves.REPORT_MODEL,
        }
        await status("Research: starting", done=False)
        start = asyncio.ensure_future(asyncio.to_thread(self._call, "POST", "/research", request))
        try:
            code, reply = await asyncio.shield(start)
            if code == 202:
                return await self._wait(reply["id"], status)
        except RunnerDown:
            await status("Research: runner not running")
            return NOT_RUNNING
        except asyncio.CancelledError:
            with suppress(RunnerDown):
                code, reply = await start
                if code == 202:
                    await asyncio.to_thread(self._call, "POST", f"/research/{reply['id']}/cancel", {})
            raise
        await status("Research: not started")
        return REFUSED.get(code) or f"The run was not started: {reply.get('error', f'error {code}')}."
