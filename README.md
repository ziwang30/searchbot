# SearchBot

A free, local Q&A chatbot that answers questions using:
- A **website** (crawled and indexed)
- A **Google Drive folder** (Docs, Sheets, PDFs, .txt/.md)

Stack: FastAPI · Ollama (local LLM) · sentence-transformers (local embeddings) · ChromaDB · Google Drive API.

---

## 1. One-time setup

### Install Ollama (free, local LLM)
```bash
brew install ollama
ollama serve              # leave this running in a separate terminal
ollama pull llama3.2:3b   # ~2 GB
```

### Get Google Drive OAuth credentials (free)
1. Go to https://console.cloud.google.com/ → create or pick a project.
2. **APIs & Services → Library** → enable **Google Drive API**.
3. **APIs & Services → OAuth consent screen** → External → fill in app name + your email → add yourself as a test user.
4. **APIs & Services → Credentials → Create credentials → OAuth client ID**
   - Application type: **Web application**
   - Authorized redirect URI: `http://localhost:8000/drive/callback`
5. Download the JSON and save it as `data/google/credentials.json` in this folder.

### Install Python deps
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

(Optional) `cp .env.example .env` and tweak settings.

---

## 2. Run

```bash
OAUTHLIB_INSECURE_TRANSPORT=1 uvicorn app.main:app --reload
```

Open http://localhost:8000

On first run you'll be taken to a setup page to create an admin account.

> `OAUTHLIB_INSECURE_TRANSPORT=1` is needed for local dev because Google OAuth requires HTTPS by default. Do **not** use it in production.

---

## 3. Use it

1. **Index a website**: paste URL in the left panel → click *Index* (crawls same domain, depth 2, up to 50 pages).
2. **Connect Drive**: click *Connect Drive*, authorize in Google.
3. **Index a Drive folder**: paste the folder ID (the part after `/folders/` in the Drive URL) → *Index*.
4. **Ask questions** in the chat box. Answers cite sources `[1] [2] ...`.
5. **Clear all data** to start over.

The bot only answers from indexed content — if it doesn't know, it'll say so.

---

## File layout
```
app/
  main.py        FastAPI app
  config.py      env + paths
  crawler.py     website crawler
  drive.py       Google Drive OAuth + readers
  store.py       ChromaDB + sentence-transformers
  chunker.py     text splitter
  llm.py         Ollama client
  rag.py         retrieval + prompt
static/
  index.html     chat UI
data/
  chroma/        vector DB (auto-created)
  google/        credentials.json + token.json
```

## Notes
- First run downloads the embedding model (~80 MB).
- Ollama must be running (`ollama serve`) when you ask a question.
- Want a bigger/smarter model? `ollama pull llama3.1:8b` and set `OLLAMA_MODEL=llama3.1:8b` in `.env`.
