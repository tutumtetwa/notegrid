import json
import os
import re
import secrets
import time
from collections import defaultdict, deque
from datetime import timedelta

from dotenv import load_dotenv
from flask import (Flask, abort, flash, redirect, render_template, request, send_file, session,
                   url_for)
from io import BytesIO

from sqlalchemy.exc import OperationalError

from models.note_model import Note, _now, db
from utils.export import to_pdf, to_txt
from utils.extract import ExtractError, extract_text_from_file
from utils.sentiment import analyze_sentiment
from utils.summarize import generate_summary
from utils import tts

load_dotenv()

MAX_TEXT = 50_000
RETENTION = timedelta(days=7)
RECENT = 8

app = Flask(__name__)


def load_secret_key(path):
    """FLASK_SECRET_KEY if set; otherwise one random key shared by every worker through a file.

    A per-process random key breaks with several gunicorn workers: a cookie signed by one worker is
    rejected by the next, so people see their own notes as "not found" about half the time.
    O_EXCL makes exactly one worker create the file; the others read it.
    """
    if os.getenv("FLASK_SECRET_KEY"):
        return os.getenv("FLASK_SECRET_KEY")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(secrets.token_hex(32))
    except FileExistsError:
        pass
    for _ in range(50):  # the creating worker may still be writing
        key = open(path).read().strip()
        if len(key) == 64:
            return key
        time.sleep(0.05)
    raise RuntimeError("could not read the shared secret key")


app.secret_key = load_secret_key(os.path.join(os.path.dirname(os.path.abspath(__file__)), "database", ".secret_key"))
app.config.update(
    MAX_CONTENT_LENGTH=5 * 1024 * 1024,
    SESSION_COOKIE_SAMESITE="Lax",  # cross-site form posts (CSRF) don't carry the cookie
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SECURE=bool(os.getenv("RENDER")),
    PERMANENT_SESSION_LIFETIME=RETENTION,
    SQLALCHEMY_DATABASE_URI=os.getenv("DATABASE_URL")
    or "sqlite:///" + os.path.join(os.path.dirname(os.path.abspath(__file__)), "database", "notegrid.db"),
    SQLALCHEMY_TRACK_MODIFICATIONS=False,
)
os.makedirs(os.path.join(os.path.dirname(os.path.abspath(__file__)), "database"), exist_ok=True)
db.init_app(app)


def init_db():
    """Create tables at startup (under gunicorn too, not only `python app.py`).

    Gunicorn boots several workers at the same moment. Each one checks that the table is missing,
    then the slower one's CREATE TABLE fails with "already exists". That's harmless, so retry once:
    the second create_all sees the table and does nothing.
    """
    with app.app_context():
        try:
            db.create_all()
        except OperationalError as e:
            if "already exists" not in str(e):
                raise
            db.session.rollback()
            db.create_all()


init_db()


# ---------- helpers ----------
def owner_id():
    if "owner" not in session:
        session["owner"] = secrets.token_hex(16)
        session.permanent = True
    return session["owner"]


def my_note(note_id):
    note = db.session.get(Note, note_id)
    if not note or note.owner != session.get("owner") or note.created_at < _now() - RETENTION:
        abort(404)  # same answer for "doesn't exist", "not yours" and "expired"
    return note


def recent_notes():
    if "owner" not in session:
        return []
    return (Note.query.filter(Note.owner == session["owner"], Note.created_at >= _now() - RETENTION)
            .order_by(Note.created_at.desc()).limit(RECENT).all())


_hits = defaultdict(deque)


def client_ip():
    """The visitor's address. X-Forwarded-For can be written by the visitor, so it is never used.

    Render's traffic comes through Cloudflare, which always sets CF-Connecting-IP itself.
    """
    if os.getenv("RENDER"):
        return request.headers.get("CF-Connecting-IP") or request.remote_addr or "?"
    return request.remote_addr or "?"


def rate_limited(bucket, limit, window=60.0):
    if app.config.get("TESTING") and not app.config.get("TEST_RATE_LIMIT"):
        return False
    now, q = time.monotonic(), _hits[(bucket, client_ip())]
    while q and now - q[0] > window:
        q.popleft()
    if len(q) >= limit:
        return True
    q.append(now)
    if len(_hits) > 10_000:
        _hits.clear()
    return False


def make_title(text):
    first = next((ln.strip() for ln in text.splitlines() if ln.strip()), "Untitled note")
    first = re.sub(r"^#+\s*", "", first)
    return first if len(first) <= 70 else first[:67].rstrip() + "..."


