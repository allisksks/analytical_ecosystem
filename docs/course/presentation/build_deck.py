"""Builds the course deck: process choice + AI maturity diagnostics.

    python docs/course/presentation/build_deck.py

Outputs next to this file: the .pptx, a PDF preview and PNG previews in ``preview/``.
Scores of the diagnostics live in DIMENSIONS below: change a score and rebuild, the index, the radar and the
heat map follow.
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).parent))
from deckkit import Deck, Slide, text_width  # noqa: E402

HERE = Path(__file__).parent
A = HERE / "assets"

NAVY, BLUE, BRIGHT, DEEP = "12203F", "2563EB", "1E40AF", "0021AC"
LIGHT, LINE, WHITE = "EEF2FB", "D6DFF3", "FFFFFF"
TEXT, MUTED = "1F2A44", "7A869F"
PROJECT = "ИИ-агент аналитических запросов"
SCQA = {"БИЗНЕС-ЦЕЛЬ": ("S", "СИТУАЦИЯ"), "ДИАГНОСТИКА": ("S", "СИТУАЦИЯ"), "ВЫБОР ПРОЦЕССА": ("S", "СИТУАЦИЯ"),
        "AS-IS": ("C", "ОСЛОЖНЕНИЕ"), "TO-BE": ("A", "ОТВЕТ"), "РЕЗУЛЬТАТ": ("A", "ОТВЕТ"), "ПРИЛОЖЕНИЯ": ("", "ПРИЛОЖЕНИЯ"),
        "СТРУКТУРА": ("", "СТРУКТУРА")}
GREEN, GREENBG = "1E8E5A", "E3F4EA"
RED, REDBG = "C0392B", "FCE9E6"
AMBER, AMBERBG = "A66A00", "FFF1CF"
PURPLE, PURPLEBG = "6B46C1", "EFE9FB"

# ---- diagnostics data -------------------------------------------------------------------------------------------
# (criterion, score 1..5, True if backed by the thesis / interviews, False if an assumption to confirm)
DIMENSIONS = [
    ("Стратегия и управление", 0.15, [
        ("ИИ-стратегия", 2, True), ("Вовлечённость руководства", 2, True), ("Эффект от ИИ", 1, True),
        ("Структура управления ИИ", 2, True), ("ИИ в операционной модели", 2, True)]),
    ("Люди и культура", 0.15, [
        ("Привлечение ИИ-талантов", 2, True), ("Организация ИИ-команд", 3, True), ("Культура «человек + ИИ»", 3, True),
        ("Развитие ИИ-компетенций", 2, True), ("ИИ в управлении и коммуникациях", 2, True)]),
    ("Инфраструктура", 0.15, [
        ("Готовность к ИИ-нагрузкам", 1, True), ("Доступность для команд", 2, True), ("Управление инцидентами", 2, True),
        ("Открытые библиотеки", 3, True), ("Безопасность и стандарты", 3, True)]),
    ("Данные", 0.15, [
        ("Управление данными", 2, True), ("Фабрика данных", 2, True), ("Качество данных", 1, True),
        ("Данные в принятии решений", 2, True), ("Данные для ИИ-моделей", 1, True)]),
    ("Модели", 0.15, [
        ("Портфель ИИ-моделей", 1, True), ("Доля моделей в продакшене", 1, True), ("Скорость вывода моделей", 1, True),
        ("Мониторинг моделей", 1, True), ("Инженерные практики", 2, True)]),
    ("Внедрение", 0.20, [
        ("Процессы с ИИ в продакшене", 1, True), ("ИИ-аугментация функций", 2, True), ("Клиентские пути с ИИ", 1, True),
        ("Качество процесса внедрения", 1, True), ("Удовлетворённость агентами", 1, True)]),
    ("Исследования и разработки", 0.05, [
        ("Партнёрства с вузами", 2, True), ("Качество R&D-процесса", 2, True), ("Доля исследований", 2, True),
        ("Применимость результатов R&D", 2, True), ("Активность в сообществе", 2, True)]),
]
TARGET = [2.2, 2.6, 2.8, 2.8, 2.0, 2.2, 2.2]  # hypothesis: after the ecosystem and the agent are in production
LEVELS = [("Начальный", 0, 20), ("AI-Enabled", 21, 40), ("AI-Driven", 41, 60), ("AI-First", 61, 80), ("AI-Native", 81, 100)]


def avg(items) -> float:
    return sum(i[1] for i in items) / len(items)


def index(avgs) -> float:
    return sum(a * d[1] for a, d in zip(avgs, DIMENSIONS, strict=True)) / 5 * 100


def level(v: float) -> str:
    return next(n for n, lo, hi in LEVELS if v <= hi + 0.5)


def ru(v: float, nd: int = 1) -> str:
    return f"{v:.{nd}f}".replace(".", ",")


AVGS = [avg(d[2]) for d in DIMENSIONS]
IDX, IDX_T = index(AVGS), index(TARGET)


# ---- shared pieces ----------------------------------------------------------------------------------------------
_counter = [0]
_appx = [False, 0]


def header(s: Slide, section: str) -> None:
    s.image(A / "logos.png", 60, 38, 440)
    s.text(560, 46, 520, 28, "Учебный проект • 2026", 20, MUTED, bold=True)
    letter, word = SCQA[section]
    s.text(1660, 34, 200, 26, letter, 20, "A3AEC4", align="r")
    s.text(1660, 60, 200, 26, word, 20, "A3AEC4", align="r")
    s.path([(60, 1006), (1860, 1006)], LINE, 1.5, arrow=False)
    s.text(1360, 1018, 500, 26, section if section in ("AS-IS", "TO-BE") else section.capitalize(), 20, MUTED, align="r")


def frame(s: Slide, section: str, num: int, title: str) -> None:
    if _appx[0]:
        section = "ПРИЛОЖЕНИЯ"
        _appx[1] += 1
        label = f"П{_appx[1]}"
    elif isinstance(num, str):
        label = num
    else:
        _counter[0] += 1
        label = f"{_counter[0]:02d}"
    header(s, section)
    s.text(60, 140, 1800, 60, [(f"{label}  ", {"color": BLUE}), (title, {})], 44, NAVY, bold=True)


def source(s: Slide, txt: str) -> None:
    s.text(60, 1018, 1290, 26, txt, 20, MUTED)


def card(s: Slide, x, y, w, h, fill=LIGHT, line=None, r=16) -> None:
    if fill in (LIGHT, WHITE) and line is None:
        s.rect(x, y, w, h, fill=fill, line=LINE, r=r, lw=1.5)
    else:
        s.rect(x, y, w, h, fill=fill, line=line, r=r)


def chip(s: Slide, x, y, txt, fill=DEEP, color=WHITE, size=20, h=36, bold=True) -> float:
    w = text_width(txt, size, bold) + 28
    s.rect(x, y, w, h, fill=fill, r=h / 2)
    s.text(x, y, w, h, txt, size, color, bold=bold, align="c", valign="m")
    return w


def bullets(s: Slide, x, y, w, items, size=22, color=TEXT, gap=10, dot=BLUE, rule=LINE) -> float:
    """List without markers: items are separated by hairlines."""
    step = gap + 8
    cy = y
    for i, it in enumerate(items):
        if i:
            s.path([(x, cy - step / 2), (x + w, cy - step / 2)], rule, 1.5, arrow=False)
        cy += s.text(x, cy, w, 0, it, size, color) + step
    return cy


def score_colors(v: float) -> tuple[str, str]:
    if v < 1.5:
        return REDBG, RED
    if v < 2.5:
        return AMBERBG, AMBER
    return GREENBG, GREEN


def task(s: Slide, x, y, w, h, txt, fill=WHITE, line=BLUE, color=TEXT, size=20) -> None:
    s.rect(x, y, w, h, fill=fill, line=line, r=12, lw=2.5)
    s.text(x + 8, y, w - 16, h, txt, size, color, align="c", valign="m", lh=1.15)


def lanes(s: Slide, x, y, w, names, lane_h, label_w=172) -> list[float]:
    """Pool with horizontal lanes; returns the vertical centre of each lane."""
    centres = []
    for i, n in enumerate(names):
        ly = y + i * lane_h
        s.rect(x, ly, w, lane_h, fill=WHITE if i % 2 == 0 else "F6F8FD", line=LINE, lw=2)
        s.rect(x, ly, label_w, lane_h, fill=DEEP)
        s.text(x + 10, ly, label_w - 20, lane_h, n, 20, WHITE, bold=True, align="c", valign="m", lh=1.15)
        centres.append(ly + lane_h / 2)
    return centres


def pain(s: Slide, x, y, txt) -> None:
    w = text_width(txt, 20, True) + 24
    s.rect(x, y, w, 32, fill=REDBG, line=RED, r=8, lw=1.5)
    s.text(x, y, w, 32, txt, 20, RED, bold=True, align="c", valign="m")


# ---- slides -----------------------------------------------------------------------------------------------------
def s_title(d: Deck) -> None:
    s = d.slide("title")
    s.rect(0, 0, 14, 1080, fill="1B2C7A")
    s.image(A / "shape_blue_big.png", 1150, -343, 1290)
    s.image(A / "shape_blue.png", 700, -400, 900)
    s.image(A / "logos.png", 110, 53, 559)
    s.text(110, 122, 700, 28, "Учебный проект • 2026", 20, "4B5873")
    s.text(110, 276, 1000, 30, "ВЫБОР БИЗНЕС-ПРОЦЕССА И ИИ-ДИАГНОСТИКА КОМПАНИИ", 22, BLUE)
    s.text(110, 330, 1100, 0, "ИИ-агент", 88, NAVY, bold=True)
    s.text(110, 432, 1100, 0, "аналитических запросов", 88, NAVY, bold=True)
    s.text(110, 560, 1040, 90, "От вопроса продакта до проверенного ответа без очереди к аналитику. "
           "GameDev-компания, занятие 2", 30, "4B5873", lh=1.3)
    s.text(124, 676, 700, 36, "Десятникова Алиса", 26, NAVY)
    s.text(124, 722, 900, 32, "github.com/allisksks/analytical_ecosystem", 24, "4B5873")
    stats = [(f"{IDX:.0f}", "индекс ИИ-зрелости из 100"), ("5 дней", "до ответа на вопрос сейчас"),
             ("13", "одобренных шаблонов запросов"), ("27", "проверочных запросов агента")]
    for i, (num, lab) in enumerate(stats):
        x = 110 + i * 430
        card(s, x, 842, 412, 140)
        s.text(x + 30, 852, 360, 74, num, 56, BRIGHT, bold=True)
        s.text(x + 30, 932, 360, 30, lab, 22, "4B5873")
    s.notes("Тема: какой процесс я выбрала для внедрения ИИ-агента и насколько компания к этому готова.")


def s_structure(d: Deck) -> None:
    s = d.slide("structure")
    header(s, "СТРУКТУРА")
    s.text(60, 140, 1800, 60, [("Структура доклада по ", {}), ("критериям ДЗ 1", {"color": BLUE})], 44, NAVY, bold=True)
    steps = ["бизнес-цель", "процесс", "интервью", "AS-IS", "точки автоматизации", "TO-BE", "граф навыков"]
    x = 60
    for i, st in enumerate(steps):
        w = chip(s, x, 232, st, DEEP if i >= 2 else LIGHT, WHITE if i >= 2 else NAVY, 22, 44)
        x += w
        if i < len(steps) - 1:
            s.path([(x + 8, 254), (x + 40, 254)], BLUE, 2.5)
            x += 48
    s.text(x + 24, 232, 500, 44, "выделено: пять критериев ДЗ 1", 20, MUTED, valign="m")
    cols = [
        [("Раздел 1", "Контекст и выбор процесса", ["Компания, бизнес-цель и узкое место", "Бизнес-цель в измеримых показателях",
                                                    "Где возникает этап: пайплайны", "Приоритизация процессов"])],
        [("Раздел 2", "Интервью и AS-IS", ["Интервью с экспертом", "Модель AS-IS"]),
         ("Раздел 3", "Точки автоматизации", ["Реестр, решения и Quick Wins"])],
        [("Раздел 4", "TO-BE и граф навыков", ["Редизайн процесса", "Модель TO-BE", "Роль человека и автономность", "Граф навыков агента"]),
         ("Итог", "Соответствие критериям", ["Критерии ДЗ 1: где закрыт каждый", "Выводы"])],
    ]
    n = 1
    for ci, col in enumerate(cols):
        x = 60 + ci * 610
        y = 316
        for label, name, items in col:
            caps(s, x, y, 160, label)
            s.text(x + 150, y - 4, 430, 34, name, 26, NAVY, bold=True)
            y += 44
            s.path([(x, y), (x + 580, y)], NAVY, 2, arrow=False)
            for it in items:
                s.text(x, y, 60, 52, f"{n:02d}", 22, BLUE, bold=True, valign="m")
                s.text(x + 60, y, 520, 52, it, 22, TEXT, valign="m")
                y += 52
                s.path([(x, y), (x + 580, y)], LINE, 1.5, arrow=False)
                n += 1
            y += 40
    s.rect(60, 900, 1800, 90, fill=LIGHT, line=LINE, r=14, lw=1.5)
    s.text(92, 900, 1740, 90, [("Приложения П1–П19: ", {"bold": True, "color": NAVY}),
                               ("пайплайны и типы запросов, полные диаграммы ДЗ 1, ИИ-диагностика, SIPOC, ИТ-ландшафт, "
                                "архитектура, пакет знаний, метрики эффекта, дорожная карта", {})], 22, TEXT, valign="m", lh=1.25)
    s.notes("В основной части — только то, что оценивается в ДЗ 1. Всё остальное вынесено в приложения.")


def s_context(d: Deck) -> None:
    s = d.slide("context")
    frame(s, "ДИАГНОСТИКА", 1, "Контекст: компания, бизнес-цель и узкое место")
    s.image(A / "org_structure.png", 60, 240, 1090)
    s.text(60, 716, 1090, 28, "Организационная структура аналитической вертикали (диаграмма из ВКР)", 20, MUTED)
    for i, (num, lab) in enumerate([("60%", "времени аналитика уходит на подготовку данных"),
                                    ("5 дней", "минимум до ответа на типовой продуктовый вопрос"),
                                    ("<10%", "выводов исследований сохранено в базе знаний")]):
        x = 60 + i * 370
        s.text(x, 770, 350, 86, num, 68, BRIGHT, bold=True)
        s.text(x, 862, 330, 0, lab, 22, NAVY, bold=True)
    card(s, 1200, 240, 660, 250, fill=WHITE, line=BLUE)
    s.rect(1200, 240, 660, 64, fill=BLUE, r=18)
    s.rect(1200, 280, 660, 24, fill=BLUE)
    s.text(1200, 240, 660, 64, "ООО «ДжиДиСи» (GDC)", 28, WHITE, bold=True, align="c", valign="m")
    for i, (num, lab) in enumerate([("2017", "год основания"), ("8B+", "загрузок"), ("150+", "проектов")]):
        s.text(1200 + i * 220, 326, 220, 46, num, 36, NAVY, bold=True, align="c")
        s.text(1200 + i * 220, 376, 220, 28, lab, 20, MUTED, align="c")
    s.text(1230, 424, 600, 56, "Многопроектная студия мобильных игр: собственная разработка и издательство", 20, TEXT)
    card(s, 1200, 514, 660, 400)
    s.text(1230, 536, 600, 34, "Бизнес-цель", 26, NAVY, bold=True)
    s.text(1230, 578, 600, 0, "Ускорить продуктовые решения и освободить аналитиков для исследований", 22, TEXT)
    s.text(1230, 664, 600, 34, "Узкое место", 26, NAVY, bold=True)
    bullets(s, 1230, 708, 600, [
        "Аналитик — единая точка всех продуктовых процессов",
        "Запросы ждут очереди, SQL каждый раз пишется с нуля",
        "Знания о данных хранятся в головах и личных файлах",
        "Пять контуров данных не связаны между собой"], 22)
    source(s, "Источник: интервью четырёх стейкхолдеров GDC (4 ч 15 мин, апрель 2026); ВКР, глава 2")
    s.notes("Компания та же, что в дипломе. Узкое место — аналитик, через которого проходят все запросы.")


def s_goal(d: Deck) -> None:
    s = d.slide("goal")
    frame(s, "БИЗНЕС-ЦЕЛЬ", 0, "Бизнес-цель в измеримых показателях")
    s.rect(60, 240, 1800, 124, fill=DEEP, r=16)
    s.text(96, 240, 1730, 124, [("«Внедрить ИИ» — не цель. ", {"color": "9DB4FF"}),
                                ("Цель: сократить время до ответа на типовой продуктовый вопрос с 5 рабочих дней до часов "
                                 "без потери точности", {})], 28, WHITE, bold=True, valign="m", lh=1.3)
    cards = [
        ("Время цикла", "от вопроса до ответа", "от 5 раб. дней", "часы"),
        ("Стоимость", "часы аналитика на запрос", "не измерялась", "измерить и снизить"),
        ("Качество", "доля верных ответов", "не измерялась", "не ниже, чем у аналитика"),
        ("Производительность", "запросов без аналитика", "0%", "измерить"),
    ]
    for i, (name, what, asis, tobe) in enumerate(cards):
        x = 60 + i * 455
        card(s, x, 392, 435, 296)
        s.text(x + 28, 410, 380, 40, name, 30, NAVY, bold=True)
        s.text(x + 28, 454, 380, 28, what, 20, MUTED)
        s.path([(x + 28, 500), (x + 407, 500)], LINE, 1.5, arrow=False)
        caps(s, x + 28, 516, 180, "AS-IS")
        s.text(x + 28, 546, 380, 34, asis, 26, TEXT, bold=True)
        caps(s, x + 28, 598, 180, "Цель", BLUE)
        s.text(x + 28, 628, 380, 34, tobe, 26, BLUE, bold=True)
    chain = [("Сначала", "Бизнес-метрика", "время до ответа на продуктовый вопрос", True),
             ("Затем", "Процесс", "обработка аналитических запросов", False),
             ("Только потом", "Операции", "уточнение, поиск данных, SQL, проверка, ответ", False)]
    for i, (step, name, sub, main) in enumerate(chain):
        x = 60 + i * 616
        s.rect(x, 720, 568, 170, fill=BLUE if main else WHITE, line=None if main else LINE, r=16, lw=1.5)
        caps(s, x, 738, 568, step, "D6E2FF" if main else MUTED, align="c")
        s.text(x, 772, 568, 44, name, 34, WHITE if main else NAVY, bold=True, align="c")
        s.text(x + 24, 826, 520, 54, sub, 22, WHITE if main else TEXT, align="c", lh=1.2)
        if i < 2:
            s.path([(x + 574, 805), (x + 610, 805)], NAVY, 3)
    s.text(60, 914, 1800, 60, "Главная метрика — время цикла. Остальные три показателя служат ограничениями: "
           "скорость не должна покупаться ценой точности.", 22, TEXT)
    source(s, "AS-IS по времени цикла — интервью стейкхолдеров GDC (ВКР). Стоимость и качество ранее не измерялись")
    s.notes("Начинаю с бизнес-цели: время до ответа. От метрики иду к процессу и только потом к операциям.")


def s_method(d: Deck) -> None:
    s = d.slide("method")
    frame(s, "ДИАГНОСТИКА", 2, "Методика ИИ-диагностики: индекс ИИ-зрелости")
    roman = ["I", "II", "III", "IV", "V", "VI", "VII"]
    for i, (name, wgt, _) in enumerate(DIMENSIONS):
        x = 60 + i * 260
        main = name == "Внедрение"
        if main:
            s.rect(x, 240, 240, 250, fill=DEEP, r=16)
        else:
            card(s, x, 240, 240, 250)
        s.text(x + 20, 256, 200, 30, roman[i], 22, "9DB4FF" if main else BLUE, bold=True)
        s.text(x + 20, 294, 212, 68, name, 23, WHITE if main else NAVY, bold=True, lh=1.2)
        s.text(x + 20, 380, 200, 64, f"{int(wgt * 100)}%", 50, WHITE if main else BRIGHT, bold=True)
        s.text(x + 20, 448, 210, 28, "вес • 5 критериев", 20, "C9D6F2" if main else MUTED)
    caps(s, 60, 528, 600, "Как считается индекс")
    s.path([(60, 566), (1860, 566)], NAVY, 2, arrow=False)
    steps = [("35 критериев", "каждый оценивается по шкале от 1 до 5"),
             ("Средний балл", "по каждому из семи измерений"),
             ("Взвешенная сумма", "средние умножаются на веса измерений"),
             ("Шкала 0–100", "итог делится на 5 и переводится в проценты")]
    for i, (t_, sub) in enumerate(steps):
        x = 60 + i * 455
        s.text(x, 582, 70, 80, str(i + 1), 60, BLUE, bold=True)
        s.text(x + 76, 588, 350, 34, t_, 26, NAVY, bold=True)
        s.text(x + 76, 626, 350, 56, sub, 20, MUTED, lh=1.2)
    caps(s, 60, 720, 600, "Уровни зрелости")
    for i, (n, lo, hi) in enumerate(LEVELS):
        x = 60 + i * 360
        cur = n == level(IDX)
        s.rect(x, 760, 348, 96, fill=BLUE if cur else LIGHT, line=None if cur else LINE, r=14, lw=1.5)
        s.text(x, 772, 348, 36, n, 26, WHITE if cur else NAVY, bold=True, align="c")
        s.text(x, 812, 348, 30, f"{lo}–{hi}%", 22, "D6E2FF" if cur else MUTED, align="c")
    s.text(60, 884, 1800, 60, "Профиль важнее итогового числа: высокий балл в одном измерении не компенсирует провал в другом. "
           "Диагностика повторяется для оценки динамики.", 22, TEXT)
    source(s, "Источник: Кузьминых А. «ИИ-диагностика бизнеса»; конспект лекции 1")
    s.notes("Семь измерений, 35 критериев. Внедрение весит больше остальных: 20 процентов.")


def s_profile(d: Deck) -> None:
    s = d.slide("profile")
    frame(s, "ДИАГНОСТИКА", 3, "Профиль ИИ-зрелости GDC")
    cx, cy, R = 520, 640, 290
    n = len(DIMENSIONS)

    def pt(i, v):
        ang = -math.pi / 2 + 2 * math.pi * i / n
        return (cx + R * v / 5 * math.cos(ang), cy + R * v / 5 * math.sin(ang))

    for lv in range(5, 0, -1):
        s.poly([pt(i, lv) for i in range(n)], fill=WHITE if lv % 2 else "F4F7FD", line=LINE, lw=1.5)
    for i in range(n):
        s.path([(cx, cy), pt(i, 5)], LINE, 1.5, arrow=False)
    for lv in range(1, 6):
        s.text(cx + 6, cy - R * lv / 5 - 24, 30, 26, str(lv), 20, MUTED)
    s.poly([pt(i, TARGET[i]) for i in range(n)], line=GREEN, lw=3, dash=True)
    s.poly([pt(i, AVGS[i]) for i in range(n)], fill=BRIGHT, line=BLUE, lw=3.5, alpha=0.28)
    for i in range(n):
        px, py = pt(i, AVGS[i])
        s.ellipse(px - 7, py - 7, 14, 14, fill=BLUE)
    short = ["Стратегия и управление", "Люди и культура", "Инфраструктура", "Данные", "Модели", "Внедрение", "R&D"]
    for i, nm in enumerate(short):
        ang = -math.pi / 2 + 2 * math.pi * i / n
        lx, ly = cx + (R + 28) * math.cos(ang), cy + (R + 28) * math.sin(ang)
        al = "c" if abs(math.cos(ang)) < 0.3 else ("l" if math.cos(ang) > 0 else "r")
        bx = lx - 130 if al == "c" else (lx if al == "l" else lx - 260)
        by = ly - 54 if math.sin(ang) < -0.5 else (ly if math.sin(ang) > 0.5 else ly - 26)
        s.text(bx, by, 260, 26, nm, 20, NAVY, bold=True, align=al)
        s.text(bx, by + 26, 260, 28, ru(AVGS[i]), 22, score_colors(AVGS[i])[1], bold=True, align=al)
    s.path([(70, 996), (120, 996)], BLUE, 3.5, arrow=False)
    s.text(130, 982, 300, 28, "текущее состояние", 20, TEXT)
    s.path([(400, 996), (450, 996)], GREEN, 3, arrow=False, dash=True)
    s.text(460, 982, 620, 28, "цель после внедрения экосистемы и агента (гипотеза)", 20, TEXT)

    x = 1090
    card(s, x, 240, 770, 250)
    s.text(x + 36, 258, 400, 30, "Индекс ИИ-зрелости", 22, MUTED)
    s.text(x + 36, 280, 300, 132, f"{IDX:.0f}", 104, BRIGHT, bold=True)
    s.text(x + 36 + text_width(f"{IDX:.0f}", 104, True) + 14, 346, 160, 44, "из 100", 30, NAVY)
    chip(s, x + 400, 300, level(IDX), BLUE, WHITE, 28, 56)
    s.text(x + 400, 372, 340, 60, "ИИ используется точечно, пилоты не связаны общей логикой", 20, TEXT, lh=1.2)
    bx, bw = x + 36, 698
    for i, (_, lo, hi) in enumerate(LEVELS):
        s.rect(bx + bw * i / 5 + 2, 440, bw / 5 - 4, 14, fill=BLUE if level(IDX) == LEVELS[i][0] else "C9D6F2", r=7)
    mx = bx + bw * IDX / 100
    s.poly([(mx - 9, 458), (mx + 9, 458), (mx, 472)][::-1], fill=DEEP)
    tx = bx + bw * IDX_T / 100
    s.poly([(tx - 9, 458), (tx + 9, 458), (tx, 472)][::-1], fill=GREEN)

    rows = [(GREENBG, GREEN, "Сильнее всего", f"Люди и культура — {ru(AVGS[1])}", "кросс-функциональные команды, культура сотрудничества с ИИ"),
            (REDBG, RED, "Слабее всего", f"Модели и Внедрение — {ru(AVGS[4])}", "нет моделей и процессов с ИИ в продакшене"),
            (AMBERBG, AMBER, "Главный блокер", f"Данные — {ru(AVGS[3])}", "пять несвязанных контуров, ошибки разметки видны через 48+ ч"),
            (LIGHT, BLUE, "Цель", f"{IDX_T:.0f} из 100 — {level(IDX_T)}", "после внедрения экосистемы и агента; гипотеза, не измерено")]
    for i, (bg, fg, lab, head, sub) in enumerate(rows):
        y = 514 + i * 122
        card(s, x, y, 770, 108, fill=bg)
        s.text(x + 28, y + 14, 220, 28, lab, 20, fg, bold=True)
        s.text(x + 28, y + 44, 720, 30, head, 24, NAVY, bold=True)
        s.text(x + 28, y + 76, 720, 26, sub, 20, TEXT)
    s.notes(f"Индекс {IDX:.0f} из 100, уровень AI-Enabled. Главное ограничение — данные и отсутствие внедрений.")


def s_heatmap(d: Deck) -> None:
    s = d.slide("heatmap")
    frame(s, "ДИАГНОСТИКА", 4, "Оценки по 35 критериям")
    x0, y0, lw_, cw, aw, rh = 60, 236, 310, 268, 150, 98
    caps(s, x0, y0 + 6, lw_, "Измерение и вес")
    caps(s, x0 + lw_, y0 + 6, 5 * cw, "Критерии и оценки по шкале 1–5")
    caps(s, x0 + lw_ + 5 * cw, y0 + 6, aw, "Средний", align="c")
    s.path([(x0, y0 + 42), (x0 + lw_ + 5 * cw + aw, y0 + 42)], NAVY, 2, arrow=False)
    for r, (name, wgt, items) in enumerate(DIMENSIONS):
        y = y0 + 50 + r * (rh + 6)
        s.rect(x0, y, lw_ - 6, rh, fill=LIGHT, r=10)
        s.text(x0 + 20, y + 14, lw_ - 40, 52, name, 22, NAVY, bold=True, lh=1.15)
        s.text(x0 + 20, y + 66, lw_ - 40, 24, f"вес {int(wgt * 100)}%", 20, MUTED)
        for c, (crit, sc, proven) in enumerate(items):
            cx = x0 + lw_ + c * cw
            bg, fg = score_colors(sc)
            s.rect(cx, y, cw - 6, rh, fill=bg, r=10)
            s.text(cx + 12, y + 10, cw - 74, rh - 20, crit + ("" if proven else " *"), 20, TEXT, valign="m", lh=1.15)
            s.text(cx + cw - 66, y, 50, rh, str(sc), 40, fg, bold=True, align="c", valign="m")
        ax = x0 + lw_ + 5 * cw
        bg, fg = score_colors(AVGS[r])
        s.rect(ax, y, aw, rh, fill=WHITE, line=fg, r=10, lw=2.5)
        s.text(ax, y, aw, rh, ru(AVGS[r]), 40, fg, bold=True, align="c", valign="m")
    y = y0 + 50 + 7 * (rh + 6) + 4
    s.text(60, y, 1800, 28, [("Источники: ", {"bold": True}), ("20 критериев — интервью стейкхолдеров и аудит AS-IS из ВКР, 15 критериев — экспертная оценка автора.   ", {}),
                             (f"Итог: {ru(IDX)}% — {level(IDX)}", {"bold": True, "color": BLUE})], 20, TEXT)
    s.notes("20 оценок опираются на интервью и аудит из диплома, 15 — моя экспертная оценка как сотрудника.")


def s_swot(d: Deck) -> None:
    s = d.slide("swot")
    frame(s, "ДИАГНОСТИКА", 5, "SWOT-анализ готовности к ИИ")
    cells = [
        ("S", "Сильные стороны", "EAF6EF", "BFE3CC", GREEN, [
            "Собственная инфраструктура и контур данных по 152-ФЗ",
            "Кросс-функциональные команды и культура сотрудничества с ИИ",
            "Большой массив игровых данных по 150+ проектам",
            "Спроектирована экосистема: реестр событий, эксперименты, база знаний"]),
        ("W", "Слабые стороны", "FCEEEC", "F1C7C1", RED, [
            "Пять контуров данных без сквозного идентификатора игрока",
            "Ошибки разметки обнаруживаются через 48+ часов",
            "Нет моделей в продакшене, метрик эффекта и мощностей под ИИ",
            "Знания в головах: сохранено менее 10% выводов"]),
        ("O", "Возможности", LIGHT, LINE, BLUE, [
            "Быстрые победы в повторяемых процессах аналитики",
            "Неявные знания аналитиков превращаются в данные компании",
            "Аналитики высвобождаются для исследований",
            "Готовность людей позволяет быстро внедрить первого агента"]),
        ("T", "Угрозы и ограничения", WHITE, LINE, NAVY, [
            "Автоматизация хаоса при слабом фундаменте данных",
            "Уверенный неверный ответ ведёт к неверному продуктовому решению",
            "Сопротивление изменениям: страх замещения аналитиков",
            "Локальные модели требуют мощностей, которых пока нет"]),
    ]
    for i, (letter, title, bg, ln, fg, items) in enumerate(cells):
        x, y = 60 + (i % 2) * 910, 236 + (i // 2) * 384
        s.rect(x, y, 890, 366, fill=bg, line=ln, r=16, lw=1.5)
        s.text(x + 32, y + 14, 80, 84, letter, 68, fg, bold=True)
        s.text(x + 112, y + 34, 700, 48, title, 30, NAVY, bold=True, valign="m")
        bullets(s, x + 34, y + 116, 822, items, 23, TEXT, gap=12, rule=ln)
    source(s, "Вывод: начинать с процесса, где данные уже достаточны, и параллельно строить фундамент данных")
    s.notes("Стратегия идёт от бизнес-цели: берём процесс без критических блокеров.")


def s_priority(d: Deck) -> None:
    s = d.slide("priority")
    frame(s, "ВЫБОР ПРОЦЕССА", 6, "Приоритизация процессов: эффект × сложность")
    ox, oy, pw, ph = 150, 250, 720, 660
    quads = [(0, 0, "EAF6EF", "Быстрые победы", GREEN), (1, 0, LIGHT, "Среднесрочный фундамент", BLUE),
             (0, 1, "F7F9FD", "Попутные улучшения", MUTED), (1, 1, "F7F9FD", "Отложить", MUTED)]
    for qx, qy, bg, lab, fg in quads:
        s.rect(ox + qx * pw / 2, oy + qy * ph / 2, pw / 2 - 4, ph / 2 - 4, fill=bg, r=14)
        caps(s, ox + qx * pw / 2 + 18, oy + (112 if qy == 0 else ph - 50), 336, lab, fg)
    s.path([(ox - 14, oy + ph + 14), (ox + pw + 10, oy + ph + 14)], NAVY, 2.5)
    s.path([(ox - 14, oy + ph + 14), (ox - 14, oy - 10)], NAVY, 2.5)
    caps(s, ox, oy + ph + 30, pw, "Сложность внедрения →", NAVY, align="c")
    for i, ch in enumerate("ЭФФЕКТ"):
        s.text(70, oy + 220 + i * 34, 40, 30, ch, 20, NAVY, bold=True, align="c")
    s.text(70, oy + 180, 40, 30, "↑", 22, NAVY, bold=True, align="c")
    cands = [
        ("A", "Обработка аналитических запросов", 5, 2, "нет", True),
        ("B", "Валидация разметки событий", 4, 3, "нужен реестр событий", False),
        ("C", "Фиксация выводов A/B-тестов", 3, 2, "нет", False),
        ("D", "Сборка дашбордов по запросу", 3, 4, "нужны единые витрины", False),
        ("E", "Прогноз оттока игроков (ML)", 4, 5, "нет данных для модели", False),
    ]
    for code, _, eff, cmpl, _, sel in cands:
        px = ox + (cmpl - 0.5) / 5 * pw
        py = oy + ph - (eff - 0.5) / 5 * ph
        rr = 38 if sel else 28
        s.ellipse(px - rr, py - rr, 2 * rr, 2 * rr, fill=BLUE if sel else WHITE, line=BLUE, lw=3)
        s.text(px - rr, py - rr, 2 * rr, 2 * rr, code, 30 if sel else 24, WHITE if sel else BLUE, bold=True, align="c", valign="m")
    rows = []
    for code, name, eff, cmpl, block, sel in cands:
        rows.append([(code, {"color": BLUE, "bold": True, "size": 26}), (name, {"color": NAVY, "bold": sel}),
                     (str(eff), {"bold": True, "size": 26}), (str(cmpl), {"bold": True, "size": 26}),
                     (block, {"color": GREEN if block == "нет" else RED, "size": 20})])
    end = table(s, 972, 250, [("", 56, "l"), ("Процесс-кандидат", 384, "l"), ("Эффект", 116, "c"), ("Сложность", 150, "c"),
                              ("Блокер", 182, "l")], rows, row_h=78, highlight=0)
    s.rect(960, end + 28, 900, 910 - end - 28, fill=DEEP, r=16)
    s.text(992, end + 46, 840, 36, "Выбран процесс A", 28, WHITE, bold=True)
    bullets(s, 992, end + 96, 836, [
        "зона RUN: повторяемый, с понятными правилами и метриками",
        "узкое место измеримо: время до ответа и доля рутины",
        "цена ошибки умеренная: агент только читает данные"], 22, WHITE, gap=6, rule="3355D6")
    source(s, "Оценки эффекта и сложности — экспертные, шкала 1–5; приоритет = высокий эффект без критических блокеров")
    s.notes("Пять кандидатов. Запросы к аналитикам — быстрая победа: высокий эффект, нет блокеров по данным.")


def s_sipoc(d: Deck) -> None:
    s = d.slide("sipoc")
    frame(s, "ВЫБОР ПРОЦЕССА", 7, "Паспорт процесса и SIPOC")
    facts = [("Процесс", "Обработка аналитических запросов"),
             ("Тип", "Поддерживающий, зона RUN"),
             ("Владелец", "Руководитель отдела аналитики"),
             ("Ключевая метрика", "Время до ответа на запрос")]
    card(s, 60, 236, 1800, 128)
    for i, (k, v) in enumerate(facts):
        x = 60 + i * 450
        caps(s, x + 28, 254, 400, k)
        s.text(x + 28, 290, 400, 64, v, 24, NAVY, bold=True, lh=1.2)
        if i:
            s.path([(x, 256), (x, 344)], LINE, 1.5, arrow=False)
    cols = [
        ("Поставщики", "Suppliers", ["Продакт-менеджер", "Гейм-дизайнер", "Маркетинг", "Руководство", "Системы трекинга и атрибуции"]),
        ("Входы", "Inputs", ["Вопрос в свободной форме", "События, платежи, реклама", "Определения метрик", "Описание разметки событий"]),
        ("Процесс", "Process", ["Принять запрос", "Уточнить постановку", "Найти данные", "Посчитать", "Проверить", "Ответить"]),
        ("Выходы", "Outputs", ["Ответ: число или таблица", "SQL-запрос и оговорки", "Определение метрики и источник", "Запись в базе знаний"]),
        ("Потребители", "Customers", ["Продуктовая команда", "Руководство", "Другие аналитики", "База знаний компании"]),
    ]
    for i, (title, sub, items) in enumerate(cols):
        x = 60 + i * 364
        mid = title == "Процесс"
        by = cap_card(s, x, 392, 344, 436, title, sub, fill=DEEP if mid else BLUE)
        if mid:
            items = [f"{j + 1}.  {it}" for j, it in enumerate(items)]
        bullets(s, x + 26, by, 292, items, 22, NAVY if mid else TEXT, gap=10)
        if i < 4:
            s.path([(x + 346, 434), (x + 362, 434)], NAVY, 2.5)
    s.rect(60, 850, 1800, 140, fill=DEEP, r=16)
    caps(s, 96, 868, 500, "Границы процесса", "9DB4FF")
    s.text(96, 902, 900, 76, "От вопроса заказчика в свободной форме до ответа, записанного в базу знаний", 26, WHITE, bold=True, lh=1.22)
    caps(s, 1060, 868, 500, "Не входит", "9DB4FF")
    s.text(1060, 902, 770, 76, "исследования, A/B-тесты и разметка событий: это смежные процессы", 22, "E3EAFF", lh=1.25)
    s.notes("SIPOC показывает границы процесса: от вопроса заказчика до записи ответа в базу знаний.")


def s_bpmn_asis(d: Deck) -> None:
    s = d.slide("bpmn_asis")
    frame(s, "AS-IS", 8, "AS-IS: процесс обработки запроса в нотации BPMN")
    c = lanes(s, 60, 250, 1800, ["Заказчик (продакт)", "Руководитель аналитики", "Аналитик данных"], 180)
    tw, th = 176, 84

    s.ellipse(246, c[0] - 18, 36, 36, fill=WHITE, line=GREEN, lw=3)
    task(s, 300, c[0] - th / 2, tw, th, "Задать вопрос аналитику")
    s.path([(282, c[0]), (300, c[0])])
    task(s, 300, c[1] - th / 2, tw, th, "Поставить в очередь, назначить")
    s.path([(388, c[0] + th / 2), (388, c[1] - th / 2)])
    x3 = 520
    task(s, x3, c[2] - th / 2, tw, th, "Уточнить постановку")
    s.path([(476, c[1]), (498, c[1]), (498, c[2]), (x3, c[2])])
    task(s, x3, c[0] - th / 2, tw, th, "Ответить на уточнения")
    s.path([(x3 + 60, c[2] - th / 2), (x3 + 60, c[0] + th / 2)], dash=True)
    s.path([(x3 + 116, c[0] + th / 2), (x3 + 116, c[2] - th / 2)], dash=True)
    xs = [740, 960, 1180]
    for xx, txt in zip(xs, ["Найти таблицы и события", "Написать SQL с нуля", "Запустить и отладить"], strict=True):
        task(s, xx, c[2] - th / 2, tw, th, txt)
    s.path([(x3 + tw, c[2]), (xs[0], c[2])])
    s.path([(xs[0] + tw, c[2]), (xs[1], c[2])])
    s.path([(xs[1] + tw, c[2]), (xs[2], c[2])])
    gx = 1430
    s.diamond(gx, c[2], 76, fill=WHITE, line=AMBER, lw=3)
    s.text(gx - 20, c[2] - 22, 40, 44, "×", 34, AMBER, bold=True, align="c", valign="m")
    s.text(gx - 50, c[2] - 76, 100, 26, "Верно?", 20, TEXT, bold=True, align="c")
    s.path([(xs[2] + tw, c[2]), (gx - 38, c[2])])
    s.path([(gx, c[2] + 38), (gx, c[2] + 76), (xs[1] + tw / 2, c[2] + 76), (xs[1] + tw / 2, c[2] + th / 2)], RED)
    s.text(gx - 180, c[2] + 48, 170, 24, "нет", 20, RED, bold=True, align="r")
    x8 = 1530
    task(s, x8, c[2] - th / 2, tw, th, "Оформить ответ")
    s.path([(gx + 38, c[2]), (x8, c[2])])
    s.text(gx + 40, c[2] - 30, 60, 24, "да", 20, GREEN, bold=True)
    task(s, x8, c[0] - th / 2, tw, th, "Получить ответ")
    s.path([(x8 + tw / 2, c[2] - th / 2), (x8 + tw / 2, c[0] + th / 2)])
    s.ellipse(1760, c[0] - 24, 48, 48, fill=WHITE, line=RED, lw=6)
    s.path([(x8 + tw, c[0]), (1760, c[0])])

    pain(s, 300, c[1] + 48, "очередь: дни")
    pain(s, x3 + 190, c[1] - 16, "несколько кругов переписки")
    pain(s, 740, c[2] - 82, "знания в головах")
    pain(s, 960, c[2] - 82, "нет шаблонов")
    pain(s, 1180, c[2] - 82, "поздние ошибки")
    pain(s, 1500, c[1] - 16, "вывод не сохраняется")

    for i, (num, lab) in enumerate([("от 5 дней", "время до ответа на типовой запрос"),
                                    ("около 60%", "времени аналитика — подготовка данных"),
                                    ("менее 10%", "выводов попадает в базу знаний")]):
        x = 60 + i * 610
        card(s, x, 820, 580, 170)
        s.text(x + 28, 836, 520, 70, num, 56, BRIGHT, bold=True)
        s.text(x + 28, 916, 520, 60, lab, 22, NAVY, bold=True)
    source(s, "Красным отмечены точки потерь. Полная модель AS-IS из ДЗ 1 (9 этапов, Mermaid) — приложение П3")
    s.notes("Весь процесс проходит через одного аналитика. Шесть точек потерь отмечены красным.")


def s_landscape(d: Deck) -> None:
    s = d.slide("landscape")
    frame(s, "AS-IS", 9, "AS-IS: ИТ-ландшафт и потери в смежных процессах")
    s.image(A / "asis_landscape.png", 60, 240, 1060)
    s.text(60, 962, 1060, 28, "Пять контуров данных без сквозной интеграции (диаграмма из ВКР)", 20, MUTED)
    tx = 1170
    rows = [[("Разметка событий", {"color": NAVY, "bold": True}), "5–7 дней", ("48+ ч слепое пятно", {"color": RED, "size": 20})],
            [("Построение дашборда", {"color": NAVY, "bold": True}), "до 3–5 недель", ("зависит от разметки", {"color": RED, "size": 20})],
            [("Продуктовое исследование", {"color": NAVY, "bold": True}), "3–6 недель", ("устный опрос коллег", {"color": RED, "size": 20})],
            [("A/B-тест", {"color": NAVY, "bold": True}), "2–4 месяца", ("<10% сохранённых результатов", {"color": RED, "size": 20})]]
    end = table(s, tx, 240, [("Процесс", 270, "l"), ("Длительность", 190, "l"), ("Ключевой дефект", 230, "l")], rows, row_h=82)
    s.rect(tx, end + 30, 690, 990 - end - 30, fill=DEEP, r=16)
    s.text(tx + 28, end + 48, 630, 36, "Что это значит для агента", 26, WHITE, bold=True)
    bullets(s, tx + 28, end + 98, 634, [
        "Запрос к аналитику — вложенный шаг всех четырёх процессов",
        "Агенту нужен единый слой данных и определения метрик",
        "Агент строится поверх экосистемы из ВКР, а не поверх текущего ландшафта"], 22, WHITE, gap=12, rule="3355D6")
    source(s, "Источник: ВКР, раздел 2.3, BPMN-1…BPMN-4; Khalifa et al., ACM Computing Surveys, 2016")
    s.notes("Диаграмма из диплома. ИИ поверх такого ландшафта автоматизировал бы хаос.")


def s_bpmn_tobe(d: Deck) -> None:
    s = d.slide("bpmn_tobe")
    frame(s, "TO-BE", 10, "TO-BE: процесс с ИИ-агентом в нотации BPMN")
    c = lanes(s, 60, 240, 1800, ["Заказчик", "ИИ-агент", "Платформа (код)", "Аналитик (оператор)"], 150)
    tw, th = 160, 92
    AI, CODE = PURPLEBG, "E8F1FF"

    s.ellipse(244, c[0] - 18, 36, 36, fill=WHITE, line=GREEN, lw=3)
    task(s, 292, c[0] - th / 2, tw, th, "Задать вопрос в чате")
    s.path([(280, c[0]), (292, c[0])])
    task(s, 292, c[1] - th / 2, tw, th, "Понять запрос и параметры", fill=AI, line=PURPLE)
    s.path([(372, c[0] + th / 2), (372, c[1] - th / 2)])
    g1 = 520
    s.diamond(g1, c[1], 72, fill=WHITE, line=AMBER, lw=3)
    s.text(g1 - 20, c[1] - 20, 40, 40, "×", 32, AMBER, bold=True, align="c", valign="m")
    s.path([(452, c[1]), (g1 - 36, c[1])])
    task(s, 480, c[0] - th / 2, tw, th, "Ответить на уточнение")
    s.path([(g1 - 10, c[1] - 36), (g1 - 10, c[0] + th / 2)], AMBER)
    s.path([(480, c[0]), (466, c[0]), (466, c[1] - 30), (452, c[1] - 30)], AMBER, dash=True)
    s.text(g1 + 4, c[1] - 74, 200, 24, "не хватает данных", 20, AMBER, bold=True)
    x3 = 610
    task(s, x3, c[1] - th / 2, tw, th, "Выбрать шаблон и данные", fill=AI, line=PURPLE)
    s.path([(g1 + 36, c[1]), (x3, c[1])])
    x4 = 610
    task(s, x4, c[2] - th / 2, tw, th, "Защита запроса: права, лимиты", fill=CODE)
    s.path([(x3 + tw / 2, c[1] + th / 2), (x4 + tw / 2, c[2] - th / 2)])
    x5 = 820
    task(s, x5, c[2] - th / 2, tw, th, "Пробный запуск на срезе", fill=CODE)
    s.path([(x4 + tw, c[2]), (x5, c[2])])
    x6 = 1030
    task(s, x6, c[2] - th / 2, tw, th, "Полный запуск, проверка SRM", fill=CODE)
    s.path([(x5 + tw, c[2]), (x6, c[2])])
    task(s, x6, c[1] - th / 2, tw, th, "Самопроверка по правилам", fill=AI, line=PURPLE)
    s.path([(x6 + tw / 2, c[2] - th / 2), (x6 + tw / 2, c[1] + th / 2)])
    g2 = 1270
    s.diamond(g2, c[1], 72, fill=WHITE, line=AMBER, lw=3)
    s.text(g2 - 20, c[1] - 20, 40, 40, "×", 32, AMBER, bold=True, align="c", valign="m")
    s.path([(x6 + tw, c[1]), (g2 - 36, c[1])])
    s.text(g2 - 60, c[1] - 74, 120, 24, "Решение", 20, TEXT, bold=True, align="c")
    x8 = 1400
    task(s, x8, c[1] - th / 2, tw, th, "Ответ с источником и оговорками", fill=AI, line=PURPLE)
    s.path([(g2 + 36, c[1]), (x8, c[1])])
    s.text(g2 + 38, c[1] - 30, 100, 24, "ответить", 20, GREEN, bold=True)
    task(s, x8, c[2] - th / 2, tw, th, "Запись в базу знаний и журнал", fill=CODE)
    s.path([(x8 + tw / 2, c[1] + th / 2), (x8 + tw / 2, c[2] - th / 2)])
    x9 = 1590
    task(s, x9, c[0] - th / 2, tw, th, "Получить ответ, оценить")
    s.path([(x8 + tw, c[1]), (x9 + tw / 2, c[1]), (x9 + tw / 2, c[0] + th / 2)])
    s.ellipse(1790, c[0] - 24, 48, 48, fill=WHITE, line=RED, lw=6)
    s.path([(x9 + tw, c[0]), (1790, c[0])])
    task(s, 1190, c[3] - th / 2, tw, th, "Разобрать эскалацию", fill=WHITE, line=RED)
    s.path([(g2, c[1] + 36), (g2, c[3] - th / 2)], RED)
    s.text(g2 + 10, c[2] + 52, 150, 24, "эскалировать", 20, RED, bold=True)
    task(s, 1400, c[3] - th / 2, tw + 60, th, "Пополнить шаблоны и правила", fill=WHITE, line=RED)
    s.path([(1350, c[3]), (1400, c[3])], RED)
    s.ellipse(1670, c[3] - 20, 40, 40, fill=WHITE, line=RED, lw=6)
    s.path([(1620, c[3]), (1670, c[3])], RED)

    ly = 860
    for i, (bg, ln, lab) in enumerate([(PURPLEBG, PURPLE, "ИИ: язык и контекст"), (CODE, BLUE, "Код: точный результат"),
                                       (WHITE, RED, "Человек: исключения")]):
        x = 60 + i * 330
        s.rect(x, ly, 40, 30, fill=bg, line=ln, r=6, lw=2.5)
        s.text(x + 52, ly, 270, 30, lab, 20, TEXT, valign="m")
    card(s, 1060, 848, 800, 152)
    s.text(1088, 856, 750, 30, "Что изменилось в процессе", 24, NAVY, bold=True)
    bullets(s, 1088, 892, 750, [
        "убрана очередь для типовых запросов",
        "уточнение и поиск данных — один шаг агента",
        "запись в базу знаний стала частью ответа"], 20, gap=2)
    s.text(60, 912, 960, 84, "Процесс перепроектирован, а не дополнен ИИ. Четыре исхода решения: ответить, уточнить, "
           "эскалировать, отказать.", 22, TEXT)
    source(s, "Полная модель TO-BE из ДЗ 1 (7 этапов, отдельный участник — ИИ-агент) — приложение П4")
    s.notes("Агент ведёт запрос от вопроса до ответа. Аналитик получает только исключения.")


def s_arch(d: Deck) -> None:
    s = d.slide("arch")
    frame(s, "TO-BE", 12, "Архитектура агента: слои ArchiMate")
    BUS, APP, TECH = "FFF6CC", "D9ECFB", "DDF2D8"
    BUSL, APPL, TECHL = "C9A227", "4A90C2", "5BA150"
    x0, w = 60, 1130

    def band(y, h, bg, name):
        s.rect(x0, y, w, h, fill=bg, r=12)
        s.text(x0 + 16, y + 10, 400, 26, name, 20, NAVY, bold=True)

    def el(x, y, ww, hh, txt, bg, ln, bold=False):
        s.rect(x, y, ww, hh, fill=bg, line=ln, r=6, lw=2)
        s.text(x + 8, y, ww - 16, hh, txt, 20, TEXT, bold=bold, align="c", valign="m", lh=1.15)

    band(240, 196, BUS, "Бизнес-слой")
    el(84, 286, 200, 64, "Продакт, руководитель", WHITE, BUSL)
    el(84, 360, 200, 64, "Аналитик (оператор)", WHITE, BUSL)
    el(330, 300, 420, 110, "Процесс: обработка аналитического запроса", "FFE98A", BUSL, bold=True)
    el(800, 286, 366, 64, "Сервис: ответ на вопрос", WHITE, BUSL)
    el(800, 360, 366, 64, "Сервис: эскалация аналитику", WHITE, BUSL)
    s.path([(284, 318), (330, 340)], BUSL)
    s.path([(284, 392), (330, 372)], BUSL)
    s.path([(750, 340), (800, 318)], BUSL)
    s.path([(750, 372), (800, 392)], BUSL)

    band(452, 356, APP, "Слой приложений")
    s.rect(84, 494, 500, 296, fill="BFDDF5", line=APPL, r=8, lw=2.5)
    s.text(100, 502, 470, 28, "ИИ-агент аналитических запросов", 20, NAVY, bold=True)
    for i, f in enumerate(["Понимание запроса", "Выбор шаблона", "Самопроверка по правилам", "Решение и эскалация"]):
        el(100 + (i % 2) * 238, 544 + (i // 2) * 76, 226, 64, f, WHITE, APPL)
    el(100, 700, 464, 74, "Пакет знаний: шаблоны, правила, особенности данных", "EAF4FC", APPL)
    comps = ["AI-шлюз", "Сервис запросов: защита, права", "Семантический слой", "База знаний и поиск", "Аудит и трасса", "Модуль экспериментов"]
    for i, cpt in enumerate(comps):
        el(640 + (i % 2) * 268, 494 + (i // 2) * 100, 256, 86, cpt, WHITE, APPL)
    s.path([(584, 600), (640, 560)], APPL)
    s.path([(584, 640), (640, 640)], APPL)
    s.path([(584, 680), (640, 720)], APPL)
    s.path([(540, 452), (540, 412)], NAVY, 2.5, dash=True)

    band(824, 170, TECH, "Технологический слой")
    for i, t_ in enumerate(["LLM: локальная или облако", "PostgreSQL + pgvector", "Хранилища данных: ClickHouse, файлы", "Kubernetes, Docker"]):
        el(84 + i * 272, 870, 258, 104, t_, WHITE, TECHL)
    s.path([(700, 824), (700, 794)], NAVY, 2.5, dash=True)

    px = 1230
    s.image(A / "tobe_architecture.png", px, 240, 630)
    s.text(px, 692, 630, 56, "Целевая архитектура экосистемы из ВКР: агент использует её слои как инструменты", 20, MUTED)
    card(s, px, 766, 630, 228)
    s.text(px + 24, 780, 580, 30, "Принципы", 24, NAVY, bold=True)
    bullets(s, px + 24, 820, 584, [
        "агент работает с правами автора запроса",
        "весь SQL проходит единую защиту запросов",
        "каждое решение записывается в трассу",
        "модель заменяется настройкой, без кода"], 20, gap=6)
    source(s, "Полная целевая архитектура в ArchiMate — приложение П14; логическая модель данных — приложение П15")
    s.notes("Агент — новый компонент слоя приложений. Он не ходит в данные напрямую, только через сервис запросов.")


def s_pack(d: Deck) -> None:
    s = d.slide("pack")
    frame(s, "РЕЗУЛЬТАТ", 13, "Что уже сделано: пакет знаний агента")
    stats = [("13", "одобренных шаблонов запросов"), ("25", "правил: 8 для SQL, 17 методологических"),
             ("10", "описанных особенностей данных"), ("27", "проверочных запросов с ожидаемым решением")]
    for i, (num, lab) in enumerate(stats):
        x = 60 + i * 455
        card(s, x, 236, 435, 186)
        s.text(x + 28, 242, 380, 98, num, 78, BRIGHT, bold=True)
        s.text(x + 28, 346, 390, 60, lab, 22, TEXT, lh=1.2)
    caps(s, 60, 452, 1800, "Ожидаемые решения агента на 27 проверочных запросах")
    parts = [("Ответить", 15, DEEP), ("Уточнить", 4, BLUE), ("Эскалировать", 4, "6E8FF0"), ("Отказать", 4, "A9BCEF")]
    x = 60
    for name, cnt, col in parts:
        w = 1800 * cnt / 27
        s.rect(x, 492, w - 6, 60, fill=col, r=10)
        s.text(x, 492, w - 6, 60, f"{name} • {cnt}", 22, WHITE if col != "A9BCEF" else NAVY, bold=True, align="c", valign="m")
        x += w
    ex = [("Какой retention седьмого дня за последний месяц?", "Ответить", "есть шаблон; молодые когорты исключаются"),
          ("Какой у нас retention?", "Уточнить", "не указаны день удержания и период"),
          ("Сундуки повышают retention?", "Эскалировать", "причинный вывод при самоотборе игроков"),
          ("Какая средняя длительность сессии?", "Отказать", "в данных нет события конца сессии")]
    rows = [[(q, {"color": NAVY}), (dec, {"color": BLUE, "bold": True}), (why, {"size": 20})] for q, dec, why in ex]
    table(s, 60, 586, [("Пример запроса", 840, "l"), ("Решение", 280, "l"), ("Почему", 680, "l")], rows, row_h=84)
    source(s, "Все 13 шаблонов и 15 эталонных запросов выполняются на демо-данных. Пакет собран на синтетических данных")
    s.notes("Знания и критерии проверки готовы. Сам цикл агента — следующий шаг курса.")


def s_kpi(d: Deck) -> None:
    s = d.slide("kpi")
    frame(s, "РЕЗУЛЬТАТ", 14, "Как докажем эффект: метрики до разработки")
    steps = [
        ("Шаг 1", "База", "текущие значения AS-IS: от 5 рабочих дней, около 60% рутины, менее 10% выводов в базе знаний", False),
        ("Шаг 2", "Цель", "целевые значения TO-BE: часы, менее 20% рутины, более 90% ответов в базе знаний", False),
        ("Шаг 3", "Способ замера", "пилот: один набор запросов проходит по старому и по новому процессу", True),
        ("Шаг 4", "Горизонт", "эффект должен проявиться к финальной демонстрации курса", False),
    ]
    for i, (step, name, txt, main) in enumerate(steps):
        x = 60 + i * 455
        if main:
            s.rect(x, 236, 435, 210, fill=DEEP, r=16)
        else:
            card(s, x, 236, 435, 210)
        caps(s, x + 28, 254, 300, step, "9DB4FF" if main else MUTED)
        s.text(x + 28, 286, 380, 44, name, 32, WHITE if main else NAVY, bold=True)
        s.text(x + 28, 340, 384, 96, txt, 20, "E3EAFF" if main else TEXT, lh=1.25)
        if i < 3:
            s.path([(x + 438, 341), (x + 452, 341)], NAVY, 2.5)
    rows = [
        [("Навык агента", {"color": NAVY, "bold": True}), "точность SQL на голден-сете из 100 пар", "—", ("не ниже 70%", {"color": BLUE, "bold": True})],
        [("Операция", {"color": NAVY, "bold": True}), "точность решения на 27 запросах, доля эскалаций", "—", ("измерить", {"color": MUTED})],
        [("Процесс", {"color": NAVY, "bold": True}), "время до ответа, доля запросов без аналитика", "от 5 раб. дней, 0%", ("часы, измерить", {"color": BLUE, "bold": True})],
        [("Бизнес-метрика", {"color": BLUE, "bold": True}), "доля рутины аналитика, доля ответов в базе знаний", "около 60%, менее 10%",
         ("менее 20%, более 90%", {"color": BLUE, "bold": True})],
    ]
    caps(s, 60, 474, 900, "Метрики живут на четырёх уровнях")
    end = table(s, 60, 508, [("Уровень", 330, "l"), ("Метрика", 750, "l"), ("База", 360, "l"), ("Цель", 360, "l")], rows, row_h=82, highlight=3)
    s.rect(60, end + 22, 1800, 990 - end - 22, fill=LIGHT, line=BLUE, r=16, lw=2)
    s.text(96, end + 22, 1730, 990 - end - 22, [("Гипотеза пилота: ", {"bold": True, "color": BLUE}),
                                               ("агент сокращает время до ответа на типовой запрос с дней до часов при точности не ниже, чем у аналитика", {})],
           24, NAVY, valign="m", lh=1.25)
    source(s, "База — интервью стейкхолдеров GDC (ВКР). Цели ещё не измерены; без базы и способа замера эффект не доказать")
    s.notes("Метрики фиксирую до разработки: база, цель, способ замера и горизонт. Четыре уровня от навыка до бизнес-метрики.")


def s_roadmap(d: Deck) -> None:
    s = d.slide("roadmap")
    frame(s, "РЕЗУЛЬТАТ", 15, "Дорожная карта ИИ-трансформации")
    hz = [
        ("Быстрые победы", "горизонт 1 • в рамках курса", DEEP, [
            "агент аналитических запросов", "экзамен решения на 27 запросах",
            "дашборд работы агента", "сравнение «аналитик» и «агент»"]),
        ("Среднесрочный фундамент", "горизонт 2 • данные и управление", BLUE, [
            "единый реестр событий и сквозной ID", "агент валидации разметки",
            "автофиксация выводов A/B-тестов", "метрики эффекта ИИ в KPI"]),
        ("AI-First модель", "горизонт 3 • сквозные агентные процессы", BLUE, [
            "цепочка «вопрос → эксперимент → решение»", "аналитик — оператор агентов",
            "центр ИИ-компетенций", "дообучение на накопленных кейсах"]),
    ]
    for i, (name, sub, col, items) in enumerate(hz):
        x = 60 + i * 610
        by = cap_card(s, x, 236, 580, 366, name, sub, fill=col)
        bullets(s, x + 28, by, 524, items, 22, TEXT, gap=10)
        if i < 2:
            s.path([(x + 584, 278), (x + 606, 278)], NAVY, 3)
    card(s, 60, 620, 1800, 84)
    caps(s, 84, 648, 260, "Индекс ИИ-зрелости")
    s.text(350, 620, 90, 84, f"{IDX:.0f}", 52, BRIGHT, bold=True, valign="m")
    s.text(434, 620, 230, 84, f"{level(IDX)}, сейчас", 20, TEXT, valign="m")
    s.path([(660, 662), (720, 662)], NAVY, 3)
    s.text(740, 620, 90, 84, f"{IDX_T:.0f}", 52, BLUE, bold=True, valign="m")
    s.text(824, 620, 400, 84, f"{level(IDX_T)}, после горизонтов 1–2, гипотеза", 20, TEXT, valign="m", lh=1.2)
    s.text(1250, 620, 590, 84, [("Собственная разработка: ", {"bold": True, "color": NAVY}),
                                ("уникальные данные и внутренний контур", {})], 20, TEXT, valign="m", lh=1.2)
    s.image(A / "platform_roadmap.png", 150, 716, 1500)
    source(s, "Внизу — дорожная карта экосистемы из ВКР: она задаёт фундамент данных для горизонта 2")
    s.notes("Три горизонта из лекции. Курсовой проект — первый горизонт.")


def s_conclusions(d: Deck) -> None:
    s = d.slide("conclusions")
    frame(s, "РЕЗУЛЬТАТ", 16, "Выводы")
    items = [
        ("ИИ-диагностика", [f"Индекс {IDX:.0f} из 100: уровень {level(IDX)}", "Сильнее всего люди и культура",
                            "Слабее всего модели, внедрение и данные"]),
        ("Выбранный процесс", ["Обработка аналитических запросов", "Зона RUN, поддерживающий процесс",
                               "Высокий эффект, нет критических блокеров"]),
        ("AS-IS", ["От 5 рабочих дней до ответа", "Около 60% времени — подготовка данных",
                   "26 точек автоматизации, 4 Quick Wins"]),
        ("TO-BE", ["Ручных шагов 48 → 9, очередь убрана", "Гибридная модель: агент и человек",
                   "Аналитик становится оператором агента"]),
        ("Задел", ["ДЗ 1: интервью, AS-IS, TO-BE, граф из 36 навыков", "Пакет знаний: 13 шаблонов, 25 правил",
                   "27 проверочных запросов агента"]),
        ("Следующие шаги", ["Цикл агента и его инструменты", "Дашборд работы агента",
                            "Измерение эффекта на одном наборе запросов"]),
    ]
    for i, (title, pts) in enumerate(items):
        x, y = 60 + (i % 3) * 610, 236 + (i // 3) * 384
        last = i == 5
        if last:
            s.rect(x, y, 580, 362, fill=DEEP, r=16)
        else:
            card(s, x, y, 580, 362)
        s.text(x + 32, y + 22, 120, 70, f"{i + 1:02d}", 52, "9DB4FF" if last else BLUE, bold=True)
        s.text(x + 140, y + 30, 420, 56, title, 28, WHITE if last else NAVY, bold=True, valign="m")
        bullets(s, x + 34, y + 122, 512, pts, 23, WHITE if last else TEXT, gap=18, rule="3355D6" if last else LINE)
    s.notes("Итог: компания на уровне AI-Enabled, выбран процесс с быстрым эффектом, задел для агента готов.")


def s_question(d: Deck) -> None:
    s = d.slide("question")
    s.rect(0, 0, 1920, 1080, fill=DEEP)
    s.text(0, 396, 1920, 26, "Q", 20, "9DB4FF", align="c")
    s.text(0, 424, 1920, 26, "ВОПРОС", 20, "9DB4FF", align="c")
    s.text(260, 486, 1400, 0, [("Как сократить время до ответа на продуктовый вопрос ", {}),
                               ("с 5 дней до часов", {"color": "9DB4FF", "bold": True}),
                               (" — без роста штата аналитиков и без потери точности?", {})], 56, WHITE, lh=1.3)
    s.path([(920, 800), (1000, 800)], "9DB4FF", 2, arrow=False)
    s.notes("Главный вопрос проекта. Дальше — ответ: перепроектированный процесс с ИИ-агентом.")


def s_end(d: Deck) -> None:
    s = d.slide("end")
    s.rect(0, 0, 14, 1080, fill="1B2C7A")
    s.image(A / "shape_blue_big.png", 1080, 120, 1100)
    s.image(A / "shape_glass.png", 760, 640, 360)
    s.image(A / "logos.png", 110, 53, 559)
    s.text(110, 122, 700, 28, "Учебный проект • 2026", 20, "4B5873")
    s.text(110, 380, 1000, 0, "Спасибо за внимание", 88, NAVY, bold=True)
    s.text(110, 510, 900, 44, "Готова ответить на вопросы", 32, BLUE)
    s.text(110, 620, 900, 36, "Десятникова Алиса", 26, NAVY)
    s.text(110, 666, 900, 32, "github.com/allisksks/analytical_ecosystem", 24, "4B5873")


def caps(s: Slide, x, y, w, txt, color=MUTED, size=20, align="l") -> None:
    s.text(x, y, w, size + 8, txt.upper(), size, color, bold=True, align=align)


def cap_card(s: Slide, x, y, w, h, title, sub="", fill=BLUE, cap_h=84) -> float:
    """Column card with a solid colour cap; returns the y where the body starts."""
    s.rect(x, y, w, h, fill=WHITE, line=LINE, r=16, lw=1.5)
    s.rect(x, y, w, cap_h, fill=fill, r=16)
    s.rect(x, y + cap_h / 2, w, cap_h / 2, fill=fill)
    if sub:
        s.text(x + 16, y + 12, w - 32, 34, title, 24, WHITE, bold=True, align="c", valign="m")
        s.text(x + 16, y + 48, w - 32, 26, sub.upper(), 20, "D6E2FF", align="c")
    else:
        s.text(x + 16, y, w - 32, cap_h, title, 24, WHITE, bold=True, align="c", valign="m")
    return y + cap_h + 22


def table(s: Slide, x, y, cols, rows, row_h=72, size=22, highlight=None) -> float:
    """Hairline table. cols: (title, width, align). A cell is str or (str, {color, bold, size})."""
    total = sum(c[1] for c in cols)
    cx = x
    for title, w, al in cols:
        s.text(cx + (0 if al == "l" else 0), y, w - 16, 30, title.upper(), 20, MUTED, bold=True, align=al, valign="m")
        cx += w
    y += 36
    s.path([(x, y), (x + total, y)], NAVY, 2, arrow=False)
    for ri, row in enumerate(rows):
        if highlight == ri:
            s.rect(x - 12, y + 3, total + 24, row_h - 6, fill=LIGHT, r=10)
        cx = x
        for (_, w, al), cell in zip(cols, row, strict=True):
            txt, opt = (cell, {}) if isinstance(cell, str) else cell
            s.text(cx, y, w - 16, row_h, txt, opt.get("size", size), opt.get("color", TEXT), bold=opt.get("bold", False),
                   align=al, valign="m", lh=1.18)
            cx += w
        y += row_h
        s.path([(x, y), (x + total, y)], LINE, 1.5, arrow=False)
    return y


def s_redesign(d: Deck) -> None:
    s = d.slide("redesign")
    frame(s, "TO-BE", 0, "Редизайн: от AS-IS к целевой модели")
    card(s, 60, 240, 560, 190)
    caps(s, 92, 258, 300, "AS-IS • как есть сейчас")
    s.text(92, 296, 500, 40, "48 шагов выполняют люди", 28, NAVY, bold=True)
    s.text(92, 344, 500, 64, "очередь, ручной поиск данных, SQL с нуля, вывод остаётся в переписке", 20, TEXT, lh=1.25)
    s.path([(632, 335), (700, 335)], NAVY, 3)
    s.rect(712, 290, 496, 90, fill=BLUE, r=45)
    s.text(712, 290, 496, 90, "РЕДИЗАЙН", 34, WHITE, bold=True, align="c", valign="m")
    s.path([(1220, 335), (1288, 335)], NAVY, 3)
    s.rect(1300, 240, 560, 190, fill=DEEP, r=16)
    caps(s, 1332, 258, 400, "TO-BE • целевое состояние", "9DB4FF")
    s.text(1332, 296, 500, 40, "9 шагов остаются людям", 28, WHITE, bold=True)
    s.text(1332, 344, 500, 64, "аналитик работает с исключениями и пополняет правила", 20, "E3EAFF", lh=1.25)
    caps(s, 60, 462, 1800, "К каждому шагу AS-IS — четыре вопроса, и часть операций исчезает")
    cols = [
        ("Убрать", "лишние шаги и ожидания", BLUE, [
            "ручная регистрация, распределение и очередь", "личный канал в обход очереди", "устный опрос коллег", "SQL с нуля для типовых запросов"]),
        ("Объединить", "слить этапы, сократить передачи", BLUE, [
            "уточнение — один вопрос по всем полям", "ответ и запись в базу знаний", "запуск и проверка результата", "поиск готового ответа до расчёта"]),
        ("Упростить", "поток данных и формы", BLUE, [
            "вопрос в свободной форме вместо ТЗ", "одно определение метрики из семантического слоя", "единый формат ответа: число, источник, оговорки"]),
        ("Автоматизировать", "агенты и скрипты", DEEP, [
            "понимание запроса и выбор шаблона — ИИ", "защита, запуск и проверки — код", "самопроверка по правилам — ИИ", "эскалация с собранным контекстом"]),
    ]
    for i, (title, sub, col, items) in enumerate(cols):
        x = 60 + i * 455
        by = cap_card(s, x, 506, 435, 484, title, sub, fill=col)
        bullets(s, x + 26, by + 6, 383, items, 24, TEXT, gap=22)
    source(s, "Счёт шагов — по моделям AS-IS и TO-BE из ДЗ 1. TO-BE нельзя получить, просто добавив ИИ в старую схему")
    s.notes("Сначала убираю, объединяю и упрощаю шаги, и только потом автоматизирую оставшееся.")


def s_hybrid(d: Deck) -> None:
    s = d.slide("hybrid")
    frame(s, "TO-BE", 0, "Гибридная модель: агент и человек")
    card(s, 60, 236, 860, 150)
    s.text(92, 252, 800, 44, "ИИ-агент", 34, BLUE, bold=True)
    s.text(92, 304, 800, 64, "берёт рутину, сбор данных и первичную обработку запроса", 22, TEXT, lh=1.25)
    s.text(920, 236, 80, 150, "+", 64, MUTED, align="c", valign="m")
    card(s, 1000, 236, 860, 150)
    s.text(1032, 252, 800, 44, "Человек", 34, NAVY, bold=True)
    s.text(1032, 304, 800, 64, "удерживает ответственность и решает сложные случаи", 22, TEXT, lh=1.25)
    cols = [
        ("Рутинное и массовое", "скрипт или ИИ", BLUE, [
            "проверка прав автора запроса", "защита: только SELECT, лимиты", "пробный и полный запуск", "проверка SRM, журнал и трасса"]),
        ("Аналитическое и вероятностное", "гибрид: агент + человек", DEEP, [
            "понимание вопроса, выбор шаблона", "генерация SQL без шаблона", "самопроверка по кодам правил", "ответ с оговорками — оценивает человек"]),
        ("Стратегическое и этическое", "решает человек", BLUE, [
            "причинные выводы", "исследовательские задачи", "спорные определения метрик", "разбор эскалаций, пополнение правил"]),
    ]
    for i, (title, sub, col, items) in enumerate(cols):
        x = 60 + i * 610
        by = cap_card(s, x, 410, 580, 364, title, sub, fill=col)
        bullets(s, x + 28, by, 524, items, 22, TEXT, gap=12)
    s.rect(60, 798, 1800, 194, fill=WHITE, line=BLUE, r=16, lw=2)
    s.text(92, 814, 1740, 34, "Автономность задаёт не сложность задачи, а четыре критерия", 24, NAVY, bold=True)
    crit = [("Неопределённость", "низкая: типовые вопросы, метрики определены"),
            ("Цена ошибки", "умеренная: агент только читает данные"),
            ("Ответственность", "владелец процесса — руководитель аналитики"),
            ("Проверяемость результата", "высокая: эталоны и пробный запуск")]
    for i, (name, val) in enumerate(crit):
        x = 92 + i * 440
        w = chip(s, x, 862, name, LIGHT, NAVY, 20, 38)
        s.text(x, 912, 410, 60, val, 20, TEXT, lh=1.25)
        if i:
            s.path([(x - 22, 862), (x - 22, 972)], LINE, 1.5, arrow=False)
    s.notes("Процесс не полностью человеческий и не полностью автоматический: три класса работы и четыре критерия автономности.")


def s_autonomy(d: Deck) -> None:
    s = d.slide("autonomy")
    frame(s, "TO-BE", 0, "Границы автономности агента")
    cols = [
        ("Может сам", "без участия человека", GREEN, [
            "выполнять SELECT в рамках прав автора запроса", "отвечать по шаблону и по метрикам семантического слоя",
            "задавать уточняющий вопрос", "записывать ответ в базу знаний", "заводить запись об инциденте разметки"]),
        ("Обязан эскалировать", "передаёт аналитику с контекстом", "B7791F", [
            "причинные выводы и вопросы «почему»", "нарушение SRM в эксперименте",
            "задача без шаблона при низкой уверенности", "расхождение источников, которого нет в журнале", "прогнозы и модели"]),
        ("Запрещено", "ни при каких условиях", RED, [
            "любые изменения данных", "выгрузка персональных идентификаторов",
            "заявлять статистическую значимость", "подбирать «похожий» эксперимент или метрику", "отвечать без источника и определения"]),
    ]
    for i, (title, sub, col, items) in enumerate(cols):
        x = 60 + i * 610
        by = cap_card(s, x, 236, 580, 520, title, sub, fill=col)
        bullets(s, x + 28, by + 4, 524, items, 24, TEXT, gap=20)
    s.rect(60, 784, 1800, 206, fill=DEEP, r=16)
    caps(s, 96, 804, 600, "Новая роль аналитика", "9DB4FF")
    s.text(96, 840, 820, 130, "Оператор агента и эксперт по исключениям", 34, WHITE, bold=True, lh=1.2)
    bullets(s, 980, 812, 840, ["разбирает эскалации и оценивает ответы", "пополняет шаблоны, правила и набор проверочных запросов",
                               "отвечает за результат процесса"], 22, WHITE, gap=12, rule="3355D6")
    source(s, "Правила решения проверяются набором из 27 запросов: ответить, уточнить, эскалировать, отказать")
    s.notes("Автономность не максимальная: агент читает данные и отвечает по правилам, всё спорное уходит человеку.")


def s_skills(d: Deck) -> None:
    s = d.slide("skills")
    frame(s, "TO-BE", 0, "Граф навыков агента и паттерны рассуждений")
    areas = [
        (60, 240, 240, "Понимание запроса", "9 навыков", "намерение, параметры, поиск готового ответа, цикл уточнения", BLUE),
        (340, 240, 240, "Подготовка расчёта", "7 навыков", "шаблон или генерация SQL, защита, проба, цикл исправления", BLUE),
        (620, 240, 240, "Расчёт и самопроверка", "7 навыков", "запуск, 4 параллельные проверки, решение об исходе", BLUE),
        (900, 240, 240, "Ответ и знания", "5 навыков", "ответ с оговорками, график, база знаний, трасса", DEEP),
    ]
    for x, y, w, name, cnt, txt, col in areas:
        s.rect(x, y, w, 236, fill=WHITE, line=LINE, r=14, lw=1.5)
        s.rect(x, y, w, 70, fill=col, r=14)
        s.rect(x, y + 35, w, 35, fill=col)
        s.text(x + 12, y, w - 24, 70, name, 21, WHITE, bold=True, align="c", valign="m", lh=1.1)
        s.text(x + 18, y + 82, w - 36, 30, cnt, 22, BLUE, bold=True)
        s.text(x + 18, y + 118, w - 36, 110, txt, 19, TEXT, lh=1.22)
    for i in range(3):
        s.path([(areas[i][0] + 240, 358), (areas[i + 1][0], 358)], NAVY, 2.5)
    low = [(60, 600, 520, "Улучшение контура", "3 навыка", "разбор журнала, черновик шаблона после одобрения аналитика, экзамен"),
           (620, 600, 520, "Взаимодействие с человеком", "5 навыков", "пакет эскалации, маршрут аналитику, отказ с альтернативой, оценка, подвопрос")]
    for x, y, w, name, cnt, txt in low:
        s.rect(x, y, w, 190, fill=LIGHT, line=LINE, r=14, lw=1.5)
        s.text(x + 22, y + 16, w - 44, 32, name, 23, NAVY, bold=True)
        s.text(x + 22, y + 52, w - 44, 30, cnt, 21, BLUE, bold=True)
        s.text(x + 22, y + 88, w - 44, 90, txt, 19, TEXT, lh=1.22)
    s.path([(740, 476), (740, 600)], NAVY, 2.5)
    s.text(752, 516, 140, 50, "эскалировать, отказать", 18, MUTED, lh=1.1)
    s.path([(1020, 476), (1020, 600)], NAVY, 2.5)
    s.text(1032, 530, 110, 26, "оценка", 18, MUTED)
    s.path([(620, 700), (580, 700)], NAVY, 2.5)
    s.path([(320, 600), (320, 520), (460, 520), (460, 476)], RED, 2.5, dash=True)
    s.text(334, 486, 240, 26, "новые шаблоны", 18, RED, bold=True)
    s.path([(880, 790), (880, 840), (40, 840), (40, 330), (60, 330)], RED, 2.5, dash=True)
    s.text(60, 848, 600, 26, "подвопрос заказчика: возврат к пониманию", 18, RED, bold=True)
    s.text(60, 900, 1080, 60, [("36 навыков: ", {"bold": True, "color": NAVY}), ("18 автоматизационных и 18 когнитивных, "
           "4 цикла, у каждого навыка вход, выход и инструмент. Полный граф — приложение П5", {})], 20, TEXT, lh=1.25)

    tx = 1200
    rows = [
        [("Прямой ответ", {"color": NAVY, "bold": True}), ("готовый ответ из базы знаний или метрика слоя: «DAU вчера»", {"size": 20})],
        [("Пошаговая цепочка", {"color": BLUE, "bold": True}), ("запрос по шаблону: параметры → проба → проверки → ответ", {"size": 20})],
        [("Дерево размышлений", {"color": NAVY, "bold": True}), ("шаблона нет: варианты SQL, отбор пробным запуском, откат", {"size": 20})],
        [("Граф размышлений", {"color": NAVY, "bold": True}), ("разложение по срезам с объединением; в пилоте — эскалация", {"size": 20})],
    ]
    end = table(s, tx, 240, [("Паттерн", 270, "l"), ("Когда применяется", 390, "l")], rows, row_h=112, highlight=1)
    s.rect(tx, end + 28, 660, 990 - end - 28, fill=DEEP, r=16)
    caps(s, tx + 28, end + 46, 600, "Основной режим пилота", "9DB4FF")
    s.text(tx + 28, end + 82, 606, 0, "Пошаговая цепочка: решение объяснимо по шагам и целиком записывается в трассу", 24, WHITE, bold=True, lh=1.25)
    source(s, "Граф навыков из ДЗ 1 — проект агента; узлы соотнесены с нодами n8n из семинара")
    s.notes("Шесть областей навыков, 36 навыков. Красным — циклы: подвопрос возвращает к пониманию, разбор ошибок пополняет шаблоны.")


def s_artifacts(d: Deck) -> None:
    s = d.slide("artifacts")
    frame(s, "РЕЗУЛЬТАТ", 0, "Десять артефактов проекта: что готово")
    arts = [
        ('Карточка процесса', 'слайд 05, прил. П6', True, 'паспорт и SIPOC'),
        ('Модель AS-IS', 'слайд 06, прил. П3', True, '9 этапов'),
        ('Проблемы и узкие места', 'слайды 01, 05, прил. П7', True, ''),
        ('Карта точек автоматизации', 'слайд 07', True, '26 точек'),
        ('Модель TO-BE', 'слайды 08, 09, прил. П4', True, '7 этапов'),
        ('Роль человека в контуре', 'слайд 10, прил. П12', True, ''),
        ('Карта данных и интеграций', 'прил. П7, П13–П15', False, 'нет карты интеграций по источникам'),
        ('Граф навыков агента', 'слайд 11, прил. П5', True, '36 навыков'),
        ('Метрики пилота и гипотеза', 'прил. П17', False, 'цели ещё не измерены'),
        ('План внедрения', 'прил. П18', True, ''),
    ]
    for i, (name, where, done, note) in enumerate(arts):
        x, y = 60 + (i % 5) * 364, 236 + (i // 5) * 310
        card(s, x, y, 344, 290, fill=LIGHT if done else WHITE)
        s.text(x + 26, y + 18, 120, 60, f"{i + 1:02d}", 44, BLUE if done else MUTED, bold=True)
        chip(s, x + 190, y + 30, "готово" if done else "частично", BLUE if done else WHITE, WHITE if done else NAVY, 20, 36)
        if not done:
            s.rect(x + 190, y + 30, 128, 36, line=NAVY, r=18, lw=1.5)
        s.text(x + 26, y + 96, 296, 72, name, 26, NAVY, bold=True, lh=1.2)
        s.path([(x + 26, y + 184), (x + 318, y + 184)], LINE, 1.5, arrow=False)
        s.text(x + 26, y + 196, 296, 28, where, 20, BLUE, bold=True)
        if note:
            s.text(x + 26, y + 228, 296, 52, note, 20, MUTED, lh=1.2)
    s.rect(60, 866, 1800, 120, fill=DEEP, r=16)
    s.text(96, 866, 1730, 120, [("Бизнес", {"bold": True}), (" знает, что получит, ", {"color": "D6E2FF"}), ("команда", {"bold": True}),
                                (" — что строит, ", {"color": "D6E2FF"}), ("руководитель", {"bold": True}),
                                (" — как измерять эффект", {"color": "D6E2FF"})], 30, WHITE, align="c", valign="m")
    source(s, "Перечень артефактов — материалы лекции; восемь из десяти готовы, два требуют доработки")
    s.notes("Сверка с перечнем из лекции: восемь артефактов готовы, по двум видно, что доделывать.")


def s_points(d: Deck) -> None:
    s = d.slide("points")
    frame(s, "AS-IS", 0, "Точки автоматизации: 26 операций AS-IS")
    s.image(A / "hw_quadrant.png", 60, 236, 740, 740)
    x0 = 860
    caps(s, x0, 240, 1000, "Решение по каждой операции")
    s.path([(x0, 278), (1860, 278)], NAVY, 2, arrow=False)
    dec = [("Код: правила и интеграции", 11, DEEP), ("ИИ и код", 4, BLUE), ("Гибрид: ИИ и человек", 4, BLUE),
           ("ИИ", 3, BLUE), ("Человек", 2, "6E8FF0"), ("Убрать", 2, "A9BCEF")]
    for i, (name, n, col) in enumerate(dec):
        y = 296 + i * 62
        s.text(x0, y, 340, 50, name, 22, TEXT, valign="m")
        s.rect(x0 + 350, y + 8, 50 * n, 34, fill=col, r=8)
        s.text(x0 + 350 + 50 * n + 14, y, 80, 50, str(n), 26, NAVY, bold=True, valign="m")
    caps(s, x0, 694, 1000, "Quick Wins: высокая ценность, низкая сложность")
    s.path([(x0, 732), (1860, 732)], NAVY, 2, arrow=False)
    qw = [("10", "поиск событий по каталогу вместо Excel-спецификации"), ("13", "подстановка параметров в одобренный шаблон"),
          ("17", "автоматические проверки масштаба и молодых когорт"), ("24", "автозапись каждого ответа в базу знаний")]
    for i, (n, txt) in enumerate(qw):
        y = 744 + i * 56
        s.text(x0, y, 70, 48, n, 26, BLUE, bold=True, valign="m")
        s.text(x0 + 70, y, 930, 48, txt, 22, TEXT, valign="m")
        s.path([(x0, y + 52), (1860, y + 52)], LINE, 1.5, arrow=False)
    source(s, "Реестр из ДЗ 1: для каждой точки — тип шага, основание, эффект, сложность, ценность и риск")
    s.notes("Каждую операцию AS-IS разобрали: оставить человеку, автоматизировать кодом, передать ИИ или убрать. ИИ нужен только там, где правила не работают.")


def s_pipelines(d: Deck) -> None:
    s = d.slide("pipelines")
    frame(s, "ВЫБОР ПРОЦЕССА", 0, "Где возникает наш этап: аналитические пайплайны GDC")
    Q = "Q"
    rows = [
        ("Разметка событий", "5–7 дней + 48 ч", ["Идея фичи", "ТЗ разметки", "Релиз", "Ждём 48+ часов", Q + "Проверка данных", "Исправление"]),
        ("Построение дашборда", "до 3–5 недель", ["Запрос PO", Q + "Метрики и данные", "SQL и витрина", "Дашборд", Q + "Сверка цифр", "Мониторинг"]),
        ("Продуктовое исследование", "3–6 недель", ["Вопрос PO", Q + "Базовые метрики", "Гипотезы", Q + "Срезы и когорты", "Анализ", "Отчёт"]),
        ("A/B-тест", "2–4 месяца", ["Гипотеза", Q + "База и мощность", "Запуск", Q + "Мониторинг и SRM", Q + "Итоги по группам", "Решение"]),
        ("Ad-hoc вопросы руководства и UA", "от 5 рабочих дней", ["Вопрос", Q + "Расчёт метрики", "Решение"]),
    ]
    y0, rh = 240, 128
    for r, (name, dur, steps) in enumerate(rows):
        y = y0 + r * rh
        s.rect(60, y, 250, 108, fill=LIGHT, line=LINE, r=12, lw=1.5)
        s.text(76, y + 8, 222, 62, name, 20, NAVY, bold=True, lh=1.15)
        s.text(76, y + 72, 222, 28, dur, 18, MUTED)
        for i, st in enumerate(steps):
            x = 330 + i * 152
            q = st.startswith(Q)
            s.rect(x, y + 12, 140, 84, fill=DEEP if q else WHITE, line=None if q else LINE, r=10, lw=1.5)
            s.text(x + 6, y + 12, 128, 84, st[1:] if q else st, 18, WHITE if q else TEXT, bold=q, align="c", valign="m", lh=1.1)
            if i < len(steps) - 1:
                s.path([(x + 141, y + 54), (x + 151, y + 54)], NAVY, 2, arrow=False)
    s.rect(60, 888, 44, 30, fill=DEEP, r=6)
    s.text(116, 884, 1100, 38, "запрос к аналитику — наш этап: 9 точек входа в 5 пайплайнах", 22, NAVY, bold=True, valign="m")
    s.text(60, 930, 1180, 60, "Внутри этап везде одинаков: уточнить вопрос → найти данные → посчитать → проверить → ответить",
           20, TEXT, lh=1.25)
    cards = [
        ("Частый", "9 точек", "входа в 5 пайплайнах; через аналитика идут все продуктовые решения, запросов — десятки в неделю (оценка)"),
        ("Повторяемый", "13 шаблонов", "покрывают типовые вопросы: retention, DAU, ARPU, воронки, итоги A/B, ROAS, сверка покупок"),
        ("Автоматизируемый", "15 из 27", "проверочных запросов агент закрывает сам; 11 из 26 операций AS-IS — детерминированный код"),
    ]
    for i, (title, big, txt) in enumerate(cards):
        y = 240 + i * 252
        main = i == 2
        s.rect(1290, y, 570, 234, fill=DEEP if main else LIGHT, line=None if main else LINE, r=16, lw=1.5)
        caps(s, 1318, y + 18, 400, title, "9DB4FF" if main else BLUE)
        s.text(1318, y + 48, 520, 70, big, 52, WHITE if main else BRIGHT, bold=True)
        s.text(1318, y + 124, 520, 100, txt, 20, "E3EAFF" if main else TEXT, lh=1.25)
    source(s, "Пайплайны — BPMN-1…4 из ВКР и интервью стейкхолдеров; подробно — приложения П1 и П2")
    s.notes("Запрос к аналитику — общий шаг всех аналитических пайплайнов. Он частый, одинаковый по структуре и хорошо ложится на шаблоны.")


def s_interview(d: Deck) -> None:
    s = d.slide("interview")
    frame(s, "AS-IS", 0, "Интервью с экспертом: как процесс работает сейчас")
    rows = [
        ["1", "Постановка вопроса", "Заказчик", "Мессенджер", "«Мне нужно решить, раскатывать ли фичу»"],
        ["2", "Регистрация и распределение", "Руководитель аналитики", "Трекер задач", "«Чей проект, кто свободен и знает данные?»"],
        ["3", "Ожидание в очереди", "—", "Трекер задач", "1–3 рабочих дня ожидания"],
        ["4", "Уточнение постановки", "Аналитик, заказчик", "Мессенджер", "«Какой минимальный ответ закроет вопрос?»"],
        ["5", "Поиск похожих расчётов", "Аналитик, коллеги", "Чаты, личные папки", "«Можно ли доверять чужому SQL?»"],
        ["6", "Поиск данных и разметки", "Аналитик", "Excel-спецификация, хранилище", "«Событие приходит? С какой версии?»"],
        ["7", "Подготовка выборки и расчёт", "Аналитик", "SQL, кабинеты, Sheets", "«Исключить молодые когорты? NET или GROSS?»"],
        ["8", "Проверка результата", "Аналитик, руководитель", "SQL, кабинеты", "«Сходится ли выручка с кабинетом?»"],
        ["9", "Оформление ответа", "Аналитик", "Google Sheets", "«Какие оговорки обязательны?»"],
        ["10", "Передача и обсуждение", "Аналитик, заказчик", "Мессенджер", "«Подвопрос — продолжение или новая задача?»"],
        ["11", "Закрытие и сохранение", "Аналитик", "Трекер, личные папки", "«Пригодится ли кому-то? Нет времени»"],
    ]
    fmt = [[(r[0], {"color": BLUE, "bold": True}), (r[1], {"color": NAVY, "bold": True}), r[2], r[3], (r[4], {"size": 20})] for r in rows]
    table(s, 60, 232, [("№", 60, "l"), ("Этап", 400, "l"), ("Роль", 340, "l"), ("Система", 420, "l"),
                       ("Когнитивная логика эксперта", 580, "l")], fmt, row_h=62, size=20)
    source(s, "Полная таблица по промту: 9 колонок, 12 шагов, 8 исключений — файл «Интервью_Обработка аналитических запросов.txt»")
    s.notes("Интервью смоделировано по промту курса. Опора — интервью стейкхолдеров GDC и BPMN-модели из ВКР.")


def s_criteria(d: Deck) -> None:
    s = d.slide("criteria")
    frame(s, "РЕЗУЛЬТАТ", 0, "Соответствие критериям ДЗ 1")
    rows = [
        ["Интервью с экспертом", "цель и метрики; 12 шагов с входом, выходом, системой, метрикой и логикой эксперта; роли, артефакты, 8 исключений, проблемы и ограничения",
         "слайд 05 • «Интервью»"],
        ["AS-IS модель", "9 этапов с метриками в каждом, 10 развилок, 3 цикла; обход очереди, срочные запросы, заказ разметки",
         "слайд 06, прил. П3 • «AS-IS»"],
        ["Точки автоматизации", "26 операций: решение (код, ИИ, гибрид, человек, убрать), основание, эффект, сложность, ценность, риск; 4 Quick Wins",
         "слайд 07 • «Точки автоматизации»"],
        ["TO-BE модель", "редизайн: ручных шагов 48 → 9, очередь и распределение убраны; ИИ-агент — отдельный участник; новая роль аналитика",
         "слайды 08–10, прил. П4 • «TO-BE»"],
        ["Граф навыков ИИ-агента", "36 навыков в 6 областях; вход, выход, инструмент и участие человека; развилки, параллельные проверки, 4 цикла",
         "слайд 11, прил. П5 • «Граф навыков»"],
    ]
    fmt = [[(r[0], {"color": NAVY, "bold": True}), (r[1], {"size": 21}), (r[2], {"color": BLUE, "bold": True, "size": 20})] for r in rows]
    table(s, 60, 236, [("Критерий", 340, "l"), ("Что сделано", 1010, "l"), ("Где смотреть", 450, "l")], fmt, row_h=134, size=22)
    source(s, "В кавычках — тип промта: файл «<тип>_Обработка аналитических запросов.txt» в папке ДЗ 1")
    s.notes("Каждый критерий закрыт отдельным артефактом; в презентации — краткая версия, полные файлы в папке ДЗ.")


def s_pipelines_detail(d: Deck) -> None:
    s = d.slide("pipelines_detail")
    frame(s, "ПРИЛОЖЕНИЯ", 0, "Аналитические пайплайны: где возникает запрос к аналитику")
    rows = [
        ["Разметка событий", "5–7 дней, проверка через 48+ ч", "после релиза: пришли ли события", "«Приходит ли покупка на iOS 1.8.0?»", "tracking_health"],
        ["Построение дашборда", "до 3–5 недель", "выбор метрик и данных; сверка цифр перед публикацией", "«DAU и ARPDAU по платформам»", "dau, iap_arpu, ad_arpu"],
        ["Продуктовое исследование", "3–6 недель", "базовые метрики и срезы для гипотез", "«R7 у когорт после релиза»", "retention_day_n, levels_funnel"],
        ["A/B-тест", "2–4 месяца", "база и мощность до запуска; мониторинг и SRM; итоги", "«Вырос ли R7 в группе B?»", "ab_srm, ab_retention, ab_monetisation"],
        ["Ad-hoc вопросы руководства и UA", "от 5 рабочих дней", "напрямую, без другого процесса", "«Какие источники окупаются на D7?»", "ua_roas, cohort_definition"],
    ]
    fmt = [[(r[0], {"color": NAVY, "bold": True}), r[1], r[2], (r[3], {"size": 20}), (r[4], {"color": BLUE, "size": 20})] for r in rows]
    end = table(s, 60, 236, [("Пайплайн", 330, "l"), ("Длительность AS-IS", 280, "l"), ("Где возникает запрос", 470, "l"),
                             ("Типичный вопрос", 380, "l"), ("Шаблон агента", 340, "l")], fmt, row_h=110, size=21)
    s.rect(60, end + 26, 1800, 990 - end - 26, fill=DEEP, r=16)
    s.text(96, end + 26, 1730, 990 - end - 26, [("Вывод: ", {"bold": True, "color": "9DB4FF"}),
           ("запрос к аналитику — общий знаменатель всех пайплайнов. Ускорив этот этап, ускоряем все пять процессов сразу, а не один", {})],
           24, WHITE, valign="m", lh=1.3)
    source(s, "Длительности — BPMN-1…4 из ВКР (раздел 2.3); шаблоны — пакет знаний агента backend/starter_kit/agent")
    s.notes("Подробная карта пайплайнов: в каждом есть одна или несколько точек, где нужен ответ аналитика.")


def s_request_types(d: Deck) -> None:
    s = d.slide("request_types")
    frame(s, "ПРИЛОЖЕНИЯ", 0, "Типовые запросы: повторяемость и автоматизируемость")
    rows = [
        ["Удержание", "«R7 по когортам за месяц»", "retention_day_n", "детерминированный расчёт", "ответить"],
        ["Активность", "«DAU за две недели»", "dau, sessions_per_user", "детерминированный расчёт", "ответить"],
        ["Монетизация", "«ARPU за первые 7 дней»", "iap_arpu, ad_arpu", "детерминированный расчёт", "ответить"],
        ["Воронки", "«Где отваливаются новички?»", "levels_funnel, tutorial_funnel", "детерминированный расчёт", "ответить"],
        ["Итоги A/B-тестов", "«Вырос ли R7 в группе B?»", "ab_srm, ab_retention", "расчёт и проверка SRM", "ответить или эскалировать"],
        ["Закупка", "«Какие источники окупаются?»", "ua_roas", "детерминированный расчёт", "ответить"],
        ["Качество данных", "«Приходят ли покупки на iOS?»", "tracking_health", "детерминированная сверка", "ответить с оговоркой"],
        ["Неполный вопрос", "«Какой у нас retention?»", "—", "вероятностный: понять и уточнить", "уточнить"],
        ["Причинный вопрос", "«Почему упала выручка?»", "—", "человеческий", "эскалировать"],
    ]
    fmt = [[(r[0], {"color": NAVY, "bold": True}), (r[1], {"size": 20}), (r[2], {"color": BLUE, "size": 20}), r[3], (r[4], {"bold": True})] for r in rows]
    end = table(s, 60, 236, [("Класс запроса", 300, "l"), ("Пример", 440, "l"), ("Шаблон", 380, "l"), ("Тип операции", 380, "l"),
                             ("Исход агента", 300, "l")], fmt, row_h=66, size=21)
    parts = [("Ответить", 15, DEEP), ("Уточнить", 4, BLUE), ("Эскалировать", 4, "6E8FF0"), ("Отказать", 4, "A9BCEF")]
    x = 60
    for name, cnt, col in parts:
        w = 1800 * cnt / 27
        s.rect(x, end + 30, w - 6, 56, fill=col, r=10)
        s.text(x, end + 30, w - 6, 56, f"{name} • {cnt}", 21, WHITE if col != "A9BCEF" else NAVY, bold=True, align="c", valign="m")
        x += w
    source(s, "Распределение — ожидаемые решения агента на 27 проверочных запросах; шаблоны проверены на демо-данных")
    s.notes("Семь классов типовых запросов закрываются шаблонами; неполные и причинные вопросы агент уточняет или передаёт человеку.")


APPENDIX = [
    ("П1", "AS-IS: обработка аналитического запроса (ДЗ 1)", "hw_asis.png",
     "Mermaid sequenceDiagram: 9 этапов, 10 развилок, 3 цикла. Код — docs/course/hw1/02-as-is.mmd"),
    ("П2", "TO-BE: обработка запроса с ИИ-агентом (ДЗ 1)", "hw_tobe.png",
     "Mermaid sequenceDiagram: 7 этапов, отдельный блок AI Agents. Код — docs/course/hw1/04-to-be.mmd"),
    ("П3", "Граф навыков ИИ-агента (ДЗ 1)", "hw_skills.png",
     "Mermaid graph TD: 36 навыков в 6 областях. Код — docs/course/hw1/05-skill-graph.mmd"),
    ("П4", "TO-BE: целевая ИТ-архитектура, ArchiMate 3.1", "app_archimate_tobe.png",
     "Диаграмма 10 из приложений ВКР. Бизнес-слой, слой приложений и технологический слой"),
    ("П5", "Логическая модель данных, ERD", "app_erd.png",
     "Диаграмма 11 из приложений ВКР. Событийная, пользовательская и экспериментальная модели"),
]


def s_app_hw(d: Deck) -> None:
    _appendix_images(d, APPENDIX[:3])


def s_app_vkr(d: Deck) -> None:
    _appendix_images(d, APPENDIX[3:])


def s_appx_start(d: Deck) -> None:
    _appx[0] = True


def _appendix_images(d: Deck, entries) -> None:
    for code, title, fname, cap in entries:
        s = d.slide(f"appendix_{code}")
        frame(s, "ПРИЛОЖЕНИЯ", 0, title)
        src = Image.open(A / fname)
        bw, bh = 1800, 770
        k = min(bw / src.width, bh / src.height)
        w, h = src.width * k, src.height * k
        s.image(A / fname, 60 + (bw - w) / 2, 232 + (bh - h) / 2, w, h)
        source(s, cap)


def main() -> None:
    d = Deck()
    for fn in (s_title, s_structure, s_context, s_goal, s_pipelines, s_priority, s_interview, s_bpmn_asis, s_points,
               s_question, s_redesign, s_bpmn_tobe, s_autonomy, s_skills, s_criteria, s_conclusions, s_end,
               s_appx_start, s_pipelines_detail, s_request_types, s_app_hw, s_sipoc, s_landscape, s_method, s_profile,
               s_heatmap, s_swot, s_hybrid, s_arch, s_app_vkr, s_pack, s_kpi, s_roadmap, s_artifacts):
        fn(d)
    d.save(HERE / "ai-agent-process-and-diagnostics.pptx", HERE / "preview", HERE / "ai-agent-process-and-diagnostics.pdf")
    print(f"слайдов: {len(d.slides)}; индекс: {IDX:.1f} ({level(IDX)}); цель: {IDX_T:.1f} ({level(IDX_T)})")
    for wmsg in d.warnings:
        print("WARN", wmsg)


if __name__ == "__main__":
    main()
