import io
from unittest import mock

from conftest import LECTURE


def summarize(client, text=LECTURE, **extra):
    return client.post("/", data={"text": text, "length": "medium", **extra})


def note_url(resp):
    assert resp.status_code == 302, resp.data[:300]
    return resp.headers["Location"]


def test_summarize_shows_result_and_lists_it(client):
    url = note_url(summarize(client))
    page = client.get(url).get_data(as_text=True)
    assert "Key sentences (TextRank)" in page and "Key terms" in page and "Your recent notes" in page


def test_long_notes_work(client):
    """Regression: the text used to live in the session cookie, which browsers drop over ~4 KB."""
    big = (LECTURE + "\n") * 12
    assert len(big) > 8_000
    page = client.get(note_url(summarize(client, big))).get_data(as_text=True)
    assert "Key sentences (TextRank)" in page
    cookie = client.get_cookie("session")
    assert cookie is not None and len(cookie.value) < 300


def test_notes_are_private_to_their_browser(client, other):
    url = note_url(summarize(client))
    for path in (url, url + ".pdf", url + ".txt"):
        assert other.get(path).status_code == 404
    assert other.post(url + "/audio").status_code == 404
    assert other.post(url + "/delete").status_code == 404
    assert client.get(url).status_code == 200


def test_unknown_note_is_404_page(client):
    r = client.get("/n/" + "0" * 32)
    assert r.status_code == 404 and "isn't here" in r.get_data(as_text=True)


def test_empty_input_shows_message(client):
    r = client.post("/", data={"text": "   "}, follow_redirects=True)
    assert "Paste some text or upload a file first." in r.get_data(as_text=True)


def test_upload_txt_with_uppercase_extension(client):
    data = {"text": "", "length": "short", "file": (io.BytesIO(LECTURE.encode()), "NOTES.TXT")}
    r = client.post("/", data=data, content_type="multipart/form-data")
    assert client.get(note_url(r)).status_code == 200


def test_upload_rejects_other_types_and_broken_pdfs(client):
    r = client.post("/", data={"file": (io.BytesIO(b"MZ..."), "virus.exe")}, content_type="multipart/form-data", follow_redirects=True)
    assert "Upload a .txt, .md, .pdf or .docx file." in r.get_data(as_text=True)
    r = client.post("/", data={"file": (io.BytesIO(b"not a pdf"), "x.pdf")}, content_type="multipart/form-data", follow_redirects=True)
    assert "Couldn&#39;t read that PDF file" in r.get_data(as_text=True)


def test_exports_handle_unicode(client):
    text = LECTURE + "\nCurly “quotes” — dashes… and émojis 🌱 and 中文 shouldn’t crash the export."
    url = note_url(summarize(client, text))
    pdf = client.get(url + ".pdf")
    assert pdf.status_code == 200 and pdf.data.startswith(b"%PDF") and pdf.mimetype == "application/pdf"
    txt = client.get(url + ".txt")
    assert "🌱" in txt.get_data(as_text=True) and "attachment" in txt.headers["Content-Disposition"]


def test_audio_returns_mp3(client):
    url = note_url(summarize(client))
    with mock.patch("utils.tts.synthesize", return_value=b"ID3fake") as synth:
        r = client.post(url + "/audio")
    assert r.status_code == 200 and r.mimetype == "audio/mpeg" and r.data == b"ID3fake"
    synth.assert_called_once()


def test_audio_failure_is_a_clean_error(client):
    url = note_url(summarize(client))
    with mock.patch("utils.tts.synthesize", side_effect=RuntimeError("google down")):
        r = client.post(url + "/audio")
    assert r.status_code == 502 and "google" not in r.get_data(as_text=True)


def test_delete(client):
    url = note_url(summarize(client))
    client.post(url + "/delete")
    assert client.get(url).status_code == 404


def test_rate_limit(app, client):
    app.config["TEST_RATE_LIMIT"] = True
    try:
        codes = [summarize(client).headers.get("Location", "") for _ in range(16)]
        assert codes[-1] == "/" and all(c.startswith("/n/") for c in codes[:15])
    finally:
        app.config["TEST_RATE_LIMIT"] = False


def test_launch_basics(client):
    assert "Disallow: /n/" in client.get("/robots.txt").get_data(as_text=True)
    assert "/privacy" in client.get("/sitemap.xml").get_data(as_text=True)
    assert client.get("/privacy").status_code == 200
    home = client.get("/")
    for needle in ('name="description"', 'og:image', 'rel="canonical"', "twitter:card"):
        assert needle in home.get_data(as_text=True)
    assert "script-src 'self'" in home.headers["Content-Security-Policy"]
    assert home.headers["X-Frame-Options"] == "DENY"


