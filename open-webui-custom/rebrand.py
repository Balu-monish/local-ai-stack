"""Remove Open WebUI branding from the image: name, logos, favicons, splash screens, app manifest.

Runs once at `docker build`. Re-run it (by rebuilding) after every Open WebUI update.
Allowed for this deployment by Open WebUI LICENSE clause 4 exception (i): at most 50 end users
in any rolling 30-day period. This is a single-user personal install.
"""

import os
import re
import sys
from pathlib import Path

from PIL import Image, ImageDraw

NAME = os.environ.get("BRAND_NAME", "Local AI")
SHORT = os.environ.get("BRAND_SHORT", NAME)
BG = (17, 24, 39)        # slate-900
FG = (255, 255, 255)

BACKEND = Path("/app/backend/open_webui")
BUILD = Path("/app/build")
STATIC_DIRS = [BACKEND / "static", BUILD / "static", BUILD]

TEXT_EXT = {".js", ".html", ".json", ".css", ".webmanifest", ".txt", ".md"}


def icon(size: int, transparent_bg: bool = False, dark: bool = False) -> Image.Image:
    """A plain mark: rounded square with a ring. No text, no third-party marks."""
    s = size * 4  # draw large, then downsample for smooth edges
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    fill = FG if dark else BG
    ring = BG if dark else FG
    if transparent_bg:
        d.ellipse([s * 0.18, s * 0.18, s * 0.82, s * 0.82], outline=fill, width=int(s * 0.09))
    else:
        d.rounded_rectangle([0, 0, s - 1, s - 1], radius=int(s * 0.22), fill=fill)
        d.ellipse([s * 0.27, s * 0.27, s * 0.73, s * 0.73], outline=ring, width=int(s * 0.08))
    return img.resize((size, size), Image.LANCZOS)


SVG = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">
<rect width="100" height="100" rx="22" fill="rgb{BG}"/>
<circle cx="50" cy="50" r="19.5" fill="none" stroke="rgb{FG}" stroke-width="8"/>
</svg>
"""


def replace_images():
    count = 0
    for d in STATIC_DIRS:
        if not d.is_dir():
            continue
        for p in d.iterdir():
            name = p.name.lower()
            if not p.is_file() or name == "user.png" or "marker" in name or "placeholder" in name:
                continue  # default avatar and map markers aren't branding
            if name == "favicon.svg":
                p.write_text(SVG)
            elif name == "favicon.ico":
                icon(256).save(p, format="ICO", sizes=[(16, 16), (32, 32), (48, 48), (64, 64)])
            elif name.endswith(".png") and any(k in name for k in ("favicon", "logo", "apple-touch", "web-app-manifest", "splash")):
                with Image.open(p) as old:
                    w, h = old.size
                if "splash" in name:
                    canvas = Image.new("RGBA", (w, h), (0, 0, 0, 0))
                    mark = icon(min(w, h), transparent_bg=True, dark="dark" in name)
                    canvas.paste(mark, ((w - mark.width) // 2, (h - mark.height) // 2), mark)
                    canvas.save(p)
                else:
                    icon(min(w, h)).resize((w, h), Image.LANCZOS).save(p)
            else:
                continue
            count += 1
    print(f"images replaced: {count}")


def replace_text():
    pattern = re.compile(r"Open WebUI")
    files = changed = hits = 0
    for root in (BUILD,):
        for p in root.rglob("*"):
            if p.suffix.lower() not in TEXT_EXT or not p.is_file():
                continue
            files += 1
            try:
                text = p.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                continue
            new, n = pattern.subn(NAME, text)
            if n:
                p.write_text(new, encoding="utf-8")
                changed += 1
                hits += n
    print(f"frontend: {hits} mentions replaced in {changed} of {files} files")

    hits = changed = 0
    for p in BACKEND.rglob("*.py"):
        text = p.read_text(encoding="utf-8")
        new, n = pattern.subn(NAME, text)
        if n:
            p.write_text(new, encoding="utf-8")
            changed += 1
            hits += n
    print(f"backend: {hits} mentions replaced in {changed} files")

    # App manifest short name
    for m in (BUILD / "static" / "site.webmanifest",):
        if m.exists():
            m.write_text(m.read_text().replace('"short_name": "WebUI"', f'"short_name": "{SHORT}"'))


def check():
    env = (BACKEND / "env.py").read_text()
    if f"os.getenv('WEBUI_NAME', '{NAME}')" not in env:
        sys.exit("WEBUI_NAME default was not rewritten; Open WebUI's env.py has changed, check rebrand.py")
    left = sum(p.read_text(encoding="utf-8", errors="ignore").count("Open WebUI")
               for p in BUILD.rglob("*") if p.is_file() and p.suffix.lower() in TEXT_EXT)
    print(f"remaining 'Open WebUI' in frontend text files: {left}")


if __name__ == "__main__":
    replace_images()
    replace_text()
    check()
    for pyc in BACKEND.rglob("__pycache__"):
        for f in pyc.glob("*.pyc"):
            f.unlink()
