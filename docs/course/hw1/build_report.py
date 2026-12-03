"""Builds the full homework 1 report from the artifact files: a Word document and a PDF.

    python docs/course/hw1/build_report.py

Sources (edit them, then rebuild): 01-interview.md, 02-as-is.mmd, 03-automation-points.md, 04-to-be.mmd,
05-skill-graph.mmd, README.md and the diagram images in img/. The PDF is printed by headless Chrome from an
HTML twin of the document, so diagrams stay vector and can be zoomed.
"""

from __future__ import annotations

import html
import re
import subprocess
from pathlib import Path

from docx import Document
from docx.enum.section import WD_ORIENT, WD_SECTION
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

HERE = Path(__file__).parent
IMG = HERE / "img"
OUT_DOCX = HERE / "ДЗ1_Десятникова_обработка_аналитических_запросов.docx"
OUT_HTML = HERE / "report.html"
OUT_PDF = HERE / "ДЗ1_Десятникова_обработка_аналитических_запросов.pdf"
CHROME = Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")

NAVY, BLUE, MUTED, HEAD_BG, ZEBRA = "12203F", "2563EB", "6B7A99", "E8EEFB", "F7F9FD"
FONT, MONO = "Arial", "Consolas"

# ---- content model -----------------------------------------------------------------------------------------------
# blocks: ("h1"|"h2"|"h3", text) ("p", text) ("note", text) ("bullets", [text]) ("table", header, rows)
#         ("image", png, svg, caption) ("orient", "landscape"|"portrait") ("code", text) ("pagebreak",)


def md_blocks(text: str, shift: int = 0, skip_mermaid: bool = True) -> list[tuple]:
    """Minimal markdown → blocks: headings, paragraphs, bullet lists, pipe tables, fenced code."""
    blocks: list[tuple] = []
    lines = text.splitlines()
    i = 0
    para: list[str] = []

    def flush() -> None:
        if para:
            blocks.append(("p", " ".join(s.strip() for s in para)))
            para.clear()

    while i < len(lines):
        ln = lines[i]
        if ln.startswith("```"):
            flush()
            lang = ln[3:].strip()
            j = i + 1
            while j < len(lines) and not lines[j].startswith("```"):
                j += 1
            if not (skip_mermaid and lang == "mermaid"):
                blocks.append(("code", "\n".join(lines[i + 1 : j])))
            i = j + 1
            continue
        m = re.match(r"^(#{1,4}) (.+)", ln)
        if m:
            flush()
            level = min(3, len(m.group(1)) + shift)
            blocks.append((f"h{level}", m.group(2).strip()))
        elif ln.startswith("|"):
            flush()
            rows = []
            while i < len(lines) and lines[i].startswith("|"):
                cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                if not all(re.fullmatch(r":?-{2,}:?", c) for c in cells if c):
                    rows.append(cells)
                i += 1
            blocks.append(("table", rows[0], rows[1:]))
            continue
        elif re.match(r"^\s*- ", ln):
            flush()
            items = []
            while i < len(lines) and re.match(r"^\s*- ", lines[i]):
                items.append(re.sub(r"^\s*- ", "", lines[i]))
                i += 1
            blocks.append(("bullets", items))
            continue
        elif not ln.strip():
            flush()
        else:
            para.append(ln)
        i += 1
    flush()
    return blocks


def md_section(text: str, heading: str) -> str:
    """Text of a '## heading' section of a markdown file, without the heading line."""
    m = re.search(rf"^## {re.escape(heading)}\n(.*?)(?=^## |\Z)", text, re.M | re.S)
    return m.group(1) if m else ""


def notes_table(mmd: str, with_automation: bool) -> tuple[list[str], list[list[str]]]:
    """Stage table parsed from the 'Note right of X: Title<br/>Field: ...' lines of a sequence diagram."""
    keys = ["Вход", "Выход", "Метрики"] + (["Автоматизация"] if with_automation else []) + ["Логика"]
    rows = []
    for owner, body in re.findall(r"^Note right of (\w+): (.+)$", mmd, re.M):
        parts = body.split("<br/>")
        fields = dict(p.split(": ", 1) for p in parts[1:] if ": " in p)
        rows.append([str(len(rows) + 1), parts[0], owner] + [fields.get(k, "") for k in keys])
    return ["№", "Этап", "Владелец"] + keys, rows


