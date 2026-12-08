import os

from docx import Document
from pypdf import PdfReader

ALLOWED = {".txt", ".md", ".pdf", ".docx"}
MAX_PDF_PAGES = 60


class ExtractError(ValueError):
    pass


def extract_text_from_file(file):
    ext = os.path.splitext((file.filename or "").lower())[1]
    if ext not in ALLOWED:
        raise ExtractError("Upload a .txt, .md, .pdf or .docx file.")
    try:
        if ext == ".pdf":
            reader = PdfReader(file)
            return "\n".join((p.extract_text() or "") for p in reader.pages[:MAX_PDF_PAGES])
        if ext == ".docx":
            return "\n".join(p.text for p in Document(file).paragraphs)
        return file.read().decode("utf-8", errors="replace")
    except Exception as e:  # malformed files raise many different errors
        raise ExtractError(f"Couldn't read that {ext[1:].upper()} file. Is it valid?") from e
