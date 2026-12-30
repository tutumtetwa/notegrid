import os
import time
import zipfile

from docx import Document
from pypdf import PdfReader, apply_configuration
from pypdf.errors import LimitReachedError

ALLOWED = {".txt", ".md", ".pdf", ".docx"}
MAX_PDF_PAGES = 60
MAX_SECONDS = 10  # stop reading a slow file and keep what we have
ENOUGH_CHARS = 50_000  # the app only summarizes this much, so there's no point in reading further

# A 5 MB upload can unpack to gigabytes, and the server has 512 MB. Real notes stay far below these.
MAX_DOCX_UNPACKED = 10 * 1024 * 1024
PDF_LIMITS = {
    "zlib_maximum_output_length": 10_000_000,
    "lzw_maximum_output_length": 10_000_000,
    "run_length_maximum_output_length": 10_000_000,
    "array_based_stream_maximum_output_length": 10_000_000,
    "stream_decoding_work_maximum_length": 40_000_000,
    "stream_parsing_work_maximum_count": 400_000,
}


class ExtractError(ValueError):
    pass


def _collect(pieces):
    """Join pieces of text, stopping once there's enough or it has taken too long."""
    parts, chars, start = [], 0, time.monotonic()
    for text in pieces:
        parts.append(text)
        chars += len(text) + 1
        if chars > ENOUGH_CHARS + 1 or time.monotonic() - start > MAX_SECONDS:
            break
    return "\n".join(parts)


def _pdf_pages(file):
    for page in PdfReader(file).pages[:MAX_PDF_PAGES]:
        try:
            yield page.extract_text() or ""
        except LimitReachedError:  # an extreme page (or a decompression bomb): skip just that page
            yield ""


def _pdf_text(file):
    with apply_configuration(**PDF_LIMITS):
        return _collect(_pdf_pages(file))


def _docx_text(file):
    with zipfile.ZipFile(file) as z:
        if sum(i.file_size for i in z.infolist()) > MAX_DOCX_UNPACKED:
            raise ExtractError("That Word file is too big once unpacked. Paste the text instead.")
    file.seek(0)
    return _collect(p.text for p in Document(file).paragraphs)


def extract_text_from_file(file):
    ext = os.path.splitext((file.filename or "").lower())[1]
    if ext not in ALLOWED:
        raise ExtractError("Upload a .txt, .md, .pdf or .docx file.")
    try:
        if ext == ".pdf":
            return _pdf_text(file)
        if ext == ".docx":
            return _docx_text(file)
        return file.read().decode("utf-8", errors="replace")
    except ExtractError:
        raise
    except Exception as e:  # malformed files raise many different errors
        raise ExtractError(f"Couldn't read that {ext[1:].upper()} file. Is it valid?") from e