def participants(mmd: str) -> list[list[str]]:
    rows, group = [], ""
    for ln in mmd.splitlines():
        m = re.match(r"^box rgb\([^)]*\) (.+)$", ln)
        if m:
            group = m.group(1)
        m = re.match(r"^participant (\w+) as (.+)$", ln)
        if m:
            rows.append([m.group(1), m.group(2), group])
    return rows


def skill_rows(mmd: str) -> list[list[str]]:
    rows, area = [], ""
    for ln in mmd.splitlines():
        m = re.match(r'^subgraph \w+\["(.+)"\]', ln)
        if m:
            area = m.group(1)
            continue
        m = re.match(r'^(\w+)\["<b>(.+?)</b><br/>(.+)"\]$', ln)
        if not m:
            continue
        fields = dict(p.split(": ", 1) for p in m.group(3).split("<br/>") if ": " in p)
        extra = "; ".join(f"{k.lower()}: {fields[k]}" for k in ("Инструмент", "Человек") if k in fields)
        kind = "Автоматизация" if "Automation" in fields.get("Тип", "") else "Когнитивный"
        rows.append([m.group(1), area, m.group(2), fields.get("Что делает", ""), fields.get("Вход", ""),
                     fields.get("Выход", ""), extra, kind])
    return rows


def skill_edges(mmd: str) -> list[list[str]]:
    names = {r[0]: r[2] for r in skill_rows(mmd)}
    out = []
    for a, label, b in re.findall(r"^(\w+) -->(?:\|([^|]+)\|)? (\w+)$", mmd, re.M):
        if a[0] != b[0] or label:
            out.append([f"{a} {names[a]}", label or "далее", f"{b} {names[b]}"])
    return out


