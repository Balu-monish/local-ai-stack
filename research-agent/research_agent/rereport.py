"""Write a new report from a saved run's notes, without searching or fetching anything.

    python -m research_agent.rereport runs\\<run folder> [--report-model qwen3.5:9b] [--out FOLDER]
"""

import argparse
import json
from dataclasses import fields
from datetime import datetime
from pathlib import Path

from . import quality
from .agent import Note, ResearchAgent, Run, Source
from .config import Config


def _load(path: Path, default):
    return json.loads(path.read_text(encoding="utf-8-sig")) if path.is_file() else default


def _build(cls, item: dict):
    """Older runs may have fewer or other fields than today's dataclasses."""
    known = {f.name for f in fields(cls)}
    return cls(**{k: v for k, v in item.items() if k in known})


def load_run(folder: Path, question: str = "") -> Run:
    notes = _load(folder / "notes.json", {"kept": []})
    rounds = _load(folder / "rounds.json", {})
    run = Run(question=question or folder.name.split("-", 2)[-1].replace("-", " "))
    run.sources = [_build(Source, s) for s in _load(folder / "sources.json", [])]
    for s in run.sources:
        s.kind = quality.classify(s.url, s.final_url)
    run.notes = [_build(Note, n) for n in notes["kept"]]
    run.remaining_gaps = rounds.get("remaining_gaps", [])
    return run


def main():
    p = argparse.ArgumentParser(prog="research_agent.rereport", description=__doc__.splitlines()[0])
    p.add_argument("folder", type=Path)
    p.add_argument("--question", default="", help="default: taken from the folder name (cut at 50 characters)")
    p.add_argument("--report-model", help="qwen3.5:9b avoids the 15 GB gpt-oss needs")
    p.add_argument("--out", type=Path, help="default: a new rereport-<time> folder inside the run")
    a = p.parse_args()
    if not (a.folder / "notes.json").is_file():
        p.error("expected a run folder with notes.json")

    cfg = Config()
    if a.report_model:
        cfg.report_model = a.report_model
    out = a.out or a.folder / f"rereport-{datetime.now():%Y%m%d-%H%M%S}"
    out.mkdir(parents=True)

    run = load_run(a.folder, a.question)
    agent = ResearchAgent(cfg, log=lambda m: print(m.encode("ascii", "replace").decode(), flush=True))
    agent.write_report(run)
    (out / "report.md").write_text(run.report + "\n\n" + agent.references(run), encoding="utf-8")
    (out / "usage.json").write_text(json.dumps(agent.llm.usage, indent=2), encoding="utf-8")
    print(f"\n{len(run.report.split()):,} words, {len(run.citation_problems)} citation problems -> {out / 'report.md'}")
    for problem in run.citation_problems:
        print(f"  {problem}")


if __name__ == "__main__":
    main()
