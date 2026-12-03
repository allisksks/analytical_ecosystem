"""Builds the submission folder of homework 1 (five required files) and the appendix archive.

    python docs/course/hw1/build_package.py

Required folder (course format): the output of each prompt as a text file named <prompt type>_<process name>. Everything else (full report, presentation, Mermaid sources,
PNG/SVG) goes to the appendix archive.
"""

from __future__ import annotations

import re
import subprocess
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import build_report as br  # noqa: E402

HERE = Path(__file__).parent
PROC = "Обработка аналитических запросов"
PKG = HERE / "dist" / f"ДЗ1_{PROC}"
PRES = HERE.parent / "presentation"

DIAGRAMS = [
    (f"AS-IS_{PROC}.pdf", "02-as-is.svg", "AS-IS: обработка аналитических запросов продуктовой команды",
     "Mermaid sequenceDiagram • 9 этапов, 10 развилок, 3 цикла • код: 02-as-is.mmd"),
    (f"TO-BE_{PROC}.pdf", "04-to-be.svg", "TO-BE: обработка аналитических запросов с ИИ-агентом",
     "Mermaid sequenceDiagram • 7 этапов, отдельный блок AI Agents • ручных шагов 48 → 9 • код: 04-to-be.mmd"),
    (f"Граф навыков_{PROC}.pdf", "05-skill-graph.svg", "Граф навыков ИИ-агента аналитических запросов",
     "Mermaid graph TD • 36 навыков в 6 областях: 18 автоматизационных, 18 когнитивных • код: 05-skill-graph.mmd"),
]


def diagram_pdf(svg_name: str, title: str, sub: str, out: Path) -> None:
    svg = (br.IMG / svg_name).read_text(encoding="utf-8")
    vb = [float(x) for x in re.search(r'viewBox="([^"]+)"', svg).group(1).split()]
    w, h = vb[2], vb[3]
    svg = re.sub(r'(<svg[^>]*?)\sstyle="max-width:[^"]*"', r"\1", svg, count=1)
    svg = re.sub(r'(<svg[^>]*?)\swidth="100%"', rf'\1 width="{w}" height="{h}"', svg, count=1)
    pad, head = 60, 300
    html = f"""<!doctype html><html lang="ru"><head><meta charset="utf-8"><style>
@page {{ size: {w + 2 * pad}px {h + head + pad}px; margin: 0; }}
html, body {{ margin: 0; background: #fff; font-family: Arial, sans-serif; }}
.wrap {{ padding: {pad}px; }} h1 {{ font-size: 56px; margin: 0 0 12px; color: #12203F; }}
p {{ font-size: 30px; margin: 0 0 40px; color: #6B7A99; }} svg {{ display: block; max-width: none; }}
</style></head><body><div class="wrap"><h1>{title}</h1><p>{sub} • Десятникова А. Д.</p>{svg}</div></body></html>"""
    tmp = out.with_suffix(".html")
    tmp.write_text(html, encoding="utf-8")
    subprocess.run([str(br.CHROME), "--headless=new", "--disable-gpu", "--no-pdf-header-footer",
                    f"--print-to-pdf={out}", tmp.as_uri()], check=True, capture_output=True)
    tmp.unlink()


TEXT_FILES = [
    ("Интервью", "01-interview.md"),
    ("AS-IS", "02-as-is.mmd"),
    ("Точки автоматизации", "03-automation-points.md"),
    ("TO-BE", "04-to-be.mmd"),
    ("Граф навыков", "05-skill-graph.mmd"),
]


def required_folder() -> list[Path]:
    """Course format: the output of each prompt as a text file named <prompt type>_<process name>."""
    PKG.mkdir(parents=True, exist_ok=True)
    for old in PKG.iterdir():
        old.unlink()
    for kind, src in TEXT_FILES:
        text = (HERE / src).read_text(encoding="utf-8").strip() + chr(10)
        text = text.replace("[02-as-is.mmd](02-as-is.mmd)", f"файл «AS-IS_{PROC}.txt»")
        text = re.sub(r"^# \d+\. ", "# ", text)
        (PKG / f"{kind}_{PROC}.txt").write_text(text, encoding="utf-8")
    return sorted(PKG.iterdir())


def visual_files(out_dir: Path) -> list[Path]:
    """Optional visual versions: Word tables and PDF diagrams."""
    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.iterdir():
        old.unlink()
    interview = (HERE / "01-interview.md").read_text(encoding="utf-8")
    points = (HERE / "03-automation-points.md").read_text(encoding="utf-8")
    br.write_docx(br.md_blocks(interview), out_dir / f"Интервью_{PROC}.docx", title_page=False, start_landscape=True)
    p_blocks = br.md_blocks(points.replace("[02-as-is.mmd](02-as-is.mmd)", "AS-IS"))
    p_blocks.append(("image", "03-quadrant.png", "03-quadrant.svg", "Матрица «ценность — сложность»: точки автоматизации"))
    br.write_docx(p_blocks, out_dir / f"Точки автоматизации_{PROC}.docx", title_page=False, start_landscape=True)
    for fname, svg, title, sub in DIAGRAMS:
        diagram_pdf(svg, title, sub, out_dir / fname)
    return sorted(out_dir.iterdir())


def zip_dir(files: list[tuple[Path, str]], out: Path) -> None:
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for src, arc in files:
            z.write(src, arc)


def main() -> None:
    req = required_folder()
    dist = HERE / "dist"
    zip_dir([(f, f"{PKG.name}/{f.name}") for f in req], dist / f"ДЗ1_{PROC}.zip")

    vis = visual_files(dist / "_visual")
    doc = "ДЗ1_Десятникова_обработка_аналитических_запросов"
    extra = [(f, f"Визуальные версии/{f.name}") for f in vis]
    extra += [
        (HERE / f"{doc}.docx", f"Отчёт/{doc}.docx"), (HERE / f"{doc}.pdf", f"Отчёт/{doc}.pdf"),
        (PRES / "ai-agent-process-and-diagnostics.pptx", "Презентация/ai-agent-process-and-diagnostics.pptx"),
        (PRES / "ai-agent-process-and-diagnostics.pdf", "Презентация/ai-agent-process-and-diagnostics.pdf"),
        (HERE / "README.md", "README.md"),
    ]
    for f in sorted(br.IMG.iterdir()):
        extra.append((f, f"Диаграммы_PNG_SVG/{f.name}"))
    zip_dir(extra, dist / "ДЗ1_приложения.zip")
    for z in sorted(dist.glob("*.zip")):
        print(z.name, round(z.stat().st_size / 1e6, 1), "MB")


if __name__ == "__main__":
    main()