def build_blocks() -> list[tuple]:
    interview = (HERE / "01-interview.md").read_text(encoding="utf-8")
    asis = (HERE / "02-as-is.mmd").read_text(encoding="utf-8")
    points = (HERE / "03-automation-points.md").read_text(encoding="utf-8")
    tobe = (HERE / "04-to-be.mmd").read_text(encoding="utf-8")
    graph = (HERE / "05-skill-graph.mmd").read_text(encoding="utf-8")
    readme = (HERE / "README.md").read_text(encoding="utf-8")

    b: list[tuple] = []
    # ---- 0. context
    b += [("h1", "0. Контекст: бизнес-цель, ИИ-диагностика и выбор процесса"),
          ("p", "**Компания.** ООО «ДжиДиСи» (GDC) — многопроектная студия мобильных игр: собственная разработка и "
                "издательство, более 150 проектов. Аналитическая вертикаль: CDO, руководитель отдела аналитики, "
                "аналитики данных, закреплённые за проектами."),
          ("p", "**Бизнес-цель.** Сократить время до ответа на типовой продуктовый вопрос с 5 рабочих дней до часов "
                "без потери точности и освободить аналитиков для исследований. «Внедрить ИИ» целью не является: "
                "сначала бизнес-метрика, затем процесс, который на неё влияет, и только потом операции."),
          ("table", ["Показатель", "Что измеряет", "AS-IS", "Цель"],
           [["Время цикла (главная метрика)", "от вопроса до ответа", "от 5 рабочих дней", "часы"],
            ["Стоимость", "часы аналитика на один запрос", "не измерялась", "измерить и снизить"],
            ["Качество", "доля верных ответов", "не измерялась", "не ниже, чем у аналитика"],
            ["Производительность", "доля запросов без участия аналитика", "0%", "измерить"]]),
          ("h2", "ИИ-диагностика компании"),
          ("p", "Оценка по методике индекса ИИ-зрелости: 7 измерений, 35 критериев по шкале 1–5, веса измерений, "
                "итог по шкале 0–100. 20 критериев оценены по интервью стейкхолдеров и аудиту AS-IS из ВКР, "
                "15 — экспертной оценкой автора как сотрудника компании."),
          ("table", ["Измерение", "Вес", "Средний балл", "Главное"],
           [["Стратегия и управление", "15%", "1,8", "стратегии ИИ нет, эффект ИИ не измеряется"],
            ["Люди и культура", "15%", "2,4", "кросс-функциональные команды, культура сотрудничества с ИИ"],
            ["Инфраструктура", "15%", "2,2", "собственный контур по 152-ФЗ, нет мощностей под ИИ-нагрузки"],
            ["Данные", "15%", "1,6", "пять несвязанных контуров, ошибки разметки видны через 48+ ч"],
            ["Модели", "15%", "1,2", "моделей в продакшене нет"],
            ["Внедрение", "20%", "1,2", "процессов с ИИ в продакшене нет"],
            ["Исследования и разработки", "5%", "2,0", "единичные инициативы"],
            ["**Индекс ИИ-зрелости**", "", "**34 из 100**", "**уровень AI-Enabled (21–40%)**"]]),
          ("p", "**Вывод для стратегии:** начинать с процесса, где данных уже достаточно и эффект измерим быстро, "
                "параллельно строя фундамент данных."),
          ("h2", "Выбор процесса"),
          ("table", ["Процесс-кандидат", "Эффект (1–5)", "Сложность (1–5)", "Блокер"],
           [["**A. Обработка аналитических запросов**", "**5**", "**2**", "нет"],
            ["B. Валидация разметки событий", "4", "3", "нужен реестр событий"],
            ["C. Фиксация выводов A/B-тестов", "3", "2", "нет"],
            ["D. Сборка дашбордов по запросу", "3", "4", "нужны единые витрины"],
            ["E. Прогноз оттока игроков (ML)", "4", "5", "нет данных для модели"]]),
          ("p", "Выбран процесс A: зона RUN (повторяемый, с понятными правилами и метриками), узкое место измеримо, "
                "цена ошибки умеренная — агент только читает данные. Оценки эффекта и сложности экспертные."),
          ("pagebreak",)]

    # ---- 1. interview
    b.append(("h1", "1. Симуляция интервью с экспертом"))
    body = interview.split("\n", 1)[1]
    table_part = md_section(body, "Таблица интервью")
    before = body.split("## Таблица интервью")[0]
    after = body.split("## Таблица интервью")[1]
    after = after[len(table_part):] if after.startswith("\n" + table_part) or table_part in after else after
    b += md_blocks(before, shift=1)
    b += [("orient", "landscape"), ("h2", "Таблица интервью")]
    b += md_blocks(table_part, shift=1)
    b += [("orient", "portrait")]
    rest = re.split(r"^## Таблица интервью\n", body, flags=re.M)[1]
    rest = rest[len(table_part):]
    b += md_blocks(rest, shift=1)
    b.append(("pagebreak",))

    # ---- 2. AS-IS
    b += [("h1", "2. Модель процесса AS-IS"),
          ("p", "Mermaid sequenceDiagram построена по таблице интервью (промт «Моделирование бизнес-процесса AS-IS»). "
                "Ниже — участники, этапы с метриками и диаграмма. Полный код — в приложении А и в файле 02-as-is.mmd; "
                "в PDF диаграмма векторная и читается при увеличении."),
          ("h3", "Участники"),
          ("table", ["Код", "Участник", "Группа"], participants(asis))]
    head, rows = notes_table(asis, with_automation=False)
    b += [("orient", "landscape"), ("h3", "Этапы AS-IS"), ("table", head, rows),
          ("p", "Развилки на диаграмме: обход очереди личным запросом; срочный запрос руководства; перевод вопроса "
                "в исследование или A/B-тест; нет нужного события (косвенная метрика или заказ разметки); найден или "
                "не найден похожий расчёт; расхождение с кабинетом; ревью для руководства; подвопрос в рамках задачи "
                "или новый. Циклы: уточнение постановки, проверка и пересчёт, дополнительные вопросы заказчика."),
          ("orient", "portrait"),
          ("image", "02-as-is.png", "02-as-is.svg", "Рисунок 1. AS-IS: обработка аналитического запроса (Mermaid sequenceDiagram)"),
          ("pagebreak",)]

    # ---- 3. automation points
    b.append(("h1", "3. Анализ точек автоматизации"))
    pbody = points.split("\n", 1)[1]
    reg = md_section(pbody, "Реестр точек")
    intro = pbody.split("## Реестр точек")[0]
    b += md_blocks(intro, shift=1)
    b += [("orient", "landscape"), ("h2", "Реестр точек")] + md_blocks(reg, shift=1) + [("orient", "portrait")]
    b += [("h2", "Quick Wins")] + md_blocks(md_section(pbody, "Quick Wins"), shift=1)
    b += [("h2", "Матрица «Ценность — Сложность»"),
          ("image", "03-quadrant.png", "03-quadrant.svg", "Рисунок 2. Точки автоматизации на матрице «ценность — сложность»"),
          ("pagebreak",)]

    # ---- 4. TO-BE
    b += [("h1", "4. Модель процесса TO-BE"),
          ("p", "Mermaid sequenceDiagram построена по AS-IS и реестру точек автоматизации (промт «Проектирование "
                "бизнес-процесса TO-BE»). ИИ-агент — отдельный участник в блоке AI Agents. Полный код — "
                "в приложении Б и в файле 04-to-be.mmd."),
          ("h3", "Участники"),
          ("table", ["Код", "Участник", "Группа"], participants(tobe))]
    head, rows = notes_table(tobe, with_automation=True)
    b += [("orient", "landscape"), ("h3", "Этапы TO-BE"), ("table", head, rows), ("orient", "portrait")]
    b += [("h2", "Что изменилось между AS-IS и TO-BE")] + md_blocks(md_section(readme, "Что изменилось между AS-IS и TO-BE"), shift=1)
    b += [("h2", "Роль человека в TO-BE")] + md_blocks(md_section(readme, "Роль человека в TO-BE"), shift=1)
    b += [("image", "04-to-be.png", "04-to-be.svg", "Рисунок 3. TO-BE: обработка запроса с ИИ-агентом (Mermaid sequenceDiagram)"),
          ("pagebreak",)]

    # ---- 5. skill graph
    b += [("h1", "5. Граф навыков ИИ-агента"),
          ("p", "Mermaid graph TD построен по TO-BE и точкам автоматизации (промт «Построение графа навыков ИИ-агента»). "
                "Узлы — способности агента, а не роли и статусы. Автоматизационный навык — вызов API, интеграция, "
                "запись и чтение в системах. Когнитивный — анализ, классификация, генерация, проверка, решение. "
                "Полный код — в приложении В и в файле 05-skill-graph.mmd."),
          ("orient", "landscape"), ("h3", "Навыки"),
          ("table", ["ID", "Область", "Навык", "Что делает", "Вход", "Выход", "Инструмент и участие человека", "Тип"],
           skill_rows(graph)),
          ("h3", "Связи между областями, развилки и циклы"),
          ("p", "Внутри областей связи показывают декомпозицию и порядок. Ниже — переходы между областями и "
                "размеченные развилки. Циклы: A8 → A6 (уточнение), B7 → B5 (исправление SQL), E5 → A3 (подвопрос "
                "заказчика), F3 → B1 (обновлённые шаблоны после экзамена). Параллельные ветки: C1 → C2…C5 → C6."),
          ("table", ["Откуда", "Условие", "Куда"], skill_edges(graph)),
          ("orient", "portrait"),
          ("image", "05-skill-graph.png", "05-skill-graph.svg", "Рисунок 4. Граф навыков ИИ-агента (Mermaid graph TD)"),
          ("h2", "Как граф ложится на сборку агента в n8n")]
    b += md_blocks(md_section(readme, "Как граф навыков ложится на сборку в n8n"), shift=1)
    b.append(("pagebreak",))

    # ---- 6. self-check and assumptions
    b += [("h1", "6. Самопроверка по критериям и допущения")]
    b += md_blocks(md_section(readme, "Самопроверка по критериям ДЗ"), shift=1)
    b += [("h2", "Допущения")] + md_blocks(md_section(readme, "Допущения"), shift=1)
    b.append(("pagebreak",))

    # ---- appendices
    for letter, title, fname in (("А", "Код AS-IS (Mermaid)", "02-as-is.mmd"), ("Б", "Код TO-BE (Mermaid)", "04-to-be.mmd"),
                                 ("В", "Код графа навыков (Mermaid)", "05-skill-graph.mmd")):
        b += [("h1", f"Приложение {letter}. {title}"),
              ("p", f"Файл {fname}. Код вставляется в Mermaid Live Editor или mermaid.ai без правок."),
              ("code", (HERE / fname).read_text(encoding="utf-8").strip()), ("pagebreak",)]
    b.pop()
    return b



