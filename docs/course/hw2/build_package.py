"""Builds the submission archive of homework 2 (everything the teacher may want to open without cloning the repo).

    python docs/course/hw2/build_package.py

Output: docs/course/hw2/dist/ДЗ2_Десятникова_ИИ-агент.zip (ignored by git). The code itself is submitted as a link to the
public repository; the archive carries a readable copy of the agent code, workflows, documents and the deck.
"""

from __future__ import annotations

import zipfile
from pathlib import Path

HERE = Path(__file__).parent
ROOT = HERE.parent.parent.parent
OUT = HERE / "dist"
NAME = "ДЗ2_Десятникова_ИИ-агент"
SKIP = {"__pycache__", ".pytest_cache", ".mypy_cache", "node_modules"}

FILES = {
    "01_Презентация": [ROOT / "docs/course/presentation/ai-agent-hw2.pptx", ROOT / "docs/course/presentation/ai-agent-hw2.pdf"],
    "02_Workflow_n8n": [ROOT / "deploy/n8n/agent-monitoring.workflow.json", ROOT / "deploy/n8n/agent-escalations.workflow.json",
                        ROOT / "deploy/n8n/README.md", ROOT / "deploy/n8n/RUNBOOK.md"],
    "03_Документация": [HERE / "README.md", HERE / "agent-passport.md", HERE / "exam-rules-mode.md", HERE / "exam-rules-mode.json",
                        HERE / "exam-llm-mode.md", HERE / "exam-llm-mode.json", HERE / "exam-golden-sql.md"],
}
TREES = {
    "04_Код_агента/backend/app/modules/agent": ROOT / "backend/app/modules/agent",
    "04_Код_агента/backend/app/modules/monitoring": ROOT / "backend/app/modules/monitoring",
    "04_Код_агента/backend/starter_kit/agent": ROOT / "backend/starter_kit/agent",
    "04_Код_агента/backend/tests/agent": ROOT / "backend/tests/agent",
    "04_Код_агента/frontend/src/features/agent": ROOT / "frontend/src/features/agent",
    "04_Код_агента/frontend/src/features/monitoring": ROOT / "frontend/src/features/monitoring",
}
SINGLE = {"04_Код_агента/backend/scripts/agent_exam.py": ROOT / "backend/scripts/agent_exam.py"}
SHOTS = ROOT / "docs/course/presentation/assets"

START = """# ДЗ 2: ИИ-агент обработки аналитических запросов

Процесс: «Обработка аналитических запросов продуктовой команды» (ДЗ 1). Агент встроен в аналитическую платформу.

## Что сдаётся

1. **Процесс TO-BE реализован в коде.** Публичный репозиторий: https://github.com/allisksks/analytical_ecosystem
   (ветка `feat/course-request-agent-pack`). Карта: `docs/course/hw2/README.md`; здесь копия в папке 03.
2. **Workflow n8n:** папка 02 (`agent-monitoring.workflow.json`, `agent-escalations.workflow.json`), инструкция по
   развёртыванию в README и RUNBOOK.
3. **Видео работы:** ссылка вставляется при сдаче (рассказ о диалоге с пользователем и обработке запроса).

## Состав архива

| Папка | Что внутри |
|---|---|
| 01_Презентация | презентация к ДЗ 2 (pptx и pdf) |
| 02_Workflow_n8n | два workflow n8n, README и RUNBOOK |
| 03_Документация | описание ДЗ 2 и критерии, паспорт агента, отчёты экзамена (с моделью и без неё), голден-сет SQL |
| 04_Код_агента | копия кода агента, мониторинга, пакета знаний, тестов и веб-интерфейса из репозитория |
| 05_Скриншоты | экраны работы агента на платформе |

## Как проверить

```bash
cd backend
uv run python -m scripts.agent_exam --data ./demo-data           # экзамен без модели: 27 из 27
uv run pytest tests/agent                                        # 144 офлайн-теста
```

Платформа: `make up`, затем http://localhost:8080 → раздел «ИИ-агент».
"""


def add_tree(z: zipfile.ZipFile, arc: str, src: Path) -> int:
    n = 0
    for f in sorted(src.rglob("*")):
        if f.is_file() and not (set(f.parts) & SKIP) and f.suffix not in {".pyc"}:
            z.write(f, f"{NAME}/{arc}/{f.relative_to(src).as_posix()}")
            n += 1
    return n


def main() -> None:
    OUT.mkdir(exist_ok=True)
    target = OUT / f"{NAME}.zip"
    n = 0
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(f"{NAME}/00_Начало.md", START)
        for folder, files in FILES.items():
            for f in files:
                z.write(f, f"{NAME}/{folder}/{f.name}")
                n += 1
        for arc, src in TREES.items():
            n += add_tree(z, arc, src)
        for arc, src in SINGLE.items():
            z.write(src, f"{NAME}/{arc}")
            n += 1
        for f in sorted(SHOTS.glob("hw2_*.png")):
            z.write(f, f"{NAME}/05_Скриншоты/{f.name}")
            n += 1
    print(f"{target.name}: {n} файлов, {target.stat().st_size / 1e6:.1f} МБ")


if __name__ == "__main__":
    main()
