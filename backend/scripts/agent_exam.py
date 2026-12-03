"""Regression exam of the request agent (skill F3) on demo data, without a database server.

    uv run python -m scripts.agent_exam [--data demo-data] [--app iron_shells] [--llm] [--out report.md]
    uv run python -m scripts.agent_exam --passport docs/course/hw2/agent-passport.md

Without ``--llm`` the agent works in the rules-only mode (the degradation mode of production). With ``--llm`` it
uses the model configured by AI_* variables (Yandex AI Studio or Ollama). Exit code 1 when the exam fails.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

from app.modules.agent import exam
from app.modules.agent.engine import Agent
from app.modules.agent.offline import DuckDBData, MemoryKnowledge
from app.modules.agent.passport import markdown


async def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="demo-data", type=Path)
    ap.add_argument("--app", default="iron_shells")
    ap.add_argument("--llm", action="store_true", help="use the model from AI_* settings")
    ap.add_argument("--out", type=Path, help="write the markdown report here (and .json next to it)")
    ap.add_argument("--passport", type=Path, help="write the agent passport (markdown) and exit")
    args = ap.parse_args()

    if args.passport:
        args.passport.parent.mkdir(parents=True, exist_ok=True)
        args.passport.write_text(markdown(), encoding="utf-8")
        print(f"паспорт: {args.passport}")
        return 0

    llm = None
    if args.llm:
        from app.modules.ai.gateway import get_gateway

        llm = get_gateway()
        if not llm.enabled:
            print("AI_ENABLED=false: модель не настроена", file=sys.stderr)
            return 2
    data = DuckDBData(args.data, args.app)
    agent = Agent(data, MemoryKnowledge(), llm, app_id=args.app)
    # the model URI of Yandex AI Studio contains the cloud folder id: keep only the model name in reports
    model = llm.s.ai_chat_model.removesuffix("/latest").rstrip("/").split("/")[-1] if llm else ""
    mode = f"модель {model}" if llm else "только правила (без модели)"
    report = await exam.run_exam(agent, data, mode=mode)
    md = report.markdown()
    print(md)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(md, encoding="utf-8")
        args.out.with_suffix(".json").write_text(
            json.dumps(report.as_dict(), ensure_ascii=False, indent=2, default=str), encoding="utf-8"
        )
    return 0 if report.passed else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
