"""Turn a table into a CSV or PDF file."""

import csv
import re
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

from fpdf import FPDF
from fpdf.enums import XPos, YPos
from fpdf.fonts import FontFace, TTFFont

from app.core.errors import ApiError
from app.reports.tables import Column, Row, Table

FONTS = Path(__file__).parent / "fonts"
MAX_CSV_ROWS = 500_000
MAX_PDF_ROWS = 5_000
# A program or person can be named so that a spreadsheet would run the name as a formula.
_FORMULA = re.compile(r"^\s*[=+\-@\t\r]")


def too_many(limit: int) -> ApiError:
    return ApiError(422, "too_many_rows", f"This report has more than {limit} rows.")


def _csv_value(column: Column, value: Any) -> str:
    if value is None:
        return ""
    match column.kind:
        case "duration":
            return f"{value / 3600:.4f}"
        case "share":
            return f"{value * 100:.1f}"
        case "count":
            return str(value)
        case "day":
            return str(value.isoformat())
        case "moment":
            return str(value.strftime("%Y-%m-%d %H:%M"))
        case "clock":
            return str(value.strftime("%H:%M"))
    text = str(value)
    return f"'{text}" if _FORMULA.match(text) else text


def _csv_title(column: Column) -> str:
    unit = {"duration": " (hours)", "share": " (%)"}.get(column.kind, "")
    return column.title + unit


async def write_csv(table: Table, path: Path, _: str) -> int:
    count = 0
    # The mark at the beginning tells Excel that this is UTF-8.
    with path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.writer(file)
        writer.writerow([_csv_title(c) for c in table.columns])
        async for row in table.rows:
            count += 1
            if count > MAX_CSV_ROWS:
                raise too_many(MAX_CSV_ROWS)
            writer.writerow(
                [_csv_value(c, value) for c, value in zip(table.columns, row, strict=True)]
            )
    return count


def _pdf_value(column: Column, value: Any) -> str:
    if value is None:
        return ""
    match column.kind:
        case "duration":
            minutes = round(value / 60)
            return f"{minutes // 60}:{minutes % 60:02}"
        case "share":
            return f"{value:.0%}"
        case "day":
            return f"{value:%Y-%m-%d}"
        case "moment":
            return f"{value:%Y-%m-%d %H:%M}"
        case "clock":
            return f"{value:%H:%M}"
    # A name without spaces must not push the table off the page.
    text = " ".join(str(value).split())
    return text if len(text) <= 80 else f"{text[:79]}…"


_NUMBERS = ("count", "duration", "share")


class _Pdf(FPDF):
    def __init__(self, title: str, subtitle: str) -> None:
        super().__init__(orientation="landscape", format="A4")
        self.heading = subtitle
        self.set_title(title)
        self.set_creator("WorkPulse AI")
        self.add_font("Noto", "", FONTS / "NotoSans-Regular.ttf")
        self.add_font("Noto", "B", FONTS / "NotoSans-Bold.ttf")
        scripts = []
        for path in sorted(FONTS.glob("NotoSans?*-Regular.ttf")):
            if path.stem != "NotoSans-Regular":
                scripts.append(path.stem.removesuffix("-Regular"))
                self.add_font(scripts[-1], "", path)
        self.set_fallback_fonts(scripts, exact_match=False)
        self.set_text_shaping(True)
        self.known = {
            code for font in self.fonts.values() if isinstance(font, TTFFont) for code in font.cmap
        }
        self.set_margins(12, 12)
        self.set_auto_page_break(True, 16)

    def printable(self, text: str) -> str:
        """Show a question mark for a character that no font has, instead of nothing."""
        return "".join(c if ord(c) in self.known else "?" for c in text)

    def write_line(self, text: str, height: float) -> None:
        self.multi_cell(0, height, self.printable(text), new_x=XPos.LMARGIN, new_y=YPos.NEXT)

    def footer(self) -> None:
        self.set_y(-12)
        self.set_font("Noto", size=7.5)
        self.set_text_color(90)
        self.cell(0, 5, self.printable(self.heading))
        self.set_x(self.l_margin)
        self.cell(0, 5, f"Page {self.page_no()}/{{nb}}", align="R")


async def write_pdf(table: Table, path: Path, subtitle: str) -> int:
    rows: list[Row] = []
    async for row in table.rows:
        if len(rows) == MAX_PDF_ROWS:
            raise too_many(MAX_PDF_ROWS)
        rows.append(row)
    pdf = _Pdf(table.title, subtitle)
    pdf.add_page()
    pdf.set_font("Noto", "B", 16)
    pdf.write_line(table.title, 9)
    pdf.set_font("Noto", size=9)
    pdf.write_line(subtitle, 5)
    pdf.set_text_color(90)
    for note in table.notes:
        pdf.write_line(note, 4.6)
    if any(c.kind == "duration" for c in table.columns):
        pdf.write_line("Durations are in hours and minutes.", 4.6)
    pdf.set_text_color(20)
    pdf.ln(3)
    if not rows:
        pdf.write_line("There is nothing to show for this selection.", 6)
    else:
        pdf.set_font("Noto", size=8)
        pdf.set_draw_color(205)
        with pdf.table(
            col_widths=[c.width for c in table.columns],
            text_align=["RIGHT" if c.kind in _NUMBERS else "LEFT" for c in table.columns],
            borders_layout="HORIZONTAL_LINES",
            line_height=4.6,
            padding=(0.8, 1.2),
            headings_style=FontFace(emphasis="BOLD", fill_color=(240, 243, 247)),
        ) as grid:
            grid.row([c.title for c in table.columns])
            for row in rows:
                grid.row(
                    [
                        pdf.printable(_pdf_value(c, value))
                        for c, value in zip(table.columns, row, strict=True)
                    ]
                )
    pdf.output(str(path))
    return len(rows)


type Writer = Callable[[Table, Path, str], Awaitable[int]]
WRITERS: dict[str, tuple[Writer, str]] = {
    "csv": (write_csv, "text/csv; charset=utf-8"),
    "pdf": (write_pdf, "application/pdf"),
}
