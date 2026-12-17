"""Command line: python -m research_agent "your question" [options]"""

import argparse
import json
import re
import sys
import time
import warnings

# trafilatura pulls in urllib3, which warns about optional SOCKS support it doesn't need
warnings.filterwarnings("ignore", message=".*SOCKS support.*")
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

from .agent import ResearchAgent
from .config import Config
from .docs import DocsUnavailable
from .web import TorUnavailable


def main():
    p = argparse.ArgumentParser(prog="research_agent", description="Local cited research reports.")
    p.add_argument("question")
    p.add_argument("--report-model", help="model that writes the report (default gpt-oss:20b)")
    p.add_argument("--notes-model", help="model that plans and takes notes (default qwen3.5:9b)")
    p.add_argument("--max-sources", type=int, help="pages read in round 1 (default 12)")
    p.add_argument("--rounds", type=int, help="max rounds; 1 = single pass without gap rounds (default 3)")
    p.add_argument("--max-total-sources", type=int, help="pages read across all rounds (default 30)")
    p.add_argument("--docs", action="append", metavar="COLLECTION",
                   help="also search this Open WebUI knowledge collection (by name; repeat for more)")
    p.add_argument("--no-save", action="store_true", help="print the report only; write nothing to disk")
    p.add_argument("--out", default=str(Path(__file__).resolve().parent.parent / "runs"))
    a = p.parse_args()
    # Piped or redirected output on Windows uses an old code page; never crash on characters like
    # the model's non-breaking hyphens (files are always written as UTF-8)
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")
        except AttributeError:
            pass

    cfg = Config()
    if a.report_model:
        cfg.report_model = a.report_model
    if a.notes_model:
        cfg.notes_model = a.notes_model
    if a.max_sources:
        cfg.max_sources = a.max_sources
    if a.rounds:
        cfg.max_rounds = a.rounds
    if a.max_total_sources:
        cfg.max_total_sources = a.max_total_sources
    if a.no_save:
        cfg.save_run = False
    if a.docs:
        cfg.doc_collections = a.docs

    run_dir = None
    log_file = None
    if cfg.save_run:
        slug = re.sub(r"[^a-z0-9]+", "-", a.question.lower()).strip("-")[:50]
        run_dir = Path(a.out) / f"{datetime.now():%Y%m%d-%H%M%S}-{slug}"
        run_dir.mkdir(parents=True)
        log_file = open(run_dir / "log.txt", "w", encoding="utf-8")

    def log(msg: str):
        print(msg, flush=True)
        if log_file:
            log_file.write(msg + "\n")
            log_file.flush()

    t0 = time.time()
    try:
        agent = ResearchAgent(cfg, log=log)
        if agent.docs:
            names = agent.docs.use(cfg.doc_collections)
            log(f"YOUR DOCUMENTS: searching {', '.join(names.values())} in Open WebUI (local only; "
                "document text is never put into a web query)")
    except DocsUnavailable as e:
        log(f"STOPPED: {e}.")
        return 2

    if cfg.use_tor:
        try:
            exit_ip = agent.web.check_tor()
        except TorUnavailable as e:
            log(f"STOPPED: {e}.\nThe stack is in Tor mode, so nothing is fetched without Tor. Start the stack "
                "(docker compose up -d) and wait for Tor, or switch modes with stack-mode.ps1 direct.")
            return 2
        log(f"TOR MODE: page fetches go through Tor only (exit {exit_ip})")
    else:
        log("DIRECT MODE: page fetches use your normal connection (switch with stack-mode.ps1 tor)")

    run = agent.run(a.question)
    report = run.report + "\n\n" + agent.references(run)

    usage = agent.llm.usage
    biggest = max((u["total_tokens"] for u in usage), default=0)
    if run_dir:
        (run_dir / "report.md").write_text(report, encoding="utf-8")
        (run_dir / "sources.json").write_text(json.dumps([asdict(s) for s in run.sources], indent=2), encoding="utf-8")
        (run_dir / "notes.json").write_text(json.dumps(
            {"kept": [asdict(n) for n in run.notes], "dropped": [asdict(n) for n in run.dropped_notes]},
            indent=2), encoding="utf-8")
        # The text each note was taken from, so citations can be checked later without refetching
        pages = run_dir / "pages"
        pages.mkdir()
        for sid, text in run.page_text.items():
            (pages / f"{sid}.txt").write_text(text, encoding="utf-8")
        (run_dir / "usage.json").write_text(json.dumps(usage, indent=2), encoding="utf-8")
        (run_dir / "rounds.json").write_text(json.dumps(
            {"stop_reason": run.stop_reason, "rounds": [asdict(r) for r in run.rounds],
             "remaining_gaps": run.remaining_gaps}, indent=2), encoding="utf-8")
        (run_dir / "analysis.json").write_text(json.dumps(
            {"sections": run.sections, "claim_groups_checked": run.claim_groups_checked,
             "disagreements": run.disagreements, "source_topics": run.source_topics,
             "notes_left_out_of_report": run.report_notes_dropped}, indent=2), encoding="utf-8")

    log("")
    log(f"Done in {(time.time() - t0) / 60:.1f} min")
    for r in run.rounds:
        log(f"  round {r.number}: {len(r.queries)} queries, {r.sources_read} sources read, {r.notes_added} notes")
    log(f"  stopped because: {run.stop_reason}")
    withheld = [w for r in run.rounds for w in r.withheld]
    if agent.docs:
        log(f"  your documents read: {sum(r.docs_read for r in run.rounds)}; "
            f"queries kept off the web: {len(withheld)}")
    log(f"  sources read: {run.sources_read}/{len(run.sources)}")
    log(f"  notes kept: {len(run.notes)}, dropped (unverified quote): {len(run.dropped_notes)}, "
        f"used in report: {run.report_notes_used}")
    kinds: dict[str, int] = {}
    for s in run.sources:
        if s.status == "ok":
            kinds[s.kind] = kinds.get(s.kind, 0) + 1
    log(f"  source types: " + ", ".join(f"{k} {n}" for k, n in sorted(kinds.items(), key=lambda kv: -kv[1])))
    log(f"  report: {len(run.sections)} sections, {len(run.report.split()):,} words, "
        f"{len(run.disagreements)} disagreements found in {run.claim_groups_checked} claim groups")
    log(f"  model calls: {len(usage)}, largest call: {biggest:,} tokens of {cfg.num_ctx:,}"
        + ("" if all(u["within_context"] for u in usage) else "  (SOME CALLS EXCEEDED THE LIMIT)"))
    for problem in run.citation_problems:
        log(f"  citation problem: {problem}")

    if run_dir:
        log(f"  report: {run_dir / 'report.md'}")
        log_file.close()
    else:
        print("\n" + "=" * 70 + "\n")
        print(report)
    return 0


if __name__ == "__main__":
    sys.exit(main())
