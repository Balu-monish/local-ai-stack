"""Register (or update) the stack's Open WebUI add-ons. Run inside the open-webui container:

    docker cp open-webui-functions open-webui:/tmp/functions
    docker exec -w /app/backend open-webui python3 /tmp/install-functions.py

Needs an account to exist (add-ons are owned by the admin). Each add-on is switched on for all models.
"""
import asyncio
import os
import sys
from pathlib import Path

sys.path.insert(0, "/app/backend")

from open_webui.models.functions import FunctionForm, FunctionMeta, Functions  # noqa: E402
from open_webui.models.users import Users  # noqa: E402
from open_webui.utils.plugin import extract_frontmatter  # noqa: E402

ADDONS = {"save_and_erase": "action", "tor_only": "filter", "research": "pipe"}


async def main():
    admin = await Users.get_super_admin_user() or await Users.get_first_user()
    if not admin:
        print("NO_ACCOUNT: create your account at http://localhost:3000 first, then run scripts\\install-functions.ps1")
        return 2
    for fid, ftype in ADDONS.items():
        content = Path(f"/tmp/functions/{fid}.py").read_text(encoding="utf-8")
        fm = extract_frontmatter(content)
        meta = FunctionMeta(description=fm.get("description", ""), manifest=fm)
        if ftype == "filter":
            # Same flag Open WebUI's own Functions screen sets for switchable filters
            meta.toggle = "\n    toggle = True" in content
        form = FunctionForm(id=fid, name=fm.get("title", fid), content=content, meta=meta)
        if await Functions.get_function_by_id(fid):
            await Functions.update_function_by_id(fid, {"content": content, "name": form.name, "meta": form.meta.model_dump()})
            print(f"updated: {fid}")
        else:
            if not await Functions.insert_new_function(admin.id, ftype, form):
                print(f"FAILED to add {fid}")
                return 1
            print(f"added: {fid}")
        await Functions.update_function_by_id(fid, {"is_active": True, "is_global": True})
        # The archive folder chosen at install becomes the popup's default (must match the mount)
        host_folder = os.environ.get("CHAT_ARCHIVE_DIR")
        if host_folder and "HOST_FOLDER" in content:
            valves = await Functions.get_function_valves_by_id(fid) or {}
            await Functions.update_function_valves_by_id(fid, {**valves, "HOST_FOLDER": host_folder})
        token = os.environ.get("RESEARCH_RUNNER_TOKEN")
        if token and "RUNNER_TOKEN" in content:
            valves = await Functions.get_function_valves_by_id(fid) or {}
            await Functions.update_function_valves_by_id(fid, {**valves, "RUNNER_TOKEN": token})
    return 0


sys.exit(asyncio.run(main()))
