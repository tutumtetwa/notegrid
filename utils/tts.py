"""Text to speech with gTTS, returned as bytes. gTTS splits long text itself, so no ffmpeg is needed."""
from io import BytesIO

from gtts import gTTS

MAX_CHARS = 3000


def synthesize(text):
    buf = BytesIO()
    gTTS(text=text[:MAX_CHARS], lang="en").write_to_fp(buf)
    return buf.getvalue()
