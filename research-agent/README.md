# Research agent

Local research reports with citations, built on the local AI stack (see the main [README](../README.md)).

```
plan queries (qwen3.5:9b)
  -> round: search (SearXNG, queries in parallel) -> fetch pages / PDFs (trafilatura / Docling;
            the next 3 pages download in the background while the model takes notes)
            arXiv abstract links read as full text (HTML, else PDF); a blocked or stub page with a DOI
            is replaced by an open-access copy found through OpenAlex (only the DOI is sent, via Tor)
            -> notes per page with verbatim quotes (qwen3.5:9b) -> drop notes whose quote isn't in the page
            -> each source labelled by type from its URL: peer-reviewed > preprint > institutional
               > news / web > vendor/market
  -> find gaps in the notes (qwen3.5:9b) -> new queries for the gaps -> another round
     ... until no important gaps (round 2: high or medium; later rounds: high only),
         the round or source limit, or a round adds few notes
  -> report, section by section:
       off-topic check: each source judged on / partly / off the question (qwen3.5:9b);
         off-topic sources and notes rated below 3 are left out, partly relevant sources keep only notes rated 4-5
       where sources disagree: similar claims from different sources grouped (nomic-embed-text),
         each group checked for real disagreement (qwen3.5:9b)
       outline: 3-6 sections (qwen3.5:9b); each note goes to its closest section (embeddings)
       each section written from its own notes (gpt-oss:20b), better sources first
       summary + gaps and limitations (gpt-oss:20b), from the written sections and the open gaps
     -> citations not backed by that part's notes removed and reported; references built by code
     -> sentences resting only on vendor/market sources that don't say so get "(market/vendor source)"
     -> images and embedded HTML removed, so opening a report never loads anything from the web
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
| `--docs NAME` | none | Also search this Open WebUI knowledge collection (repeat for more); see "Your documents" |
| `--no-save` | off | Print the report and write nothing to disk |

Each gap round reads up to 8 more pages. A gap round that adds fewer than 8 notes ends the loop.

Needs Ollama (127.0.0.1:11434), SearXNG (127.0.0.1:8888), Docling (127.0.0.1:5001) and Tor (127.0.0.1:9050) running.

## Your documents

`--docs "collection name"` searches an Open WebUI knowledge collection (Workspace > Knowledge) alongside the web. Each round's queries also go to Open WebUI's own document search (hybrid search and reranker), and the best-matching documents are read in full and noted like web pages, labelled "your document". Up to 4 documents are read per round.

One-time setup:
1. Admin Panel > Settings > General: turn on **Enable API Keys** and **API Key Endpoint Restrictions**, with allowed endpoints `/api/v1/knowledge,/api/v1/retrieval/query/collection,/api/v1/files` (new installs have this already).
2. Settings > Account > API Keys: create a key and add `OPEN_WEBUI_API_KEY=sk-...` to the repo's `.env`.

```
.\.venv\Scripts\python.exe -m research_agent "your question" --docs "my papers"
```

**Document text stays local.** Documents are searched and read on 127.0.0.1 only. Web queries in gap rounds are written by the model after it has seen notes from your documents, so each one is checked before it is sent: a query containing any word or number that appears in your documents but not in the question, the web pages read or the web search results is used on your documents only, and logged as kept off the web (`rounds.json`, `withheld`). The gap prompt also tells the model never to put details from your documents into queries. The run folder (`notes.json`, `pages\`) holds document text; use `--no-save` to keep none.

## From Open WebUI

`..\scripts\start-research-runner.ps1` starts a small local service (`research_agent/runner.py`) that the **Research** model in Open WebUI calls. It listens on 127.0.0.1:8765, asks for the token in `.env` (`RESEARCH_RUNNER_TOKEN`, created by `install-functions.ps1`), and only accepts a question and a few limited options. One run at a time. The run itself is the same as from the terminal, including the Tor check. Runs are saved in `runs\ui-<id>\`, also when started from a Temporary Chat.

## Checking and testing

```
.\.venv\Scripts\python.exe -m research_agent.citecheck runs\<run>                              # check a report's citations
.\.venv\Scripts\python.exe -m research_agent.rereport runs\<run> --report-model qwen3.5:9b     # new report from saved notes
.\.venv\Scripts\python.exe -m research_agent.promptcheck runs\<run> --repeat 3                 # old prompts vs new, on your models
python -m pytest tests                                                                         # offline tests, no models needed
```

## Privacy

- **The agent follows the stack's mode** (`..\stack-mode.ps1 tor|direct`). In **Tor mode** (default), page fetches go through Tor only (`socks5h`, so DNS lookups go through Tor too), with the same headers Tor Browser sends.
- **Kill switch:** before a run, the agent checks with check.torproject.org that its traffic really leaves through Tor. If not, it stops. In Tor mode there is no per-run way around this. In **direct mode**, fetches use your normal connection.
- **Searches** go through SearXNG, which itself only reaches the internet through Tor.
- Searches use the `general` and `science` categories, so arXiv, PubMed, Crossref, Semantic Scholar and OpenAlex are included.
- Expect more blocked pages than without Tor (many publishers refuse Tor exits) and slower fetches.
- `--no-save` leaves no trace on disk; otherwise runs are kept in `runs\` (never committed).

## Output

Each run writes a folder under `runs\`:

| File | Contents |
|---|---|
| `report.md` | The report, with a references list built from the sources actually cited |
| `notes.json` | Notes kept (quote found in the page) and dropped (quote not found) |
| `sources.json` | Every source tried, and whether it was read, too short, or failed |
| `usage.json` | Every model call: tokens in/out, time, and whether it stayed within 16K |
| `rounds.json` | Each round's queries, the gaps they targeted, sources and notes added, why the loop stopped, and the gaps still open |
| `analysis.json` | The report's sections (notes assigned and used, words), the disagreements found with the claims behind them, each source's topic verdict, and how many notes were left out of the report and why |
| `pages/<id>.txt` | The full text read from each source (numbered as in `sources.json`); the notes model saw up to the first two 24k-character chunks of it. Used to check citations without fetching again |
| `log.txt` | The progress log |

## Guarantees

- Every model call stays within 16K tokens: checked before each call, recorded after.
- Notes must quote the page word for word; notes whose quote can't be found are dropped.
- The report only sees notes, not pages, and cites by source number. The references list is built by code, so URLs can't be invented. Each section may only cite sources in the notes it was given; any other citation is removed and listed in the run summary.
- Reference markers copied from papers into notes (like "[34]") are stripped, so they can't be mistaken for source numbers.
- Source types are a heuristic from the URL (domain, DOI, journal paths), not a check of the page.
- Notes from sources judged off topic never reach the report; they stay in `notes.json`.
- Page text is treated as untrusted data in the prompts.
- In Tor mode, no page is fetched outside Tor.
- With `--docs`, no word or number found only in your documents is sent in a web query.

## Still to do

- Test `--docs` and the Research model against a live Open WebUI
- Citation checker accuracy; then a full run checked end to end
