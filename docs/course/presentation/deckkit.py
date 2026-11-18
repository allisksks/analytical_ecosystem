"""Tiny slide kit: one description, two outputs — an editable .pptx (python-pptx) and PNG previews (Pillow).

Coordinates are pixels on a 1920x1080 canvas; 1 px = 0.5 pt = 6350 EMU. Text is Onest, measured with the real
font, so wrapping in the preview matches PowerPoint closely and overflow is reported while building.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml import parse_xml
from pptx.util import Emu, Pt

W, H = 1920, 1080
EMU = 6350
FONT_DIR = Path.home() / "AppData/Local/Microsoft/Windows/Fonts"
FONT_NAME = "Onest"
FONTS = {
    (False, False): str(FONT_DIR / "OnestRegular1602-hint.ttf"),
    (True, False): str(FONT_DIR / "OnestBold1602-hint.ttf"),
    (False, True): str(FONT_DIR / "OnestRegular1602-hint.ttf"),
    (True, True): str(FONT_DIR / "OnestBold1602-hint.ttf"),
}
_cache: dict[tuple[bool, bool, int], ImageFont.FreeTypeFont] = {}
NS = 'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"'


def font(size: int, bold: bool = False, italic: bool = False) -> ImageFont.FreeTypeFont:
    key = (bold, italic, size)
    if key not in _cache:
        _cache[key] = ImageFont.truetype(FONTS[(bold, italic)], size)
    return _cache[key]


def rgb(hex_: str) -> tuple[int, int, int]:
    return tuple(int(hex_[i : i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]


def text_width(s: str, size: int, bold: bool = False, italic: bool = False) -> float:
    return font(size, bold, italic).getlength(s)


class Slide:
    def __init__(self, deck: Deck, name: str) -> None:
        self.deck = deck
        self.name = name
        self.p = deck.prs.slides.add_slide(deck.prs.slide_layouts[6])
        self.im = Image.new("RGB", (W, H), "white")
        self.d = ImageDraw.Draw(self.im)

    # ---- pictures -----------------------------------------------------------------------------------------------
    def image(self, path: Path, x: float, y: float, w: float | None = None, h: float | None = None) -> None:
        src = Image.open(path)
        if w is None:
            w = h * src.width / src.height  # type: ignore[operator]
        if h is None:
            h = w * src.height / src.width
        self.p.shapes.add_picture(str(path), Emu(int(x * EMU)), Emu(int(y * EMU)), Emu(int(w * EMU)), Emu(int(h * EMU)))
        small = src.convert("RGBA").resize((int(w), int(h)), Image.LANCZOS)
        self.im.paste(small, (int(x), int(y)), small)

    # ---- shapes -------------------------------------------------------------------------------------------------
    def _style(self, shp, fill: str | None, line: str | None, lw: float, dash: bool) -> None:
        shp.shadow.inherit = False
        if fill:
            shp.fill.solid()
            shp.fill.fore_color.rgb = RGBColor.from_string(fill)
        else:
            shp.fill.background()
        if line:
            shp.line.color.rgb = RGBColor.from_string(line)
            shp.line.width = Pt(lw * 0.5)
            if dash:
                shp.line._get_or_add_ln().append(parse_xml(f'<a:prstDash {NS} val="dash"/>'))
        else:
            shp.line.fill.background()

    def rect(self, x, y, w, h, fill=None, line=None, r=0, lw=2, dash=False) -> None:
        kind = MSO_SHAPE.ROUNDED_RECTANGLE if r else MSO_SHAPE.RECTANGLE
        shp = self.p.shapes.add_shape(kind, Emu(int(x * EMU)), Emu(int(y * EMU)), Emu(int(w * EMU)), Emu(int(h * EMU)))
        if r:
            shp.adjustments[0] = min(0.5, r / min(w, h))
        self._style(shp, fill, line, lw, dash)
        box = [x, y, x + w, y + h]
        outline = rgb(line) if line and not dash else None
        if r:
            self.d.rounded_rectangle(box, r, fill=rgb(fill) if fill else None, outline=outline, width=max(1, round(lw)))
        else:
            self.d.rectangle(box, fill=rgb(fill) if fill else None, outline=outline, width=max(1, round(lw)))
        if line and dash:
            for a, b in (((x, y), (x + w, y)), ((x + w, y), (x + w, y + h)), ((x + w, y + h), (x, y + h)), ((x, y + h), (x, y))):
                self._dash(a, b, line, lw)

    def ellipse(self, x, y, w, h, fill=None, line=None, lw=2) -> None:
        shp = self.p.shapes.add_shape(MSO_SHAPE.OVAL, Emu(int(x * EMU)), Emu(int(y * EMU)), Emu(int(w * EMU)), Emu(int(h * EMU)))
        self._style(shp, fill, line, lw, False)
        self.d.ellipse([x, y, x + w, y + h], fill=rgb(fill) if fill else None, outline=rgb(line) if line else None, width=max(1, round(lw)))

    def diamond(self, cx, cy, size, fill=None, line=None, lw=2) -> None:
        shp = self.p.shapes.add_shape(
            MSO_SHAPE.DIAMOND, Emu(int((cx - size / 2) * EMU)), Emu(int((cy - size / 2) * EMU)), Emu(int(size * EMU)), Emu(int(size * EMU))
        )
        self._style(shp, fill, line, lw, False)
        pts = [(cx, cy - size / 2), (cx + size / 2, cy), (cx, cy + size / 2), (cx - size / 2, cy)]
        self.d.polygon(pts, fill=rgb(fill) if fill else None, outline=rgb(line) if line else None, width=max(1, round(lw)))

    def poly(self, pts, fill=None, line=None, lw=2, alpha=1.0, dash=False) -> None:
        fb = self.p.shapes.build_freeform(Emu(int(pts[0][0] * EMU)), Emu(int(pts[0][1] * EMU)), scale=1.0)
        fb.add_line_segments([(Emu(int(px * EMU)), Emu(int(py * EMU))) for px, py in pts[1:]], close=True)
        shp = fb.convert_to_shape()
        self._style(shp, fill, line, lw, dash)
        if fill and alpha < 1:
            clr = shp.fill._xPr.find(".//{http://schemas.openxmlformats.org/drawingml/2006/main}srgbClr")
            clr.append(parse_xml(f'<a:alpha {NS} val="{int(alpha * 100000)}"/>'))
        if fill:
            overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            ImageDraw.Draw(overlay).polygon(pts, fill=(*rgb(fill), int(255 * alpha)))
            self.im.paste(overlay, (0, 0), overlay)
            self.d = ImageDraw.Draw(self.im)
        if line:
            closed = [*pts, pts[0]]
            for a, b in zip(closed, closed[1:], strict=False):
                if dash:
                    self._dash(a, b, line, lw)
                else:
                    self.d.line([a, b], fill=rgb(line), width=max(1, round(lw)))

    def _dash(self, a, b, color, lw, on=10, off=7) -> None:
        (x1, y1), (x2, y2) = a, b
        length = ((x2 - x1) ** 2 + (y2 - y1) ** 2) ** 0.5
        if not length:
            return
        ux, uy = (x2 - x1) / length, (y2 - y1) / length
        t = 0.0
        while t < length:
            e = min(t + on, length)
            self.d.line([(x1 + ux * t, y1 + uy * t), (x1 + ux * e, y1 + uy * e)], fill=rgb(color), width=max(1, round(lw)))
            t += on + off

    def path(self, pts, color="1B2A4A", lw=2.5, arrow=True, dash=False) -> None:
        """Polyline through pts; an arrow head on the last segment."""
        for i, (a, b) in enumerate(zip(pts, pts[1:], strict=False)):
            last = i == len(pts) - 2
            con = self.p.shapes.add_connector(
                MSO_CONNECTOR.STRAIGHT, Emu(int(a[0] * EMU)), Emu(int(a[1] * EMU)), Emu(int(b[0] * EMU)), Emu(int(b[1] * EMU))
            )
            con.line.color.rgb = RGBColor.from_string(color)
            con.line.width = Pt(lw * 0.5)
            ln = con.line._get_or_add_ln()
            if dash:
                ln.append(parse_xml(f'<a:prstDash {NS} val="dash"/>'))
            if arrow and last:
                ln.append(parse_xml(f'<a:tailEnd {NS} type="triangle" w="med" len="med"/>'))
            if dash:
                self._dash(a, b, color, lw)
            else:
                self.d.line([a, b], fill=rgb(color), width=max(1, round(lw)))
            if arrow and last:
                length = ((b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2) ** 0.5 or 1
                ux, uy = (b[0] - a[0]) / length, (b[1] - a[1]) / length
                s = 5 + lw * 2.2
                base = (b[0] - ux * s * 1.6, b[1] - uy * s * 1.6)
                self.d.polygon([b, (base[0] - uy * s * 0.7, base[1] + ux * s * 0.7), (base[0] + uy * s * 0.7, base[1] - ux * s * 0.7)], fill=rgb(color))

    # ---- text ---------------------------------------------------------------------------------------------------
    def text(self, x, y, w, h, content, size=24, color="1B2A4A", bold=False, italic=False, align="l", valign="t", lh=1.25) -> float:
        """content: str or list of runs (text, {bold, color, italic}); "\\n" starts a paragraph. Returns text height."""
        runs = [(content, {})] if isinstance(content, str) else content
        paragraphs: list[list[tuple[str, dict]]] = [[]]
        for txt, opt in runs:
            parts = txt.split("\n")
            for i, part in enumerate(parts):
                if i:
                    paragraphs.append([])
                if part:
                    paragraphs[-1].append((part, opt))

        def fnt(opt):
            return font(size, opt.get("bold", bold), opt.get("italic", italic))

        line_h = size * lh
        lines: list[list[tuple[str, dict]]] = []
        for para in paragraphs:
            cur: list[tuple[str, dict]] = []
            cur_w = 0.0
            for txt, opt in para:
                f = fnt(opt)
                for token in _tokens(txt):
                    tw = f.getlength(token)
                    if cur and cur_w + f.getlength(token.rstrip()) > w and token.strip():
                        lines.append(cur)
                        cur, cur_w = [], 0.0
                        token = token.lstrip()
                        tw = f.getlength(token)
                    cur.append((token, opt))
                    cur_w += tw
            lines.append(cur)
        total = len(lines) * line_h
        if h and total > h + 1:
            self.deck.warn(f"{self.name}: текст не помещается ({total:.0f} > {h}): {''.join(t for t, _ in lines[0])[:50]}")
        def line_w(ln):
            if not ln:
                return 0.0
            body = sum(fnt(o).getlength(t) for t, o in ln[:-1])
            return body + fnt(ln[-1][1]).getlength(ln[-1][0].rstrip())

        widest = max((line_w(ln) for ln in lines), default=0)
        if widest > w + 2:
            self.deck.warn(f"{self.name}: слово шире блока ({widest:.0f} > {w}): {''.join(t for t, _ in lines[0])[:50]}")
        top = y + {"t": 0, "m": (h - total) / 2, "b": h - total}[valign] if h else y
        for i, ln in enumerate(lines):
            lw_ = line_w(ln)
            cx = x + {"l": 0, "c": (w - lw_) / 2, "r": w - lw_}[align]
            for txt, opt in ln:
                f = fnt(opt)
                self.d.text((cx, top + i * line_h + (line_h - size) / 2 - size * 0.08), txt, font=f, fill=rgb(opt.get("color", color)))
                cx += f.getlength(txt)

        box = self.p.shapes.add_textbox(Emu(int(x * EMU)), Emu(int(y * EMU)), Emu(int(w * EMU)), Emu(int((h or total) * EMU)))
        tf = box.text_frame
        tf.word_wrap = True
        tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
        tf.vertical_anchor = {"t": MSO_ANCHOR.TOP, "m": MSO_ANCHOR.MIDDLE, "b": MSO_ANCHOR.BOTTOM}[valign]
        for i, para in enumerate(paragraphs):
            p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            p.alignment = {"l": PP_ALIGN.LEFT, "c": PP_ALIGN.CENTER, "r": PP_ALIGN.RIGHT}[align]
            p.line_spacing = Pt(line_h * 0.5)
            for txt, opt in para or [("", {})]:
                r = p.add_run()
                r.text = txt
                r.font.name = FONT_NAME
                r.font.size = Pt(size * 0.5)
                r.font.bold = opt.get("bold", bold)
                r.font.italic = opt.get("italic", italic)
                r.font.color.rgb = RGBColor.from_string(opt.get("color", color))
        return total

    def notes(self, text: str) -> None:
        self.p.notes_slide.notes_text_frame.text = text


def _tokens(s: str) -> list[str]:
    out, cur = [], ""
    for ch in s:
        cur += ch
        if ch == " ":
            out.append(cur)
            cur = ""
    if cur:
        out.append(cur)
    return out


class Deck:
    def __init__(self) -> None:
        self.prs = Presentation()
        self.prs.slide_width = Emu(W * EMU)
        self.prs.slide_height = Emu(H * EMU)
        self.slides: list[Slide] = []
        self.warnings: list[str] = []

    def warn(self, msg: str) -> None:
        self.warnings.append(msg)

    def slide(self, name: str) -> Slide:
        s = Slide(self, name)
        self.slides.append(s)
        return s

    def save(self, pptx: Path, preview_dir: Path, pdf: Path) -> None:
        self.prs.save(str(pptx))
        preview_dir.mkdir(parents=True, exist_ok=True)
        for i, s in enumerate(self.slides, 1):
            s.im.save(preview_dir / f"slide-{i:02d}.png")
        ims = [s.im for s in self.slides]
        ims[0].save(pdf, save_all=True, append_images=ims[1:], resolution=144)