VOWELS = set("аеёиоуыэюяАЕЁИОУЫЭЮЯaeiouAEIOU")


def soft_hyphens(text: str, min_len: int = 9) -> str:
    """Soft hyphens inside long words (after a vowel followed by a consonant), so narrow columns break cleanly."""
    def word(m: re.Match) -> str:
        w = m.group(0)
        if len(w) < min_len:
            return w
        out, last = [], 0
        for i, ch in enumerate(w[:-3]):
            out.append(ch)
            if i - last >= 3 and ch in VOWELS and w[i + 1] not in VOWELS and w[i + 1].isalpha() and i >= 2:
                out.append("­")
                last = i
        out.append(w[len(w) - 3 :])
        return "".join(out)

    return re.sub(r"[А-Яа-яЁёA-Za-z]+", word, text)

# ---- inline markdown --------------------------------------------------------------------------------------------
def runs(text: str) -> list[tuple[str, bool, bool]]:
    """(text, bold, code) runs; links keep their text only."""
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    out = []
    for part in re.split(r"(\*\*.+?\*\*|`[^`]+`)", text):
        if not part:
            continue
        if part.startswith("**"):
            out.append((part[2:-2], True, False))
        elif part.startswith("`"):
            out.append((part[1:-1], False, True))
        else:
            out.append((part, False, False))
    return out


