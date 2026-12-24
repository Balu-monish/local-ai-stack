"""
title: Tor only
description: Guard for web access. When on, any message that could go online (web search, links) is sent only if the stack is verified to be in Tor mode; otherwise it is blocked. Switch modes with tor-on.bat / tor-off.bat.
version: 1.0.0
"""

import asyncio
import json
import os
import re
import socket
import time
import urllib.request
from typing import Optional

from pydantic import BaseModel, Field

URL_IN_TEXT = re.compile(r"https?://\S+", re.I)


class TorNotVerified(Exception):
    pass


class Filter:
    class Valves(BaseModel):
        priority: int = Field(default=-100, description="Runs before other filters.")
        TOR_PROXY: str = Field(default="http://tor:8118", description="Tor's HTTP tunnel inside the stack.")
        CHECK_URL: str = Field(default="https://check.torproject.org/api/ip")
        CACHE_SECONDS: int = Field(default=300, description="How long a successful Tor check is trusted.")

    # Shown in the chat's integrations menu, next to Web Search
    toggle = True
    icon = (
        "data:image/svg+xml;base64,"
        "PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCAyNCAyNCIgZmlsbD0ibm9uZSIgc3Ryb2tlPSJj"
        "dXJyZW50Q29sb3IiIHN0cm9rZS13aWR0aD0iMiIgc3Ryb2tlLWxpbmVjYXA9InJvdW5kIiBzdHJva2UtbGluZWpvaW49InJvdW5kIj48cmVj"
        "dCB4PSI1IiB5PSIxMSIgd2lkdGg9IjE0IiBoZWlnaHQ9IjEwIiByeD0iMiIvPjxwYXRoIGQ9Ik04IDExVjdhNCA0IDAgMCAxIDggMHY0Ii8+"
        "PC9zdmc+"
    )

    def __init__(self):
        self.valves = self.Valves()
        self._verified_at = 0.0
        self._exit_ip = ""

    # ------------------------------------------------------------------ checks
    def _verify_tor_only(self) -> str:
        """Raise TorNotVerified unless (1) web traffic is set to go through Tor, (2) Tor confirms it,
        and (3) there is no direct route to the internet. Returns the Tor exit IP."""
        proxy = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy") or ""
        if proxy.rstrip("/") != self.valves.TOR_PROXY.rstrip("/"):
            raise TorNotVerified("the stack is in DIRECT mode")

        try:
            socket.create_connection(("1.1.1.1", 443), timeout=3).close()
            raise TorNotVerified("Open WebUI has a direct route to the internet")
        except TorNotVerified:
            raise
        except Exception:
            pass  # blocked, as it should be

        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({"http": self.valves.TOR_PROXY, "https": self.valves.TOR_PROXY}))
        try:
            data = json.load(opener.open(self.valves.CHECK_URL, timeout=30))
        except Exception as e:
            raise TorNotVerified(f"Tor isn't reachable ({type(e).__name__})")
        if data.get("IsTor") is not True:
            raise TorNotVerified("traffic is not going through Tor")
        return data.get("IP", "?")

    @staticmethod
    def _could_go_online(body: dict) -> list[str]:
        reasons = []
        if (body.get("features") or {}).get("web_search"):
            reasons.append("web search")
        if body.get("model") == "research":
            reasons.append("a research run")
        messages = body.get("messages") or []
        last_user = next((m for m in reversed(messages) if m.get("role") == "user"), None)
        if last_user:
            content = last_user.get("content")
            if not isinstance(content, str):
                content = " ".join(p.get("text", "") for p in content or [] if isinstance(p, dict))
            if URL_IN_TEXT.search(content or ""):
                reasons.append("a link in your message")
        for f in body.get("files") or []:
            if f.get("type") in ("web", "url", "youtube"):
                reasons.append("an attached web page")
                break
        return reasons

    # ------------------------------------------------------------------ hook
    async def inlet(self, body: dict, __event_emitter__=None) -> dict:
        async def status(text, done=True):
            if __event_emitter__:
                await __event_emitter__({"type": "status", "data": {"description": text, "done": done}})

        reasons = self._could_go_online(body)
        if not reasons:
            await status("Tor only: on (this message stays local)")
            return body

        if time.time() - self._verified_at > self.valves.CACHE_SECONDS:
            await status("Tor only: verifying…", done=False)
            try:
                self._exit_ip = await asyncio.to_thread(self._verify_tor_only)
                self._verified_at = time.time()
            except TorNotVerified as e:
                self._verified_at = 0.0
                await status(f"Tor only: BLOCKED, {e}")
                raise Exception(
                    f"Tor only is on, but {e}. Nothing was sent ({', '.join(reasons)}). "
                    "Double-click tor-on.bat (or run .\\stack-mode.ps1 tor), wait for it to finish, then resend. "
                    "Or turn the Tor only toggle off."
                )
        await status(f"Tor only: verified, {', '.join(reasons)} via Tor (exit {self._exit_ip})")
        return body
