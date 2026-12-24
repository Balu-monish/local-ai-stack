# Local AI Stack

**A private AI workstation for one Windows PC.** Chat with local models, ask questions about your own documents, search the web, talk to it by voice, and run a research agent that reads dozens of sources and writes a cited report. No cloud AI service is involved, every service listens on `127.0.0.1` only, and all web traffic leaves through Tor.

One installer sets up all of it: `install.bat`.

---

## Contents
- [Features](#features)
- [How it fits together](#how-it-fits-together)
- [Requirements](#requirements)
- [Quick start](#quick-start)
- [Using it](#using-it)
- [Configuration](#configuration)
- [Performance](#performance)
- [Privacy](#privacy)
- [Updating](#updating)
- [Troubleshooting](#troubleshooting)
- [Uninstall](#uninstall)
- [Repository layout](#repository-layout)
- [Roadmap](#roadmap)
- [Credits and licences](#credits-and-licences)

---

## Features
- **Chat** with `qwen3.5:9b` on your GPU, with an optional uncensored secondary model.
- **Your documents:** upload PDFs and Office files. They are parsed by Docling, embedded with `nomic-embed-text`, and searched with hybrid (keyword + semantic) search and a local reranker.
- **Web search** through a private SearXNG instance, routed through Tor; answers cite the pages they used.
- **Voice:** speech to text with faster-whisper, text to speech with Kokoro, both local.
- **Save & erase:** one button saves a chat as a Markdown file to a folder you pick, then erases it (and its uploaded files) from Open WebUI.
- **Research agent:** plans searches, reads pages and PDFs, takes notes with verbatim quotes (and drops any quote it can't find in the source), looks for gaps, searches again, then writes a cited report with `gpt-oss:20b`. Every model call fits in a 16K context.
- **Private by default:** offline mode, no telemetry, no update checks, no cloud connections, nothing reachable from the network.
- **Locked-down network:** the containers have no route to the internet at all; the only way out is Tor, so even a misconfigured or updated container can't connect out directly.
- **Tuned for an 8 GB GPU:** flash attention, 8-bit KV cache, no extra model calls after each reply.

## How it fits together
```
                    you (browser at localhost:3000, or the terminal)
                                       │
           ┌───────────────────────────┴───────────────────────────┐
           ▼                                                       ▼
   Open WebUI (Docker)                                   Research agent (Python)
   chat · documents · web search · voice                 plan → search → read → notes
   ├─ faster-whisper (speech to text)                    → find gaps → repeat → cited report
   └─ bge-reranker-base (reranking)                                │
           │            │            │            │                │
           ▼            ▼            ▼            ▼                ▼
        Ollama       SearXNG      Docling       Kokoro      (uses Ollama, SearXNG, Docling, Tor)
     (native, GPU)  (web search)  (PDF → text)  (speech)
                        │
                        ▼
                       Tor ──────────────▶ internet (search engines, web pages)
```
Ollama runs natively on Windows for direct GPU access; everything else runs in Docker.

**Network:** the containers sit on an internal Docker network with no route to the internet or the host. Two small containers bridge it:
- **gateway** (nginx, fixed TCP forwards only): publishes the service ports on `127.0.0.1` and forwards the containers' calls to Ollama on the host.
- **tor**: the only way out. SearXNG searches and Open WebUI page fetches go through it; the research agent uses it on `127.0.0.1:9050`.

## Requirements
| | Minimum | Tested on |
|---|---|---|
| OS | Windows 11 | Windows 11 Home |
| GPU | NVIDIA, 8 GB VRAM, current driver | RTX 4060 Laptop, 8 GB |
| RAM | 16 GB (24 GB+ for `gpt-oss:20b`) | 24 GB |
| Disk | about 35 GB free (42 GB with the optional model) | internal SSD |

Install these first, because they need admin rights and a reboot:
- [Docker Desktop](https://www.docker.com/products/docker-desktop/), which also sets up WSL 2. Start it before installing.
- [Python 3.12](https://www.python.org/downloads/), for the research agent.

## Quick start
1. Download or clone this repository.
2. Double-click **`install.bat`**.
3. When asked, start **Ollama** from the Start menu.
4. Open http://localhost:3000 and create your account. The first account becomes the admin, and sign-ups then close.
5. Run `.\scripts\install-functions.ps1` to add the Save & erase button (the installer does this itself on a re-run once the account exists).

The first install downloads about 27 GB, which takes 1–2 hours on a typical connection. The installer is safe to re-run: finished steps are skipped and interrupted downloads resume.

### Installer options
```powershell
.\install.ps1                                    # defaults: D:\AI (C:\AI if there is no D:), gpt-oss included
.\install.ps1 -InstallDir E:\AI                  # put Ollama and the models elsewhere
.\install.ps1 -WithAbliterated                   # add the uncensored secondary model (~6.6 GB)
.\install.ps1 -SkipReportModel                   # under 24 GB RAM: skip gpt-oss:20b (~13 GB)
.\install.ps1 -WslMemoryGB 8                     # memory cap for Docker (default 6 GB)
.\install.ps1 -SkipCoding                        # skip opencode (it needs Node.js with npm)
.\install.ps1 -Rebrand                           # de-branded Open WebUI; see "Credits and licences"
```

### What the installer does
1. Checks the GPU, RAM, disk space, Docker and Python.
2. Installs Ollama into `<InstallDir>\ollama` and sets its environment variables: models folder, flash attention, `q8_0` KV cache, 16K context, two loaded models, 30-minute keep-alive.
3. Sets the WSL memory cap in `%USERPROFILE%\.wslconfig`.
4. Generates random secrets into `.env`.
5. Starts the containers from `docker-compose.yml`, with every setting preconfigured.
6. Downloads the reranker and whisper models once, so Open WebUI can run fully offline.
7. Pulls the Ollama models.
8. Creates the research agent's virtual environment and runs a health check of every service.

## Using it
### Chat, documents, web search, voice
Open http://localhost:3000.
- **Documents:** attach files to a chat, or build a reusable collection under Workspace > Knowledge.
- **Web search:** toggle it per message with the globe icon.
- **Voice:** use the microphone for dictation, or the headphones icon for a spoken conversation.
- **Save & erase:** under any reply, click the download-arrow icon. A popup offers `D:\AI\chat-archive` (type another folder inside it, or just a subfolder name such as `projects\robotics`). The chat is saved as a readable Markdown file, and only once the file is safely on disk is the chat erased, along with any files you uploaded to it and their search index; the database is then compacted so the deleted text doesn't linger. Cancel keeps the chat. For chats you never want stored at all, use **Temporary Chat** in the model selector; the same button then just **saves** it (there is nothing stored to erase).
- **Thinking** is off by default for speed. Turn it on for a hard question in Chat Controls > Advanced Params > Think.

### Research agent
```powershell
cd research-agent
.\.venv\Scripts\python.exe -m research_agent "tactile sensing for robot hands, 2024-26"
```
Each run writes a folder under `research-agent\runs\` with the report, every source, all notes (kept and dropped), per-round details and model usage. Runs are never committed. See [`research-agent/README.md`](research-agent/README.md) for all options (`--rounds`, `--max-sources`, `--report-model`, ...).

- **Your own documents too:** add `--docs "collection name"` to search an Open WebUI knowledge collection alongside the web. Needs a one-time API key; words found only in your documents are never put in a web query.
- **Check a report's citations:** `.\.venv\Scripts\python.exe -m research_agent.citecheck runs\<run folder>` compares each citation with the saved source text and writes `verification.json`. Treat the labels as pointers for your own check, not as proof.
- **From the chat:** run `.\scripts\install-functions.ps1` once, start `.\scripts\start-research-runner.ps1` and keep its window open, then pick **Research** as the model and send your question. One run at a time. Runs are saved under `research-agent\runs\` even when started from a Temporary Chat.

### Coding (opencode, local models)
```powershell
.\scripts\install-coding.ps1     # once: installs opencode, its config and the coding rules
cd C:\path\to\your\project
opencode
```
- **Local only:** opencode talks to Ollama on 127.0.0.1 (`qwen3.5:9b` by default; pick another local model with `/models`). Nothing is sent to a cloud provider, update checks are off, the free hosted models are hidden, and web fetch/search are denied.
- **Good for small, well-scoped edits.** The 9B model has 16K of context, and opencode's own instructions take a large part of it. The config tells opencode the real 16K limit so it compacts long sessions instead of letting Ollama silently cut the start of the prompt.
- **Permissions:** reading and `git status/diff/log` are free; every edit and command asks first; `git push` is denied.
- **Rules:** [`coding/AGENTS.md`](coding/AGENTS.md), the Karpathy guidelines (think first, keep it simple, change only what's asked, verify) plus a handoff rule: the agent reads `HANDOFF.md` at the start of a session and updates it when you say "handoff" or a task is done.
- opencode doesn't pick up other coding assistants' rule files or skills (`OPENCODE_DISABLE_CLAUDE_CODE=1`).

## Configuration
| What | Where |
|---|---|
| Open WebUI settings, container images and ports | `docker-compose.yml` |
| Secrets, Open WebUI image choice, chat archive folder | `.env` (generated; never committed) |
| Save & erase options (keep thinking, compact database) | Admin Panel > Functions > Save & erase > Valves |
| SearXNG engines and options | `config/searxng/settings.yml` |
| Research agent limits and models | `research-agent/research_agent/config.py` |
| opencode model, limits and permissions; coding rules | `coding/opencode.jsonc`, `coding/AGENTS.md` (copied to `~/.config/opencode/` by `scripts/install-coding.ps1`) |
| Ollama settings | user environment variables `OLLAMA_*` |

> Open WebUI applies the settings in `docker-compose.yml` on **first start only**. After that, changes made in its Admin Panel are stored in its database and take priority.

## Performance
Measured on the reference laptop (RTX 4060 Laptop 8 GB, Ryzen 7 7435HS, 24 GB RAM):

| | Speed |
|---|---|
| `qwen3.5:9b` chat, 16K context | ~34 tokens/s (about 88% of the model on the GPU) |
| `gpt-oss:20b` | ~26 tokens/s, ~60 s to load from cold |
| Research run, 3 rounds | ~33 min: 28 sources read, 23 cited, ~580 verified notes |

## Privacy

### Tor mode and direct mode
| | **Tor mode** (default) | **Direct mode** |
|---|---|---|
| Web search (SearXNG) | through Tor only; refuses to start without it | your normal connection; more engines answer (Google, DuckDuckGo, Brave) |
| Open WebUI page fetches | through Tor only | normal connection |
| Research agent | through Tor only; stops if Tor isn't working | normal connection |
| Docling, Kokoro, Ollama | never online | never online |

Switch with a double-click on **`tor-on.bat`** / **`tor-off.bat`**, or:
```powershell
.\stack-mode.ps1 tor       # switches, then runs the privacy check; says so loudly if anything could leak
.\stack-mode.ps1 direct
.\stack-mode.ps1           # show the current mode
```
**"Tor only" toggle in the chat box:** open the integrations menu next to the message box (where Web Search is) and switch on **Tor only** (lock icon). While it's on, any message that could go online (web search, or a link in your message) is sent only after the stack is verified to be in Tor mode: settings point at Tor, Tor confirms the traffic, and Open WebUI has no direct route out. The status line shows `Tor only: verified … via Tor (exit …)`. If the stack is in direct mode or Tor is down, the message is **blocked** and nothing is sent. Local-only messages are unaffected. The toggle doesn't switch modes itself (that would mean giving Open WebUI control of Docker); use `tor-on.bat` for that.

In Tor mode there is no per-run or per-setting way around Tor: the containers have no other route to the internet. Switching restarts Open WebUI and SearXNG (about 30 s); chats and settings are kept. The mode covers the stack only: your browser and other apps keep using your normal connection.

### What's protected
- Every model runs locally; prompts and documents never leave the machine.
- All services bind to `127.0.0.1`, so nothing is reachable from your network.
- Open WebUI runs in offline mode, with telemetry, update checks, community sharing and the OpenAI connection turned off.
- **What leaves the machine (Tor mode):** web search queries and page fetches, and only through **Tor**: search engines and websites see a Tor exit address, not yours, and your internet provider sees only Tor traffic.
- **Enforced, not just configured:** the containers are on an internal network with no route out. Only the `tor` container can reach the internet, so a wrong setting or an update that adds an outbound call can't leak around it.
- **The research agent** fetches pages through Tor too, checks that it really does before each run, and stops if Tor isn't working.
- **Ollama** runs with cloud features off (`OLLAMA_NO_CLOUD=1`) and automatic updates off.
- **Trade-offs:** some search engines (Google, DuckDuckGo, Brave) and many publishers block Tor, so results lean on Tor-friendly engines (Startpage, Mojeek, Wikipedia) and open scholarly sources (arXiv, PubMed, Crossref, Semantic Scholar, OpenAlex). Fetches are slower.
- **Tor doesn't hide what you search for.** Leave names and other identifying details out of queries.
- **Outside the stack** (Windows settings worth changing):
  - Privacy & security > Diagnostics & feedback: optional diagnostic data and tailored experiences off
  - Privacy & security > General: advertising ID and the other options off
  - Bluetooth & devices > Mobile devices (Phone Link, cross-device): off
  - Windows Security > Virus & threat protection: automatic sample submission off
  - Docker Desktop > Settings > General: "Send usage statistics" off
  - Encrypt the drive the stack lives on (Device encryption, or VeraCrypt)
  - Keep `D:\AI` and saved chats out of OneDrive

## Updating
```powershell
docker compose pull
docker compose up -d --build
.\scripts\check-privacy.ps1      # confirm the only way out is still Tor
```
SearXNG, Docling and Kokoro are pinned to exact image versions (by digest in `docker-compose.yml`), so they only change when you change the digest. Run `scripts\check-privacy.ps1` after any update.
If you use the rebranded image, rebuild it after pulling: `docker build -t local-ai-webui .\open-webui-custom`. The build fails loudly if an Open WebUI update breaks the rebrand. Update Ollama models with `ollama pull <model>`.

## Troubleshooting
| Problem | Fix |
|---|---|
| Ollama doesn't respond on port 11434 | Start it from the Start menu (not from a script or terminal). Check nothing else holds the port: `netsh interface portproxy show all` (an old WSL forwarding rule can block it). |
| Models are stored in the wrong folder | The Ollama app keeps its own models folder in `%LOCALAPPDATA%\Ollama\db.sqlite` that overrides `OLLAMA_MODELS`; re-run the installer, which fixes it. |
| Replies are slow | Close GPU-heavy apps (games, browsers with hardware acceleration). Leave thinking off unless needed. |
| Containers restart or get killed | Raise the WSL memory cap: `.\install.ps1 -WslMemoryGB 8`, then `wsl --shutdown` and restart Docker Desktop. |
| An uploaded PDF takes long or shows no text | Docling runs on the CPU, so large or scanned PDFs take a while; check `docker logs docling`. |
| Web search returns little | Many engines block or rate-limit Tor exits for a few minutes; retry later, or enable more engines in `config/searxng/settings.yml`. |
| SearXNG won't start | It refuses to run unless its traffic goes through Tor. Check `docker logs tor`; Tor needs a minute to connect at start. |
| Research agent says "STOPPED: can't reach the internet through Tor" | Start the stack (`docker compose up -d`) and wait for `tor` to be healthy (`docker ps`), or switch to direct mode. |
| No "Tor only" toggle in the chat box | Run `.\scripts\install-functions.ps1`, then reload the page. |
| The Research model says the runner isn't answering | Run `.\scripts\start-research-runner.ps1` and keep its window open. After updating from an older version, also run `docker compose up -d --force-recreate gateway` once. |
| No Save & erase button under replies | Run `.\scripts\install-functions.ps1` (needs your account to exist), then reload the page. |
| Save & erase says the folder isn't allowed | Only folders inside the archive folder (`CHAT_ARCHIVE_DIR` in `.env`) are shared with Open WebUI. To use another location, change `CHAT_ARCHIVE_DIR`, run `docker compose up -d`, then `.\scripts\install-functions.ps1`. |
| Changes to `docker-compose.yml` have no effect | See the first-start note under [Configuration](#configuration). |

## Uninstall
```powershell
.\uninstall.ps1               # remove the containers, keep your data
.\uninstall.ps1 -RemoveData   # also delete chats, accounts, documents and settings (asks to confirm)
```
Ollama and its models are left in place: uninstall Ollama from Settings > Apps, then delete the models folder.

## Repository layout
```
install.bat                 one-click installer (runs install.ps1)
install.ps1                 installer: checks, Ollama, containers, models, research agent, health check
uninstall.ps1               removes the containers (and optionally the data)
stack-mode.ps1              switch Tor mode / direct mode (tor-on.bat, tor-off.bat)
docker-compose.direct.yml   direct-mode overlay (applied by stack-mode.ps1)
docker-compose.yml          Open WebUI, SearXNG, Docling, Kokoro, with Open WebUI settings
.env.example                template for .env (secrets are generated at install)
config/searxng/             SearXNG settings for Tor mode (engines, searches through Tor)
config/searxng-direct/      SearXNG settings for direct mode
tor/                        Tor client image (the only route to the internet)
gateway/                    nginx forwards between the locked-down network and the host
scripts/fetch-models.py     one-off reranker and whisper download
scripts/check-privacy.ps1   checks that no container can reach the internet except through Tor
scripts/install-functions.ps1  adds or updates the Open WebUI add-ons
scripts/start-research-runner.ps1  lets the Research model in Open WebUI start runs
open-webui-functions/       Open WebUI add-ons (Save & erase, Tor only, Research)
open-webui-custom/          optional de-branded Open WebUI image (Dockerfile + rebrand.py)
research-agent/             the research agent (Python)
coding/                     opencode config and coding rules (AGENTS.md)
scripts/install-coding.ps1  installs opencode and copies its config and rules
```

## Roadmap
- **More accurate citation checking**, measured against hand-labelled citations.
- **Live testing** of document search in research runs and of the Research model in Open WebUI.

## Credits and licences
This repository's own code is under the [MIT License](LICENSE).

This project ties together, and does not include, these components, each under its own licence:
[Ollama](https://github.com/ollama/ollama) ·
[Open WebUI](https://github.com/open-webui/open-webui) ·
[SearXNG](https://github.com/searxng/searxng) ·
[Docling](https://github.com/docling-project/docling-serve) ·
[Kokoro-FastAPI](https://github.com/remsky/Kokoro-FastAPI) ·
[faster-whisper](https://github.com/SYSTRAN/faster-whisper) ·
[trafilatura](https://github.com/adbar/trafilatura) ·
[opencode](https://github.com/anomalyco/opencode) ·
the coding rules in `coding/AGENTS.md` from [andrej-karpathy-skills](https://github.com/forrestchang/andrej-karpathy-skills) (MIT) ·
the Qwen, gpt-oss, nomic-embed-text and BGE models.

**About `-Rebrand`:** Open WebUI's licence forbids removing its branding, except for deployments with 50 or fewer end users in any rolling 30-day period (and a few other cases). The rebrand is off by default; use it only if your deployment meets those terms.
