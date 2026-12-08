"""Exports are built in memory and streamed back, so nothing is written to disk or shared between users."""
import unicodedata

from fpdf import FPDF

_PUNCT = {"‘": "'", "’": "'", "“": '"', "”": '"', "–": "-", "—": "-",
          "…": "...", "•": "-", " ": " "}


def _latin1(text):
    """PDF core fonts only cover Latin-1: map smart punctuation, strip accents where needed, drop the rest."""
    text = "".join(_PUNCT.get(c, c) for c in text)
    out = []
    for c in text:
        try:
            c.encode("latin-1")
            out.append(c)
        except UnicodeEncodeError:
            base = unicodedata.normalize("NFKD", c).encode("latin-1", "ignore").decode("latin-1")
            out.append(base)
    return "".join(out)


def _sections(note):
    return [
        ("Summary", note.summary),
        ("Key terms", ", ".join(note.terms) or "-"),
        ("Tone", f"{note.sentiment} ({note.polarity:+.2f})"),
        ("Original text", note.content),
    ]


def to_txt(note):
    parts = [f"{note.title}\n{'=' * len(note.title)}"]
    parts += [f"{h}\n{'-' * len(h)}\n{body}" for h, body in _sections(note)]
    return ("\n\n".join(parts) + "\n").encode("utf-8")


def to_pdf(note):
    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()
    pdf.set_font("Helvetica", "B", 18)
    pdf.multi_cell(0, 9, _latin1(note.title))
    pdf.ln(2)
    for heading, body in _sections(note):
        pdf.set_font("Helvetica", "B", 12)
        pdf.cell(0, 8, heading, new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("Helvetica", "", 11)
        pdf.multi_cell(0, 6, _latin1(body))
        pdf.ln(3)
    return bytes(pdf.output())
