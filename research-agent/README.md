# Research agent

Local research reports with citations, built on the local AI stack (see `D:\Projects\Local stack\local-ai-stack-plan.md`, phase 5).

```
plan queries (qwen3.5:9b)
  -> round: search (SearXNG) -> fetch pages / PDFs (trafilatura / Docling)
            -> notes per page with verbatim quotes (qwen3.5:9b) -> drop notes whose quote isn't in the page
  -> find gaps in the notes (qwen3.5:9b) -> new queries for the gaps -> another round
     ... until no important gaps, the round or source limit, or a round adds few notes
  -> report from the notes only (gpt-oss:20b) -> references added by code, citations checked
```

## Run

```
cd research-agent
.\.venv\Scripts\python.exe -m research_agent "tactile sensing for robot hands, 2024-26"
```

Options:

| Option | Default | Meaning |
|---|---|---|
| `--rounds N` | 3 | Maximum rounds; `--rounds 1` is a single pass with no gap rounds |
| `--max-sources N` | 12 | Pages read in round 1 |
| `--max-total-sources N` | 30 | Pages read across all rounds |
| `--report-model` | gpt-oss:20b | `qwen3.5:9b` is faster but writes a weaker report |
| `--notes-model` | qwen3.5:9b | Model that plans, takes notes and finds gaps |

Each gap round reads up to 8 more pages. A gap round that adds fewer than 8 notes ends the loop.

Needs Ollama (127.0.0.1:11434), SearXNG (127.0.0.1:8888) and Docling (127.0.0.1:5001) running.

## Output

Each run writes a folder under `runs\`:

| File | Contents |
|---|---|
| `report.md` | The report, with a references list built from the sources actually cited |
| `notes.json` | Notes kept (quote found in the page) and dropped (quote not found) |
| `sources.json` | Every source tried, and whether it was read, too short, or failed |
| `usage.json` | Every model call: tokens in/out, time, and whether it stayed within 16K |
| `rounds.json` | Each round's queries, the gaps they targeted, sources and notes added, and why the loop stopped |
| `log.txt` | The progress log |

## Guarantees so far (5a)

- Every model call stays within 16K tokens: checked before each call, recorded after.
- Notes must quote the page word for word; notes whose quote can't be found are dropped.
- The report only sees notes, not pages, and cites by source number. The references list is built by code, so URLs can't be invented. Citations to sources with no notes are flagged.
- Page text is treated as untrusted data in the prompts.

## Still to do

- 5c: privacy: `--tor` option (fetches via `socks5h`), locked-down network, `--no-save`
- 5d: search your own documents (Open WebUI knowledge) alongside the web, plus open-access scholarly sources; never send private document text as a web query
- 5e: run it from Open WebUI
- 5f: check every citation against its source