def col_weights(header: list[str], rows: list[list[str]], total_cm: float = 25.0, font_pt: float = 8.0) -> list[float]:
    """Column widths in cm: every column fits its longest word, the rest is shared by text volume."""
    char_cm = 0.62 * font_pt * 0.0353
    pad = 0.35
    mins, vols = [], []
    for c in range(len(header)):
        cells = [re.sub(r"\*\*|`", "", r[c]) for r in [header, *rows] if c < len(r)]
        longest = max((len(x) for t in cells for x in t.split()), default=2)
        mins.append(longest * char_cm * (1.15 if c == 0 else 1.0) + pad)
        vols.append(sum(len(t) for t in cells) / len(cells))
    spare = total_cm - sum(mins)
    if spare <= 0:
        return [m * total_cm / sum(mins) for m in mins]
    weights = [max(v, 1.0) ** 0.9 for v in vols]
    return [m + spare * w / sum(weights) for m, w in zip(mins, weights, strict=True)]


# ---- DOCX ---------------------------------------------------------------------------------------------------------
def shade(cell, fill: str) -> None:
    tc = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), fill)
    tc.append(shd)


def set_cell_margins(table, top=50, bottom=50, left=80, right=80) -> None:
    tblPr = table._tbl.tblPr
    mar = OxmlElement("w:tblCellMar")
    for k, v in (("top", top), ("left", left), ("bottom", bottom), ("right", right)):
        e = OxmlElement(f"w:{k}")
        e.set(qn("w:w"), str(v))
        e.set(qn("w:type"), "dxa")
        mar.append(e)
    tblPr.append(mar)


def repeat_header(row) -> None:
    trPr = row._tr.get_or_add_trPr()
    e = OxmlElement("w:tblHeader")
    e.set(qn("w:val"), "true")
    trPr.append(e)


def add_runs(par, text: str, size: float, color: str | None = None, bold: bool = False) -> None:
    for t, b, code in runs(text):
        r = par.add_run(t)
        r.font.size = Pt(size)
        r.font.name = MONO if code else FONT
        r.bold = bold or b
        if color:
            r.font.color.rgb = RGBColor.from_string(color)


def write_docx(blocks: list[tuple], out: Path = OUT_DOCX, title_page: bool = True, start_landscape: bool = False) -> None:
    doc = Document()
    st = doc.styles["Normal"]
    st.font.name = FONT
    st.font.size = Pt(10.5)
    st.element.rPr.rFonts.set(qn("w:eastAsia"), FONT)
    st.paragraph_format.space_after = Pt(6)
    st.paragraph_format.line_spacing = 1.15
    for name, size, before in (("Heading 1", 16, 0), ("Heading 2", 13, 12), ("Heading 3", 11.5, 10)):
        h = doc.styles[name]
        h.font.name = FONT
        h.font.size = Pt(size)
        h.font.bold = True
        h.font.color.rgb = RGBColor.from_string(NAVY)
        h.element.rPr.rFonts.set(qn("w:eastAsia"), FONT)
        h.element.rPr.rFonts.set(qn("w:ascii"), FONT)
        h.element.rPr.rFonts.set(qn("w:hAnsi"), FONT)
        h.paragraph_format.space_before = Pt(before)
        h.paragraph_format.space_after = Pt(6)
        h.paragraph_format.keep_with_next = True

    sec = doc.sections[0]
    if start_landscape:
        sec.orientation = WD_ORIENT.LANDSCAPE
        sec.page_width, sec.page_height = Cm(29.7), Cm(21)
        sec.left_margin = sec.right_margin = Cm(1.6)
        sec.top_margin = sec.bottom_margin = Cm(1.6)
    else:
        sec.page_width, sec.page_height = Cm(21), Cm(29.7)
        sec.left_margin = sec.right_margin = Cm(2)
        sec.top_margin = sec.bottom_margin = Cm(1.8)

    if title_page:
        _title_page(doc)

    landscape = start_landscape
    pending_break = False
    _body(doc, blocks, landscape, pending_break)
    for s in doc.sections:
        fp = s.footer.paragraphs[0]
        fp.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        add_runs(fp, "ДЗ 1 • Обработка аналитических запросов • Десятникова А. Д.", 8, MUTED)
    zoom = doc.settings.element.find(qn("w:zoom"))
    if zoom is not None:
        zoom.set(qn("w:percent"), "100")
    doc.save(out)


