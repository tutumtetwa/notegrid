import json
import secrets
from datetime import datetime, timezone

from flask_sqlalchemy import SQLAlchemy

db = SQLAlchemy()


def _now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Note(db.Model):
    __tablename__ = "notes"
    # Random 128-bit ids, so a note's URL can't be guessed from another one
    id = db.Column(db.String(32), primary_key=True, default=lambda: secrets.token_hex(16))
    owner = db.Column(db.String(32), nullable=False, index=True)  # anonymous per-browser id from the session
    title = db.Column(db.String(120), nullable=False)
    content = db.Column(db.Text, nullable=False)
    summary = db.Column(db.Text, nullable=False)
    method = db.Column(db.String(60), nullable=False)
    key_terms = db.Column(db.Text, nullable=False, default="[]")
    sentiment = db.Column(db.String(20), nullable=False)
    polarity = db.Column(db.Float, nullable=False, default=0.0)
    created_at = db.Column(db.DateTime, nullable=False, default=_now, index=True)

    @property
    def terms(self):
        return json.loads(self.key_terms or "[]")

    @property
    def words_in(self):
        return len(self.content.split())

    @property
    def words_out(self):
        return len(self.summary.split())

    @property
    def shorter_pct(self):
        return max(0, round(100 * (1 - self.words_out / max(1, self.words_in))))
