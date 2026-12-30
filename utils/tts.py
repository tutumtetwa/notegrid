"""Text to speech with gTTS, returned as bytes. gTTS splits long text itself, so no ffmpeg is needed."""
from io import BytesIO

from gtts import gTTS

MAX_CHARS = 3000
TIMEOUT = 10  # seconds per request to Google; without it a stalled call holds the worker


def synthesize(text):
    buf = BytesIO()
    gTTS(text=text[:MAX_CHARS], lang="en", timeout=TIMEOUT).write_to_fp(buf)
    return buf.getvalue()