def purge_old():
    Note.query.filter(Note.created_at < _now() - RETENTION).delete()


@app.before_request
def block_cross_site_posts():
    """A form on another site can't read a visitor's notes (the cookie is SameSite=Lax), but the answer would set
    a new session cookie over theirs and they'd lose their notes. Browsers label such requests themselves."""
    if request.method == "POST" and request.headers.get("Sec-Fetch-Site") == "cross-site":
        abort(403)


@app.after_request
def security_headers(resp):
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["X-Frame-Options"] = "DENY"
    resp.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    resp.headers["Content-Security-Policy"] = (
        "default-src 'self'; img-src 'self' data:; media-src 'self' blob:; style-src 'self'; "
        "script-src 'self'; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'"
    )
    return resp


# ---------- pages ----------
@app.get("/")
def index():
    return render_template("index.html", note=None, recent=recent_notes(), draft="")


@app.post("/")
def analyze():
    if rate_limited("analyze", 15):
        flash("Too many notes in a minute. Wait a moment and try again.")
        return redirect(url_for("index"))
    text = request.form.get("text", "").strip()
    file = request.files.get("file")
    if not text and file and file.filename:
        try:
            text = extract_text_from_file(file).strip()
        except ExtractError as e:
            flash(str(e))
            return redirect(url_for("index"))
    if not text:
        flash("Paste some text or upload a file first.")
        return redirect(url_for("index"))
    truncated = len(text) > MAX_TEXT
    text = text[:MAX_TEXT]

    result = generate_summary(text, request.form.get("length", "medium"))
    label, polarity = analyze_sentiment(text)
    note = Note(owner=owner_id(), title=make_title(text), content=text, summary=result["summary"],
                method=result["method"], key_terms=json.dumps(result["key_terms"]), sentiment=label,
                polarity=polarity)
    purge_old()
    db.session.add(note)
    db.session.commit()
    if truncated:
        flash(f"That was long, so only the first {MAX_TEXT:,} characters were summarized.")
    return redirect(url_for("view_note", note_id=note.id))  # only the id travels, never the text


@app.get("/n/<note_id>")
def view_note(note_id):
    return render_template("index.html", note=my_note(note_id), recent=recent_notes(), draft="")


@app.post("/n/<note_id>/delete")
def delete_note(note_id):
    db.session.delete(my_note(note_id))
    db.session.commit()
    flash("Note deleted.")
    return redirect(url_for("index"))


@app.get("/n/<note_id>.txt")
def export_txt(note_id):
    note = my_note(note_id)
    return send_file(BytesIO(to_txt(note)), mimetype="text/plain", as_attachment=True,
                     download_name=f"notegrid-{note.id[:8]}.txt")


@app.get("/n/<note_id>.pdf")
def export_pdf(note_id):
    note = my_note(note_id)
    return send_file(BytesIO(to_pdf(note)), mimetype="application/pdf", as_attachment=True,
                     download_name=f"notegrid-{note.id[:8]}.pdf")


@app.post("/n/<note_id>/audio")
def audio(note_id):
    note = my_note(note_id)
    if rate_limited("audio", 6):
        return {"error": "Too many audio requests. Try again in a minute."}, 429
    try:
        mp3 = tts.synthesize(note.summary)
    except Exception:
        app.logger.exception("text to speech failed")
        return {"error": "Audio isn't available right now."}, 502
    return send_file(BytesIO(mp3), mimetype="audio/mpeg", download_name="summary.mp3")


@app.get("/privacy")
def privacy():
    return render_template("privacy.html", recent=[], ai=bool(os.getenv("HF_TOKEN")))


@app.get("/robots.txt")
def robots():
    body = f"User-agent: *\nAllow: /\nDisallow: /n/\nSitemap: {request.url_root}sitemap.xml\n"
    return app.response_class(body, mimetype="text/plain")


@app.get("/sitemap.xml")
def sitemap():
    urls = "".join(f"<url><loc>{request.url_root.rstrip('/')}{p}</loc></url>" for p in ("/", "/privacy"))
    body = f'<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{urls}</urlset>'
    return app.response_class(body, mimetype="application/xml")


@app.get("/health")
def health():
    return {"status": "ok"}


@app.errorhandler(404)
def not_found(_):
    return render_template("404.html", recent=[]), 404


@app.errorhandler(413)
def too_large(_):
    flash("That file is over 5 MB. Try a smaller one or paste the text.")
    return redirect(url_for("index"))


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", 8080)), debug=bool(os.getenv("FLASK_DEBUG")))