def _title_page(doc) -> None:
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(120)
    add_runs(p, "Курс «Автоматизация» • Домашнее задание 1", 12, MUTED)
    p = doc.add_paragraph()
    add_runs(p, "Проработка бизнес-процесса для внедрения ИИ-агента", 24, NAVY, bold=True)
    p = doc.add_paragraph()
    add_runs(p, "Процесс: обработка аналитических запросов продуктовой команды", 14, BLUE, bold=True)
    p = doc.add_paragraph()
    add_runs(p, "Компания: ООО «ДжиДиСи» (GDC), многопроектная студия мобильных игр", 12)
    p.paragraph_format.space_after = Pt(36)
    for line in ("Студент: Десятникова Алиса Денисовна", "Москва, ноябрь 2026"):
        p = doc.add_paragraph()
        add_runs(p, line, 12)
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(48)
    add_runs(p, "Содержание", 12, NAVY, bold=True)
    for line in ("0. Контекст: бизнес-цель, ИИ-диагностика и выбор процесса", "1. Симуляция интервью с экспертом",
                 "2. Модель процесса AS-IS", "3. Анализ точек автоматизации", "4. Модель процесса TO-BE",
                 "5. Граф навыков ИИ-агента", "6. Самопроверка по критериям и допущения",
                 "Приложения А–В. Код диаграмм Mermaid"):
        p = doc.add_paragraph()
        p.paragraph_format.space_after = Pt(2)
        add_runs(p, line, 11)
    doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)


def _body(doc, blocks: list[tuple], landscape: bool, pending_break: bool) -> None:
    def usable_width() -> float:
        s = doc.sections[-1]
        return (s.page_width - s.left_margin - s.right_margin) / 360000  # cm

    for blk in blocks:
        kind = blk[0]
        if kind == "orient":
            want = blk[1] == "landscape"
            if want != landscape:
                s = doc.add_section(WD_SECTION.NEW_PAGE)
                s.orientation = WD_ORIENT.LANDSCAPE if want else WD_ORIENT.PORTRAIT
                s.page_width, s.page_height = (Cm(29.7), Cm(21)) if want else (Cm(21), Cm(29.7))
                s.left_margin = s.right_margin = Cm(1.6 if want else 2)
                s.top_margin = s.bottom_margin = Cm(1.6 if want else 1.8)
                landscape = want
                pending_break = False
            continue
        if kind == "pagebreak":
            pending_break = True
            continue
        if pending_break:
            doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)
            pending_break = False
        if kind in ("h1", "h2", "h3"):
            h = doc.add_heading(level=int(kind[1]))
            add_runs(h, blk[1], {"h1": 16, "h2": 13, "h3": 11.5}[kind], NAVY, bold=True)
        elif kind == "p":
            add_runs(doc.add_paragraph(), blk[1], 10.5)
        elif kind == "bullets":
            for it in blk[1]:
                p = doc.add_paragraph(style="List Bullet")
                p.paragraph_format.space_after = Pt(3)
                add_runs(p, it, 10.5)
        elif kind == "code":
            for line in blk[1].splitlines():
                p = doc.add_paragraph()
                p.paragraph_format.space_after = Pt(0)
                p.paragraph_format.line_spacing = 1.0
                r = p.add_run(line or " ")
                r.font.name = MONO
                r.font.size = Pt(7)
        elif kind == "image":
            png, caption = IMG / blk[1], blk[3]
            from PIL import Image

            w_px, h_px = Image.open(png).size
            max_w, max_h = usable_width(), 23.0 if not landscape else 15.0
            w = min(max_w, max_h * w_px / h_px)
            doc.add_picture(str(png), width=Cm(w))
            doc.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
            p = doc.add_paragraph()
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            add_runs(p, caption, 9, MUTED)
        elif kind == "table":
            header, rows = blk[1], blk[2]
            ncol = len(header)
            size = 8 if ncol >= 7 else 9 if ncol >= 5 else 9.5
            t = doc.add_table(rows=1 + len(rows), cols=ncol)
            t.style = "Table Grid"
            t.alignment = WD_TABLE_ALIGNMENT.CENTER
            t.autofit = False
            set_cell_margins(t)
            total = usable_width()
            widths = [Cm(w) for w in col_weights(header, rows, total, size)]
            for ri, row in enumerate([header, *rows]):
                cells = t.rows[ri].cells
                for ci in range(ncol):
                    cell = cells[ci]
                    cell.width = widths[ci]
                    txt = row[ci] if ci < len(row) else ""
                    par = cell.paragraphs[0]
                    par.paragraph_format.space_after = Pt(0)
                    par.paragraph_format.line_spacing = 1.05
                    add_runs(par, soft_hyphens(txt), size, NAVY if ri == 0 else None, bold=ri == 0)
                    if ri == 0:
                        shade(cell, HEAD_BG)
                    elif ri % 2 == 0:
                        shade(cell, ZEBRA)
            repeat_header(t.rows[0])
            doc.add_paragraph().paragraph_format.space_after = Pt(2)


