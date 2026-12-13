"""Command line: python -m research_agent "your question" [options]"""

import argparse
import json
import re
import sys
import time
import warnings

# trafilatura pulls in urllib3, which warns about optional SOCKS support we don't use
warnings.filterwarnings("ignore", message=".*SOCKS support.*")
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

from .agent import ResearchAgent
from .config import Config


def main():
    p = argparse.ArgumentParser(prog="research_agent", description="Local cited research reports.")
    p.add_argument("question")
    p.add_argument("--report-model", help="model that writes the report (default gpt-oss:20b)")
    p.add_argument("--notes-model", help="model that plans and takes notes (default qwen3.5:9b)")
    p.add_argument("--max-sources", type=int, help="pages read in round 1 (default 12)")
    p.add_argument("--rounds", type=int, help="max rounds; 1 = single pass without gap rounds (default 3)")
    p.add_argument("--max-total-sources", type=int, help="pages read across all rounds (default 30)")
    p.add_argument("--out", default=str(Path(__file__).resolve().parent.parent / "runs"))
    a = p.parse_args()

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

    slug = re.sub(r"[^a-z0-9]+", "-", a.question.lower()).strip("-")[:50]
    run_dir = Path(a.out) / f"{datetime.now():%Y%m%d-%H%M%S}-{slug}"
    run_dir.mkdir(parents=True)

    log_file = open(run_dir / "log.txt", "w", encoding="utf-8")

    def log(msg: str):
        print(msg, flush=True)
        log_file.write(msg + "\n")
        log_file.flush()

    t0 = time.time()
    agent = ResearchAgent(cfg, log=log)
    run = agent.run(a.question)

    report = run.report + "\n\n" + agent.references(run)
    (run_dir / "report.md").write_text(report, encoding="utf-8")
    (run_dir / "sources.json").write_text(json.dumps([asdict(s) for s in run.sources], indent=2), encoding="utf-8")
    (run_dir / "notes.json").write_text(json.dumps(
        {"kept": [asdict(n) for n in run.notes], "dropped": [asdict(n) for n in run.dropped_notes]},
        indent=2), encoding="utf-8")
    (run_dir / "usage.json").write_text(json.dumps(agent.llm.usage, indent=2), encoding="utf-8")
    (run_dir / "rounds.json").write_text(json.dumps(
        {"stop_reason": run.stop_reason, "rounds": [asdict(r) for r in run.rounds]}, indent=2), encoding="utf-8")

    usage = agent.llm.usage
    biggest = max((u["total_tokens"] for u in usage), default=0)
    log("")
    log(f"Done in {(time.time() - t0) / 60:.1f} min")
    for r in run.rounds:
        log(f"  round {r.number}: {len(r.queries)} queries, {r.sources_read} sources read, {r.notes_added} notes")
    log(f"  stopped because: {run.stop_reason}")
    log(f"  sources read: {run.sources_read}/{len(run.sources)}")
    log(f"  notes kept: {len(run.notes)}, dropped (unverified quote): {len(run.dropped_notes)}, "
        f"used in report: {run.report_notes_used}")
    log(f"  model calls: {len(usage)}, largest call: {biggest:,} tokens of {cfg.num_ctx:,}"
        + ("" if all(u["within_context"] for u in usage) else "  (SOME CALLS EXCEEDED THE LIMIT)"))
    for problem in run.citation_problems:
        log(f"  citation problem: {problem}")
    log(f"  report: {run_dir / 'report.md'}")
    log_file.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
