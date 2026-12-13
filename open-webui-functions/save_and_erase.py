"""
title: Save & erase
description: Save this chat as a Markdown file to a folder you choose, then erase it (and its uploaded files) from Open WebUI.
version: 1.1.0
"""

import asyncio
import re
import sqlite3
import time
from datetime import datetime
from pathlib import Path, PurePosixPath, PureWindowsPath
from types import SimpleNamespace
from typing import Optional

from pydantic import BaseModel, Field
from sqlalchemy import select

from open_webui.internal.db import get_async_db_context
from open_webui.models.chats import ChatFile, Chats
from open_webui.models.files import Files
from open_webui.models.knowledge import Knowledges
from open_webui.retrieval.vector.async_client import ASYNC_VECTOR_DB_CLIENT
from open_webui.storage.provider import Storage

DB_PATH = "/app/backend/data/webui.db"
# Temporary chats are never stored; their ids carry one of these prefixes ("local:" in older versions)
TEMPORARY_PREFIXES = ("temporary:", "local:", "local")
REASONING = re.compile(r"<details\s+type=\"reasoning\".*?</details>\s*", re.S)
TOOL_CALLS = re.compile(r"<details\s+type=\"tool_calls\".*?</details>\s*", re.S)


class Action:
    class Valves(BaseModel):
        HOST_FOLDER: str = Field(
            default=r"D:\AI\chat-archive",
            description="Windows folder mounted into the container; offered as the default in the popup.",
        )
        CONTAINER_FOLDER: str = Field(default="/archive", description="Where HOST_FOLDER is mounted in the container.")
        INCLUDE_THINKING: bool = Field(default=False, description="Keep the model's thinking blocks in the saved file.")
        COMPACT_DATABASE: bool = Field(
            default=True, description="Run VACUUM after erasing, so deleted text doesn't linger in free database space."
        )

    # Download-arrow-over-tray icon
    icon_url = (
        "data:image/svg+xml;base64,"
        "PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCAyNCAyNCIgZmlsbD0ibm9uZSIgc3Ryb2tlPSJj"
        "dXJyZW50Q29sb3IiIHN0cm9rZS13aWR0aD0iMiIgc3Ryb2tlLWxpbmVjYXA9InJvdW5kIiBzdHJva2UtbGluZWpvaW49InJvdW5kIj48cGF0"
        "aCBkPSJNMTIgM3YxMiIvPjxwYXRoIGQ9Im03IDEwIDUgNSA1LTUiLz48cGF0aCBkPSJNNCAxN3YzaDE2di0zIi8+PC9zdmc+"
    )

    def __init__(self):
        self.valves = self.Valves()

    # ---------------------------------------------------------------- folder handling
    def _resolve_folder(self, answer: str) -> tuple[Path, str]:
        """Map the folder typed in the popup to (container path, Windows path). Raises ValueError if not allowed."""
        host_root = PureWindowsPath(self.valves.HOST_FOLDER)
        text = (answer or "").strip().strip('"').strip("'").strip()
        if not text:
            rel = PureWindowsPath()
        else:
            typed = PureWindowsPath(text)
            if typed.drive or typed.root:
                try:
                    rel = PureWindowsPath(*typed.parts).relative_to(host_root)
                except ValueError:
                    # relative_to is case-sensitive; Windows paths aren't
                    if str(typed).lower().startswith(str(host_root).lower()):
                        rel = PureWindowsPath(str(typed)[len(str(host_root)):].lstrip("\\/"))
                    else:
                        raise ValueError(
                            f"Only folders inside {host_root} can be used (that is the folder shared with Open WebUI)."
                        )
            else:
                rel = typed  # a bare name = subfolder of the default folder
        if any(p in ("..", ".") for p in rel.parts):
            raise ValueError("The folder can't contain '..'.")
        container = Path(self.valves.CONTAINER_FOLDER).joinpath(*rel.parts) if rel.parts else Path(self.valves.CONTAINER_FOLDER)
        return container, str(host_root.joinpath(*rel.parts)) if rel.parts else str(host_root)

    # ---------------------------------------------------------------- markdown
    def _markdown(self, chat, body: dict) -> str:
        data = chat.chat or {}
        messages = data.get("messages") or body.get("messages") or []
        history = (data.get("history") or {}).get("messages") or {}
        current = (data.get("history") or {}).get("currentId")
        if history and current:  # follow the branch shown on screen
            chain = []
            while current and current in history:
                chain.append(history[current])
                current = history[current].get("parentId")
            messages = list(reversed(chain))

        created = datetime.fromtimestamp(chat.created_at) if chat.created_at else datetime.now()
        models = data.get("models") or []
        out = [f"# {chat.title or 'Chat'}", "",
               f"- Started: {created:%Y-%m-%d %H:%M}",
               f"- Models: {', '.join(models) if models else 'unknown'}",
               f"- Saved: {datetime.now():%Y-%m-%d %H:%M}", "", "---", ""]
        for m in messages:
            role = m.get("role")
            ts = m.get("timestamp")
            when = f" · {datetime.fromtimestamp(ts):%H:%M}" if isinstance(ts, (int, float)) else ""
            content = m.get("content") or ""
            if not isinstance(content, str):
                content = "\n".join(p.get("text", "") for p in content if isinstance(p, dict))
            if role == "user":
                out.append(f"## You{when}")
            elif role == "assistant":
                out.append(f"## {m.get('modelName') or m.get('model') or 'Assistant'}{when}")
                if not self.valves.INCLUDE_THINKING:
                    content = REASONING.sub("", content)
                content = TOOL_CALLS.sub("", content)
            else:
                out.append(f"## {role or 'message'}{when}")
            out.append("")
            out.append(content.strip())
            files = [f.get("name") or (f.get("file") or {}).get("filename") for f in (m.get("files") or [])]
            files = [f for f in files if f]
            if files:
                out.append("")
                out.append("Attached: " + ", ".join(files))
            sources = m.get("sources") or []
            urls = []
            for s in sources:
                for meta in s.get("metadata") or []:
                    u = meta.get("source") or meta.get("url")
                    if u and str(u).startswith("http") and u not in urls:
                        urls.append(u)
            if urls:
                out.append("")
                out.append("Sources:")
                out.extend(f"- {u}" for u in urls)
            out.append("")
        return "\n".join(out).rstrip() + "\n"

    @staticmethod
    def _filename(chat) -> str:
        created = datetime.fromtimestamp(chat.created_at) if chat.created_at else datetime.now()
        title = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", chat.title or "chat").strip(" .")[:80] or "chat"
        return f"{created:%Y-%m-%d %H%M} {title}.md"

    # ---------------------------------------------------------------- erasing
    async def _chat_file_ids(self, chat_id: str, chat) -> set[str]:
        ids = set()
        async with get_async_db_context() as db:
            rows = await db.execute(select(ChatFile.file_id).filter_by(chat_id=chat_id))
            ids.update(rows.scalars().all())
        for m in ((chat.chat or {}).get("history") or {}).get("messages", {}).values():
            for f in m.get("files") or []:
                fid = f.get("id") or (f.get("file") or {}).get("id")
                if fid and f.get("type", "file") == "file":
                    ids.add(fid)
        return ids

    async def _erase_file(self, file_id: str, chat_id: str) -> bool:
        """Delete an uploaded file and its search index, unless a knowledge base or another chat still uses it."""
        if await Knowledges.get_knowledges_by_file_id(file_id):
            return False
        async with get_async_db_context() as db:
            rows = await db.execute(select(ChatFile.chat_id).filter(ChatFile.file_id == file_id, ChatFile.chat_id != chat_id))
            if rows.scalars().first():
                return False
        file = await Files.get_file_by_id(file_id)
        if not file:
            return False
        if await Files.delete_file_by_id(file_id):
            try:
                await asyncio.to_thread(Storage.delete_file, file.path)
            except Exception:
                pass
            try:
                await ASYNC_VECTOR_DB_CLIENT.delete(collection_name=f"file-{file_id}")
            except Exception:
                pass
            return True
        return False

    @staticmethod
    def _vacuum() -> str:
        try:
            c = sqlite3.connect(DB_PATH, timeout=30)
            c.execute("VACUUM")
            c.close()
            return "database compacted"
        except Exception as e:
            return f"database not compacted ({type(e).__name__}); it will be on a later erase"

    # ---------------------------------------------------------------- entry point
    async def action(self, body: dict, __user__=None, __event_emitter__=None, __event_call__=None) -> Optional[dict]:
        async def status(text, done=False):
            if __event_emitter__:
                await __event_emitter__({"type": "status", "data": {"description": text, "done": done}})

        async def notify(kind, text):
            if __event_emitter__:
                await __event_emitter__({"type": "notification", "data": {"type": kind, "content": text}})

        chat_id = body.get("chat_id") or ""
        user_id = (__user__ or {}).get("id")
        if not user_id:
            await notify("error", "Couldn't tell which account this is; nothing was saved or erased.")
            return None

        temporary = not chat_id or chat_id.startswith(TEMPORARY_PREFIXES)
        if temporary:
            # Not stored anywhere: save what the browser sent; there is nothing to erase
            messages = [dict(m) for m in (body.get("messages") or [])]
            for m in messages:
                if m.get("role") == "assistant":
                    m.setdefault("model", body.get("model"))
            first_user = next((m.get("content") for m in messages if m.get("role") == "user"), "") or ""
            if not isinstance(first_user, str):
                first_user = " ".join(p.get("text", "") for p in first_user if isinstance(p, dict))
            stamps = [m.get("timestamp") for m in messages if isinstance(m.get("timestamp"), (int, float))]
            chat = SimpleNamespace(
                title="Temporary chat - " + (" ".join(first_user.split())[:60] or "untitled"),
                created_at=min(stamps) if stamps else int(time.time()),
                chat={"messages": messages, "models": [body.get("model")] if body.get("model") else []},
            )
        else:
            chat = await Chats.get_chat_by_id_and_user_id(chat_id, user_id)
            if not chat:
                await notify("error", f"Chat not found (id {chat_id}). Nothing was saved or erased.")
                return None

        answer = await __event_call__({
            "type": "input",
            "data": {
                "title": "Save this temporary chat" if temporary else "Save & erase this chat",
                "message": (
                    ("Save this temporary chat to this folder. It isn't stored in Open WebUI, so there is "
                     "nothing to erase: it disappears when you leave. " if temporary else
                     f"Save “{chat.title}” to this folder, then erase it from Open WebUI. ")
                    + f"Type another folder inside {self.valves.HOST_FOLDER}, or just a subfolder name. "
                    + "Cancel keeps the chat."),
                "placeholder": self.valves.HOST_FOLDER,
                "value": self.valves.HOST_FOLDER,
            },
        })
        if answer is None or answer is False or (isinstance(answer, dict) and not answer):
            await notify("info", "Cancelled: the chat was kept.")
            return None
        if isinstance(answer, dict):
            answer = answer.get("value", "")

        try:
            folder, shown = self._resolve_folder(str(answer))
        except ValueError as e:
            await notify("error", f"{e} The chat was kept.")
            return None

        # 1. Save, and make sure the file really is on disk before erasing anything
        await status("Saving…")
        try:
            folder.mkdir(parents=True, exist_ok=True)
            name = self._filename(chat)
            target = folder / name
            n = 2
            while target.exists():
                target = folder / f"{name[:-3]} ({n}).md"
                n += 1
            text = self._markdown(chat, body)
            target.write_text(text, encoding="utf-8")
            if target.read_text(encoding="utf-8") != text:
                raise IOError("the saved file doesn't match")
        except Exception as e:
            await status("Save failed", done=True)
            await notify("error", f"Couldn't save the chat ({e}). Nothing was erased.")
            return None
        saved_as = str(PureWindowsPath(shown) / target.name)

        if temporary:
            await status("Saved", done=True)
            await notify("success", f"Saved to {saved_as}. This temporary chat disappears when you leave it.")
            return None

        # 2. Erase: uploaded files and their index, child chats, the chat itself
        await status("Erasing…")
        erased_files = 0
        for fid in await self._chat_file_ids(chat_id, chat):
            try:
                erased_files += await self._erase_file(fid, chat_id)
            except Exception:
                pass
        for child in await Chats.get_internal_chat_ids_by_parent_id(chat_id, user_id):
            await Chats.delete_chat_by_id_and_user_id(child, user_id)
        if not await Chats.delete_chat_by_id_and_user_id(chat_id, user_id):
            await status("Saved, but not erased", done=True)
            await notify("warning", f"Saved to {saved_as}, but erasing failed. Delete the chat by hand.")
            return None

        # 3. Compact the database so the deleted text doesn't stay in free pages
        compact = await asyncio.to_thread(self._vacuum) if self.valves.COMPACT_DATABASE else ""

        extra = f", {erased_files} uploaded file(s) removed" if erased_files else ""
        await notify("success", f"Saved to {saved_as} and erased{extra}" + (f"; {compact}." if compact else "."))
        await status("Saved and erased", done=True)
        await asyncio.sleep(1.5)
        try:  # back to a new chat; the browser navigates away, so no answer comes back
            await asyncio.wait_for(
                __event_call__({"type": "execute", "data": {"code": "window.location.href = '/';"}}), timeout=5)
        except Exception:
            pass
        return None