# ---- HTML / PDF ---------------------------------------------------------------------------------------------------
def inline_html(text: str) -> str:
    out = []
    for t, b, code in runs(text):
        e = html.escape(t)
        out.append(f"<b>{e}</b>" if b else f"<code>{e}</code>" if code else e)
    return "".join(out)


CSS = f"""
@page {{ size: A4; margin: 18mm 20mm; @bottom-right {{ content: counter(page); font: 8pt {FONT}; color: #{MUTED}; }} }}
@page wide {{ size: A4 landscape; margin: 14mm 16mm; }}
body {{ font-family: {FONT}, sans-serif; font-size: 10.5pt; line-height: 1.4; color: #1F2A44; }}
h1 {{ font-size: 16pt; color: #{NAVY}; margin: 0 0 8pt; break-after: avoid; }}
h2 {{ font-size: 13pt; color: #{NAVY}; margin: 14pt 0 6pt; break-after: avoid; }}
h3 {{ font-size: 11.5pt; color: #{NAVY}; margin: 10pt 0 5pt; break-after: avoid; }}
p {{ margin: 0 0 6pt; }} ul {{ margin: 0 0 6pt 16pt; padding: 0; }} li {{ margin-bottom: 3pt; }}
table {{ border-collapse: collapse; width: 100%; margin: 4pt 0 10pt; table-layout: fixed; }}
th, td {{ border: 0.6pt solid #C9D3E8; padding: 3pt 4pt; vertical-align: top; text-align: left; overflow-wrap: anywhere; }}
th {{ background: #{HEAD_BG}; color: #{NAVY}; }} tr:nth-child(even) td {{ background: #{ZEBRA}; }}
thead {{ display: table-header-group; }} tr {{ break-inside: avoid; }}
table.c7 {{ font-size: 7.5pt; }} table.c5 {{ font-size: 8.5pt; }} table.c3 {{ font-size: 9.5pt; }}
.wide {{ page: wide; }} .brk {{ break-before: page; }}
figure {{ margin: 6pt 0 10pt; text-align: center; }} figure svg {{ max-width: 100%; height: auto; max-height: 235mm; }}
figcaption {{ font-size: 9pt; color: #{MUTED}; margin-top: 4pt; }}
pre {{ font: 6.6pt/1.25 {MONO}, monospace; white-space: pre-wrap; overflow-wrap: anywhere; background: #F7F9FD; padding: 6pt; }}
code {{ font-family: {MONO}, monospace; font-size: 0.92em; }}
.title {{ padding-top: 60mm; }} .title .k {{ color: #{MUTED}; font-size: 12pt; }}
.title h1 {{ font-size: 24pt; margin: 6pt 0; }} .title .proc {{ color: #{BLUE}; font-size: 14pt; font-weight: bold; }}
.toc {{ margin-top: 30mm; }} .toc p {{ margin: 2pt 0; }}
"""


