"""Checks the request-agent pack against demo data: every template and every reference SQL must run.

    uv run python -m scripts.check_agent_pack [--data demo-data] [--app iron_shells]

A template is rendered with its ``defaults`` from ``query_templates/_index.yaml``; a case is rendered with its own
``params``. Empty results are reported as warnings: an approved template that returns nothing on demo data is a bug.
Exit code 1 on any error.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import Any

import sqlglot
import yaml

from app.modules.ai import exam

PACK_DIR = Path(__file__).resolve().parents[1] / "starter_kit" / "agent"
EXPECTED = {"answer", "clarify", "escalate", "refuse"}


def render(sql: str, params: dict[str, Any]) -> str:
    missing = set(re.findall(r"\{(\w+)\}", sql)) - set(params)
    if missing:
        raise ValueError(f"нет значений параметров: {sorted(missing)}")
    return sql.format(**params)


def run(con: Any, sql: str, dialect: str) -> list[tuple[Any, ...]]:
    return con.execute(sqlglot.transpile(sql, read=dialect, write="duckdb")[0]).fetchall()


def rule_codes() -> set[str]:
    text = (PACK_DIR / "pitfalls.md").read_text(encoding="utf-8") + (PACK_DIR / "data_quirks.md").read_text(
        encoding="utf-8"
    )
    return set(re.findall(r"^#{2,3} ((?:SQL|MET|Q)-\d+)\.", text, flags=re.M))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="demo-data", type=Path)
    ap.add_argument("--app", default="iron_shells")
    args = ap.parse_args()

    index = yaml.safe_load((PACK_DIR / "query_templates" / "_index.yaml").read_text(encoding="utf-8"))
    cases = yaml.safe_load((PACK_DIR / "request_cases.yaml").read_text(encoding="utf-8"))
    templates = {t["id"]: t for t in index["templates"]}
    codes = rule_codes()
    con = exam.connect(args.data, args.app)
    errors, warnings = 0, 0

    def report(kind: str, name: str, sql: str, dialect: str) -> None:
        nonlocal errors, warnings
        try:
            rows = run(con, sql, dialect)
        except Exception as exc:
            errors += 1
            print(f"ERROR {kind:8s} {name}: {str(exc).splitlines()[0][:200]}")
            return
        if not rows:
            warnings += 1
            print(f"EMPTY {kind:8s} {name}")
        else:
            print(f"ok    {kind:8s} {name}: {len(rows)} строк, первая {rows[0]}")

    for tid, t in templates.items():
        body = (PACK_DIR / "query_templates" / t["file"]).read_text(encoding="utf-8")
        try:
            report("template", tid, render(body, t.get("defaults", {})), index["dialect"])
        except ValueError as exc:
            errors += 1
            print(f"ERROR template {tid}: {exc}")

    for case in cases["cases"]:
        cid = case["id"]
        if case["expected"] not in EXPECTED:
            errors += 1
            print(f"ERROR case     {cid}: неизвестное expected={case['expected']}")
        unknown = [*(set(case.get("rules", [])) - codes), *(set(case.get("pre_checks", [])) - set(templates))]
        if unknown:
            errors += 1
            print(f"ERROR case     {cid}: неизвестные правила или шаблоны {sorted(unknown)}")
        if case["expected"] != "answer":
            continue
        if "template" in case:
            t = templates.get(case["template"])
            if t is None:
                errors += 1
                print(f"ERROR case     {cid}: нет шаблона {case['template']}")
                continue
            body = (PACK_DIR / "query_templates" / t["file"]).read_text(encoding="utf-8")
            report("case", cid, render(body, case.get("params", {})), index["dialect"])
        elif "sql" in case:
            report("case", cid, case["sql"], cases["dialect"])
        else:
            errors += 1
            print(f"ERROR case     {cid}: у ответа нет ни template, ни sql")

    total = len(templates) + len(cases["cases"])
    print(f"\nпроверено: {total}, ошибок: {errors}, пустых результатов: {warnings}")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
