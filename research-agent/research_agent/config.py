"""Settings for the research agent. Override any endpoint with an environment variable."""

import os
from dataclasses import dataclass, field
from pathlib import Path


def env_value(name: str) -> str:
    """A setting from the repo's .env (secrets and the stack mode live there; it is never committed).
    RA_ENV_FILE points at another .env, e.g. when running from a second checkout."""
    env = Path(os.getenv("RA_ENV_FILE") or Path(__file__).resolve().parents[2] / ".env")
    try:
        for line in env.read_text(encoding="utf-8").splitlines():
            if line.startswith(name + "="):
                return line.split("=", 1)[1].strip()
    except OSError:
        pass
    return ""


def stack_mode() -> str:
    """The stack's network mode (set by stack-mode.ps1): "tor" (default) or "direct"."""
    return env_value("STACK_MODE").lower() or "tor"


@dataclass
class Config:
    # Local services (all bound to 127.0.0.1)
    ollama_url: str = os.getenv("RA_OLLAMA_URL", "http://127.0.0.1:11434")
    searxng_url: str = os.getenv("RA_SEARXNG_URL", "http://127.0.0.1:8888")
    docling_url: str = os.getenv("RA_DOCLING_URL", "http://127.0.0.1:5001")

    # Privacy follows the stack's mode (stack-mode.ps1). Tor mode: page fetches go through Tor
    # (socks5h = DNS lookups inside Tor too), and if Tor isn't working the run stops; there is no
    # per-run way around it. Direct mode: normal connection.
    use_tor: bool = stack_mode() != "direct"
    tor_proxy: str = os.getenv("RA_TOR_PROXY", "socks5h://127.0.0.1:9050")
    save_run: bool = True                 # --no-save: print the report, write nothing to disk

    # Your documents (5d): Open WebUI knowledge collections searched alongside the web (--docs NAME).
    # Only on 127.0.0.1; document text never goes into a web query (see docs.QueryGuard).
    openwebui_url: str = os.getenv("RA_OPENWEBUI_URL", "http://127.0.0.1:3000")
    openwebui_api_key: str = field(default_factory=lambda: env_value("OPEN_WEBUI_API_KEY"), repr=False)
    doc_collections: list[str] = field(default_factory=list)
    docs_per_round: int = 4               # documents read per round (on top of web pages)
    doc_passages_per_query: int = 8       # passages retrieved per query and collection to rank documents

    # Models: the small one plans and takes notes, the big one writes the report
    notes_model: str = "qwen3.5:9b"
    report_model: str = "gpt-oss:20b"

    # Every model call must fit in this many tokens (prompt + output)
    num_ctx: int = 16384

    # Search
    search_categories: str = "general,science"   # science adds arXiv, PubMed, Crossref, Semantic Scholar...
    queries_per_round: int = 4
    results_per_query: int = 6
    max_sources: int = 12                 # pages read in round 1

    # Gap rounds (5b): stop at whichever limit comes first
    max_rounds: int = 3                   # 1 = single pass, no gap rounds
    max_total_sources: int = 30           # pages read across all rounds
    followup_sources_per_round: int = 8   # pages read in each gap round
    min_new_notes_per_round: int = 8      # a gap round adding fewer notes than this ends the loop
    gap_digest_chars: int = 30000         # ~7.5k tokens of notes shown to the gap check

    # Reading pages: a chunk of ~24k characters is ~6k tokens, leaving room for the prompt and notes
    page_chunk_chars: int = 24000
    max_chunks_per_page: int = 2   # long surveys: the first ~48k characters hold most of the substance
    min_page_chars: int = 500

    # Report, written section by section: an outline, then one call per section with that
    # section's own notes, then the summary. Each call stays under num_ctx.
    embed_model: str = "nomic-embed-text"
    outline_digest_chars: int = 30000     # ~7.5k tokens of notes shown when planning sections
    max_sections: int = 6
    section_notes_chars: int = 24000      # ~6k tokens of notes per section call
    summary_input_chars: int = 28000      # written sections shown to the summary call

    # Off-topic material is kept out of the report: a topic check labels each source on / partly / off
    # the question; off-topic sources are left out, partly relevant ones keep only their strongest notes
    min_report_relevance: int = 3         # notes rated below this (1-5) never reach the report
    partly_min_relevance: int = 4         # notes from sources judged "partly" on topic need at least this
    topic_claims_per_source: int = 4      # claims shown per source to the topic check
    topic_sources_per_check: int = 15

    # Where sources disagree: similar claims from different sources are grouped (by embedding
    # similarity, after removing what all notes share) and checked for real disagreement
    similar_claim_threshold: float = 0.55
    max_claim_groups: int = 30
    groups_per_check: int = 6

    fetch_timeout: float = 30.0
    # Pages fetched in the background while the model takes notes on the current one
    prefetch_pages: int = 3