def svg_inline(name: str) -> str:
    t = (IMG / name).read_text(encoding="utf-8")
    t = re.sub(r'(<svg[^>]*?)\sstyle="max-width:[^"]*"', r"\1", t, count=1)
    return re.sub(r'(<svg[^>]*?)\swidth="100%"', r"\1", t, count=1)


def write_pdf(blocks: list[tuple]) -> None:
    parts = [f"<!doctype html><html lang='ru'><head><meta charset='utf-8'><style>{CSS}</style></head><body>",
             "<div class='title'><p class='k'>Курс «Автоматизация» • Домашнее задание 1</p>",
             "<h1>Проработка бизнес-процесса для внедрения ИИ-агента</h1>",
             "<p class='proc'>Процесс: обработка аналитических запросов продуктовой команды</p>",
             "<p>Компания: ООО «ДжиДиСи» (GDC), многопроектная студия мобильных игр</p><br>",
             "<p>Студент: Десятникова Алиса Денисовна</p><p>Москва, ноябрь 2026</p>",
             "<div class='toc'><h3>Содержание</h3>"]
    for line in ("0. Контекст: бизнес-цель, ИИ-диагностика и выбор процесса", "1. Симуляция интервью с экспертом",
                 "2. Модель процесса AS-IS", "3. Анализ точек автоматизации", "4. Модель процесса TO-BE",
                 "5. Граф навыков ИИ-агента", "6. Самопроверка по критериям и допущения",
                 "Приложения А–В. Код диаграмм Mermaid"):
        parts.append(f"<p>{html.escape(line)}</p>")
    parts.append("</div></div>")
    wide = False
    brk = True
    opened = False

    def open_block() -> None:
        nonlocal brk, opened
        if opened:
            parts.append("</div>")
        cls = ("wide " if wide else "") + ("brk" if brk else "")
        parts.append(f"<div class='{cls.strip()}'>")
        opened, brk = True, False

    open_block()
    for blk in blocks:
        kind = blk[0]
        if kind == "orient":
            want = blk[1] == "landscape"
            if want != wide:
                wide, brk = want, True
                open_block()
            continue
        if kind == "pagebreak":
            brk = True
            open_block()
            continue
        if kind in ("h1", "h2", "h3"):
            parts.append(f"<{kind}>{inline_html(blk[1])}</{kind}>")
        elif kind == "p":
            parts.append(f"<p>{inline_html(blk[1])}</p>")
        elif kind == "bullets":
            parts.append("<ul>" + "".join(f"<li>{inline_html(i)}</li>" for i in blk[1]) + "</ul>")
        elif kind == "code":
            parts.append(f"<pre>{html.escape(blk[1])}</pre>")
        elif kind == "image":
            parts.append(f"<figure>{svg_inline(blk[2])}<figcaption>{html.escape(blk[3])}</figcaption></figure>")
        elif kind == "table":
            header, rows = blk[1], blk[2]
            n = len(header)
            cls = "c7" if n >= 7 else "c5" if n >= 5 else "c3"
            fpt = 7.5 if n >= 7 else 8.5 if n >= 5 else 9.5
            w = col_weights(header, rows, 26.5 if wide else 17.0, fpt)
            cols = "".join(f"<col style='width:{100 * x / sum(w):.1f}%'>" for x in w)
            head = "".join(f"<th>{inline_html(soft_hyphens(h))}</th>" for h in header)
            body = "".join("<tr>" + "".join(f"<td>{inline_html(soft_hyphens(c))}</td>" for c in r) + "</tr>" for r in rows)
            parts.append(f"<table class='{cls}'><colgroup>{cols}</colgroup><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>")
    parts.append("</div></body></html>")
    OUT_HTML.write_text("".join(parts), encoding="utf-8")
    subprocess.run([str(CHROME), "--headless=new", "--disable-gpu", "--no-pdf-header-footer",
                    f"--print-to-pdf={OUT_PDF}", OUT_HTML.as_uri()], check=True, capture_output=True)


def main() -> None:
    blocks = build_blocks()
    write_docx(blocks)
    write_pdf(blocks)
    print(f"{OUT_DOCX.name}\n{OUT_PDF.name}\nблоков: {len(blocks)}")


if __name__ == "__main__":
    main()