def test_startup_survives_two_workers_creating_tables_at_once(app):
    """Regression: on Render two gunicorn workers raced to CREATE TABLE and one crashed the server."""
    import app as notegrid
    from sqlalchemy.exc import OperationalError
    real = notegrid.db.create_all
    calls = []

    def racy():
        calls.append(1)
        if len(calls) == 1:  # the other worker won the race
            raise OperationalError("CREATE TABLE notes", {}, Exception("table notes already exists"))
        return real()

    notegrid.db.create_all = racy
    try:
        notegrid.init_db()  # must not raise
    finally:
        notegrid.db.create_all = real
    assert len(calls) == 2


def test_workers_share_one_secret_key(tmp_path, monkeypatch):
    """Regression: each gunicorn worker made its own random key, so cookies failed on the other worker."""
    import app as notegrid
    monkeypatch.delenv("FLASK_SECRET_KEY", raising=False)
    path = str(tmp_path / "db" / ".secret_key")
    first, second = notegrid.load_secret_key(path), notegrid.load_secret_key(path)
    assert first == second and len(first) == 64
    monkeypatch.setenv("FLASK_SECRET_KEY", "from-env")
    assert notegrid.load_secret_key(path) == "from-env"


def test_rate_limit_ignores_spoofed_forwarded_header(app, client, monkeypatch):
    """X-Forwarded-For is written by the client, so changing it must not reset the count."""
    app.config["TEST_RATE_LIMIT"] = True
    import app as notegrid
    notegrid._hits.clear()
    try:
        ends = [client.post("/", data={"text": LECTURE}, headers={"X-Forwarded-For": f"10.0.0.{i}"}).headers["Location"] for i in range(16)]
        assert ends[-1] == "/" and all(e.startswith("/n/") for e in ends[:15])
        # On Render, Cloudflare names the real visitor: a different visitor has their own count
        monkeypatch.setenv("RENDER", "true")
        r = client.post("/", data={"text": LECTURE}, headers={"CF-Connecting-IP": "203.0.113.9"})
        assert r.headers["Location"].startswith("/n/")
    finally:
        app.config["TEST_RATE_LIMIT"] = False
        notegrid._hits.clear()


def test_cross_site_form_cannot_replace_the_session(client):
    r = client.post("/", data={"text": LECTURE}, headers={"Sec-Fetch-Site": "cross-site"})
    assert r.status_code == 403 and "Set-Cookie" not in r.headers
    assert client.post("/", data={"text": LECTURE}, headers={"Sec-Fetch-Site": "same-origin"}).status_code == 302


def test_expired_notes_are_gone_even_before_cleanup(app, client):
    import app as notegrid
    from datetime import timedelta
    url = note_url(summarize(client))
    with app.app_context():
        notegrid.Note.query.update({"created_at": notegrid._now() - timedelta(days=8)})
        notegrid.db.session.commit()
    assert client.get(url).status_code == 404
    assert "Your recent notes" not in client.get("/").get_data(as_text=True)


def _docx(filler=b""):
    from docx import Document
    from zipfile import ZIP_DEFLATED, ZipFile
    buf = io.BytesIO()
    doc = Document()
    doc.add_paragraph(LECTURE)
    doc.save(buf)
    with ZipFile(buf, "a", ZIP_DEFLATED) as z:
        z.writestr("word/media/filler.bin", filler)
    return buf.getvalue()


def test_word_file_that_unpacks_too_big_is_rejected(client):
    def upload(data):
        return client.post("/", data={"file": (io.BytesIO(data), "x.docx")}, content_type="multipart/form-data")
    assert upload(_docx()).headers["Location"].startswith("/n/")
    bomb = _docx(b"0" * (16 * 1024 * 1024))
    assert len(bomb) < 100_000
    assert upload(bomb).headers["Location"] == "/"
    assert "too big once unpacked" in client.get("/").get_data(as_text=True)


def _pdf(*pages):
    """A small PDF whose pages have the given (compressed) content streams."""
    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
    w = PdfWriter()
    font = DictionaryObject({NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"),
                             NameObject("/BaseFont"): NameObject("/Helvetica")})
    for content in pages:
        page = w.add_blank_page(612, 792)
        page[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})})
        stream = DecodedStreamObject()
        stream.set_data(content)
        page[NameObject("/Contents")] = w._add_object(stream.flate_encode())
    out = io.BytesIO()
    w.write(out)
    return out.getvalue()


def test_pdf_page_that_unpacks_too_big_is_skipped():
    from utils.extract import extract_text_from_file
    bomb = b"BT /F1 12 Tf (boom) Tj ET\n" * 600_000
    f = io.BytesIO(_pdf(bomb, b"BT /F1 12 Tf 50 700 Td (Hello notes) Tj ET"))
    f.filename = "x.pdf"
    text = extract_text_from_file(f)
    assert "Hello notes" in text and "boom" not in text


def test_privacy_page_names_hugging_face_only_when_used(client, monkeypatch):
    assert "Hugging Face" not in client.get("/privacy").get_data(as_text=True)
    monkeypatch.setenv("HF_TOKEN", "x")
    assert "Hugging Face" in client.get("/privacy").get_data(as_text=True)
