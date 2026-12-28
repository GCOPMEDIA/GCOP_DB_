"""PDF pages with a font that includes Ghanaian letters such as ɔ, ɛ and ŋ."""
from pathlib import Path

import fpdf

HERE = Path(__file__).resolve().parent
LOGO = str(HERE / "logo.png")
fpdf.set_global("FPDF_CACHE_MODE", 1)  # don't write cache files next to the fonts


def printable(text):
    """Emoji and similar can't be drawn by this PDF library."""
    return "".join(c if ord(c) <= 0xFFFF else "?" for c in str(text))


class ChurchPDF(fpdf.FPDF):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.add_font("DejaVu", "", str(HERE / "fonts" / "DejaVuSans.ttf"), uni=True)
        self.add_font("DejaVu", "B", str(HERE / "fonts" / "DejaVuSans-Bold.ttf"), uni=True)

    def cell(self, w, h=0, txt="", *args, **kwargs):
        return super().cell(w, h, printable(txt), *args, **kwargs)

    def multi_cell(self, w, h, txt="", *args, **kwargs):
        return super().multi_cell(w, h, printable(txt), *args, **kwargs)

    def fit(self, text, width):
        """Shorten text with ... so it stays inside a cell of this width."""
        text = printable(text)
        if self.get_string_width(text) <= width - 3:
            return text
        while text and self.get_string_width(text + "...") > width - 3:
            text = text[:-1]
        return text + "..."
