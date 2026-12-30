# NoteGrid

**Live:** https://notegrid.live

Paste lecture notes or an article, or upload a PDF or Word file. NoteGrid returns the key sentences, the key
terms and the overall tone, can read the summary aloud, and exports PDF or text.

## How it works

| Piece | What it does |
|---|---|
| **Summary** | Extractive **TextRank**: each sentence becomes a TF-IDF vector, sentences are linked by cosine similarity, and PageRank (power iteration in NumPy) scores how central each one is. The top sentences come back in their original order. Short, medium and long keep about 15%, 25% and 40% of sentences. |
| **Optional AI summary** | With `HF_TOKEN` set, NoteGrid asks DistilBART on the Hugging Face Inference API for an abstractive summary. Any error or timeout falls back to TextRank, so a summary always comes back. |
| **Key terms** | Highest-weighted TF-IDF unigrams and bigrams, with overlaps removed ("climate" is dropped when "climate change" is in). |
| **Tone** | TextBlob polarity from −1 to +1. |
| **Audio** | gTTS, returned as bytes; nothing is written to disk. |
| **Files** | PDF (pypdf, first 60 pages), Word (python-docx), TXT and Markdown, 5 MB max. |

## Why it was rebuilt (Dec 2026)

The first version ran DistilBART locally with PyTorch. On a 512 MB server, every summary ran out of memory and
returned a 502. Other problems:

- The whole note was kept in the Flask session cookie, and browsers drop cookies over about 4 KB, so long notes vanished.
- Every TXT export wrote the same `output.txt`, so two people exporting at once could get each other's text.
- PDFs piled up in `static/` and crashed on curly quotes.
- Audio needed ffmpeg, which the server didn't have.

Now:

- Notes live in the database under a random 128-bit ID, owned by an anonymous per-browser session. Another browser gets a 404.
- Exports and audio are built in memory.
- Summaries take about 20 ms for a 2,500-word note.
- Notes are deleted after 7 days.

## Security

- A strict Content Security Policy (`script-src 'self'`, no CDNs), plus `X-Frame-Options: DENY`.
- Session cookie is HttpOnly, SameSite=Lax and Secure in production.
- Per-IP rate limits on summarizing and on audio, since audio calls Google. The address comes from the host's proxy, never
  from a header the visitor can write.
- Form posts from other sites are refused.
- Upload type and size checks, a PDF page cap, and limits on how far a compressed PDF or Word file may unpack.
- Errors never echo internals.

## Run it

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
FLASK_SECRET_KEY=dev python app.py     # http://localhost:8080
```

Environment variables:

- `FLASK_SECRET_KEY` (recommended in production)
- `HF_TOKEN` (optional, turns on AI summaries)
- `DATABASE_URL` (optional, defaults to SQLite)

## Tests

```bash
pip install pytest && pytest -q
```

31 tests, run in GitHub Actions on every push and PR. They cover:

- TextRank ordering and off-topic sentence removal
- the length settings
- AI fallback on timeout
- long notes (the cookie regression)
- per-browser privacy for notes, exports, audio and delete
- upload validation
- Unicode PDF export
- audio errors
- rate limiting, and upload and memory limits
- robots.txt, sitemap.xml, metadata and security headers

## Built by

Tutu Mtetwa
