# NoteGrid

AI study-notes app. Paste text or upload a PDF/DOCX and get:

- **A summary** (short, medium or long) from DistilBART
- **Sentiment analysis** of the text
- **Text-to-speech** audio of the summary (gTTS)
- **Export** to PDF or TXT
- **Saved notes** in SQLite

**Live:** https://notegrid.live

## Run locally

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
python app.py              # http://localhost:5000
```

The first run downloads the Hugging Face model, so give it a minute.

Styles are prebuilt in `static/style.css`. To rebuild Tailwind after changing templates:

```bash
npm install
npx tailwindcss -i tailwind.input.css -o static/style.css --minify
```

## Layout

| Path | What it is |
|---|---|
| `app.py` | Flask routes |
| `utils/` | Summarize, sentiment, text extraction, TTS, export |
| `models/note_model.py` | SQLAlchemy `Note` model |
| `templates/` | Jinja pages |

## Deploy

Pushes to `main` deploy to Fly.io through `.github/workflows/fly-deploy.yml` with the `Dockerfile` (gunicorn on port 8080).

## Stack

Flask · SQLAlchemy · Hugging Face Transformers · gTTS · Tailwind

## License

MIT
