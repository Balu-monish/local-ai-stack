"""Settings for the research agent. Override any endpoint with an environment variable."""

import os
from dataclasses import dataclass


@dataclass
class Config:
    # Local services (all bound to 127.0.0.1)
    ollama_url: str = os.getenv("RA_OLLAMA_URL", "http://127.0.0.1:11434")
    searxng_url: str = os.getenv("RA_SEARXNG_URL", "http://127.0.0.1:8888")
    docling_url: str = os.getenv("RA_DOCLING_URL", "http://127.0.0.1:5001")

    # Models: the small one plans and takes notes, the big one writes the report
    notes_model: str = "qwen3.5:9b"
    report_model: str = "gpt-oss:20b"

    # Every model call must fit in this many tokens (prompt + output)
    num_ctx: int = 16384

    # Search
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

    # Report: how much note text goes into the single report call (~8k tokens)
    report_notes_chars: int = 32000

    fetch_timeout: float = 30.0
