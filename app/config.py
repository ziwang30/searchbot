import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

ROOT = Path(__file__).resolve().parent.parent

OLLAMA_HOST = os.getenv("OLLAMA_HOST", "http://localhost:11434")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "llama3.2:3b")
EMBED_MODEL = os.getenv("EMBED_MODEL", "sentence-transformers/all-MiniLM-L6-v2")

CHROMA_DIR = Path(os.getenv("CHROMA_DIR", ROOT / "data" / "chroma"))
GOOGLE_CREDS = Path(os.getenv("GOOGLE_CREDS", ROOT / "data" / "google" / "credentials.json"))
GOOGLE_TOKEN = Path(os.getenv("GOOGLE_TOKEN", ROOT / "data" / "google" / "token.json"))
OAUTH_REDIRECT = os.getenv("OAUTH_REDIRECT", "http://localhost:8000/drive/callback")

TOP_K = int(os.getenv("TOP_K", "5"))
MAX_PAGES = int(os.getenv("MAX_PAGES", "50"))
CRAWL_DEPTH = int(os.getenv("CRAWL_DEPTH", "2"))

CHROMA_DIR.mkdir(parents=True, exist_ok=True)
GOOGLE_CREDS.parent.mkdir(parents=True, exist_ok=True)
