"""Project-management agent pipeline for CLaiMpro (report section 7).

    python tools/pm_agents.py            # plan + verify + report
    python tools/pm_agents.py --plan     # backlog and sprint plan only

Agents (each a small, testable step; an LLM can replace the rule-based logic
inside any of them without changing the pipeline):
  RequirementsAgent  load docs/requirements.json, check IDs are unique and complete
  PlannerAgent       group work into sprints by priority and capacity -> docs/sprint_plan.md
  VerifierAgent      run pytest with requirement markers, capture outcomes
  TraceAgent         build the requirement -> test matrix   -> docs/traceability.md
  StatusAgent        summarize progress and risks            -> docs/status_report.md
A person reviews status_report.md at each sprint review before work moves on.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from collections import defaultdict
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
CAPACITY = 15  # story points per 2-week sprint for a 1-2 person team (planning assumption)
MANUAL = {"NFR-06": "Manual usability walkthrough (create, review, approve in one screen)",
          "NFR-07": "Environment check: runs on Python 3.11+ with SQLite, no paid services"}


class RequirementsAgent:
    def run(self, ctx):
        reqs = json.loads((DOCS / "requirements.json").read_text())
        ids = [r["id"] for r in reqs]
        dupes = {i for i in ids if ids.count(i) > 1}
        if dupes:
            raise SystemExit(f"duplicate requirement IDs: {sorted(dupes)}")
        ctx["reqs"] = reqs
        return f"{len(reqs)} requirements loaded"


class PlannerAgent:
    ORDER = {"Must": 0, "NFR": 1, "Should": 2, "Could": 3, "Story": 4}

    def run(self, ctx):
        sprints = defaultdict(list)
        for r in sorted(ctx["reqs"], key=lambda r: (r["sprint"], self.ORDER[r["priority"]])):
            sprints[r["sprint"]].append(r)
        lines = ["# Sprint plan", "", f"Capacity {CAPACITY} points per 2-week sprint.", ""]
        warnings = []
        for s in sorted(sprints):
            pts = sum(r["points"] for r in sprints[s])
            if pts > CAPACITY:
                warnings.append(f"Sprint {s} is over capacity ({pts} > {CAPACITY})")
            lines += [f"## Sprint {s} ({pts} points)", ""]
            lines += [f"- {r['id']} {r['title']} [{r['priority']}, {r['points']} pts, {r['component']}]"
                      for r in sprints[s]]
            lines.append("")
        lines += ["## Warnings", ""] + ([f"- {w}" for w in warnings] or ["- None"])
        (DOCS / "sprint_plan.md").write_text("\n".join(lines) + "\n")
        ctx["sprints"], ctx["plan_warnings"] = sprints, warnings
        return f"{len(sprints)} sprints planned, {len(warnings)} capacity warning(s)"


class VerifierAgent:
    def run(self, ctx):
        with tempfile.NamedTemporaryFile(suffix=".json", delete=False) as f:
            out = f.name
        env = {**os.environ, "TRACE_OUT": out}
        proc = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"],
                              cwd=ROOT, env=env, capture_output=True, text=True)
        ctx["results"] = json.loads(Path(out).read_text())
        ctx["pytest_tail"] = proc.stdout.strip().splitlines()[-1]
        return ctx["pytest_tail"]


class TraceAgent:
    def run(self, ctx):
        by_req = defaultdict(list)
        for node, r in ctx["results"].items():
            for rid in r.get("reqs", []):
                by_req[rid].append((node, r.get("outcome", "not run")))
        rows, verified = [], 0
        for req in ctx["reqs"]:
            tests = by_req.get(req["id"], [])
            if tests:
                ok = all(o == "passed" for _, o in tests)
                status = "Verified" if ok else "FAILING"
                how = f"{len(tests)} automated test(s)"
            elif req["id"] in MANUAL:
                status, how = "Manual", MANUAL[req["id"]]
            else:
                status, how = "NOT COVERED", "-"
            verified += status in ("Verified", "Manual")
            names = ", ".join(sorted({n.split("::")[1].split("[")[0] for n, _ in tests})) or "-"
            rows.append(f"| {req['id']} | {req['title']} | {how} | {status} | {names} |")
        md = ["# Requirements traceability", "",
              "| Req | Title | Verification | Status | Tests |", "| --- | --- | --- | --- | --- |", *rows]
        (DOCS / "traceability.md").write_text("\n".join(md) + "\n")
        ctx["verified"] = verified
        ctx["unverified"] = [r.split(" | ")[0][2:] for r in rows if "FAILING" in r or "NOT COVERED" in r]
        return f"{verified}/{len(ctx['reqs'])} requirements verified"


class StatusAgent:
    def run(self, ctx):
        failing = [n for n, r in ctx["results"].items() if r.get("outcome") not in ("passed", None)]
        md = [f"# Status report, {date.today().isoformat()}", "",
              f"- Tests: {ctx['pytest_tail']}",
              f"- Requirements verified: {ctx['verified']} of {len(ctx['reqs'])}",
              f"- Failing tests: {len(failing)}",
              f"- Unverified requirements: {', '.join(ctx['unverified']) or 'none'}",
              f"- Plan warnings: {'; '.join(ctx['plan_warnings']) or 'none'}",
              "", "Human gate: the team reviews this report at sprint review before merging to main."]
        (DOCS / "status_report.md").write_text("\n".join(md) + "\n")
        return "status report written"


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--plan", action="store_true", help="plan only, skip tests")
    args = ap.parse_args(argv)
    agents = [RequirementsAgent(), PlannerAgent()]
    if not args.plan:
        agents += [VerifierAgent(), TraceAgent(), StatusAgent()]
    ctx: dict = {}
    for a in agents:
        print(f"[{type(a).__name__}] {a.run(ctx)}")
    return 0 if not ctx.get("unverified") else 1


if __name__ == "__main__":
    sys.exit(main())
