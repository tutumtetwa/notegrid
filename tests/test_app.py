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
