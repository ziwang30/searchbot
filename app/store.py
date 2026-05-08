import hashlib
import logging
import sqlite3
from typing import Any, Callable, Dict, List, Optional

import chromadb
from chromadb.config import Settings
from sentence_transformers import SentenceTransformer

from .config import CHROMA_DIR, EMBED_MODEL

_COLLECTION = "searchbot"
_log = logging.getLogger(__name__)

_client: Optional[chromadb.api.ClientAPI] = None
_embedder: Optional[SentenceTransformer] = None


def _new_client() -> chromadb.api.ClientAPI:
    return chromadb.PersistentClient(
        path=str(CHROMA_DIR), settings=Settings(anonymized_telemetry=False)
    )


def _get_client() -> chromadb.api.ClientAPI:
    global _client
    if _client is None:
        _client = _new_client()
    return _client


def _reset_client() -> None:
    """Discard the current client + chroma's internal system cache so the next call
    creates a fresh PersistentClient. Does NOT delete any data."""
    global _client
    _client = None
    try:
        from chromadb.api.shared_system_client import SharedSystemClient
        SharedSystemClient.clear_system_cache()
    except Exception:
        pass


def _get_embedder() -> SentenceTransformer:
    global _embedder
    if _embedder is None:
        _embedder = SentenceTransformer(EMBED_MODEL)
    return _embedder


def _retry(fn: Callable[[], Any]) -> Any:
    """Run fn(); if a sqlite/chroma I/O error happens, recreate the client and retry once."""
    try:
        return fn()
    except sqlite3.OperationalError as e:
        msg = str(e).lower()
        if "disk i/o" in msg or "database" in msg:
            _log.warning("Chroma sqlite error (%s); recreating client and retrying", e)
            _reset_client()
            return fn()
        raise


def _collection():
    return _get_client().get_or_create_collection(
        name=_COLLECTION, metadata={"hnsw:space": "cosine"}
    )


def _embed(texts: List[str]) -> List[List[float]]:
    return _get_embedder().encode(texts, show_progress_bar=False, normalize_embeddings=True).tolist()


def _id_for(source: str, idx: int, text: str) -> str:
    h = hashlib.sha1(f"{source}|{idx}|{text}".encode()).hexdigest()
    return h


def add_chunks(source: str, source_type: str, chunks: List[str], extra_meta: Optional[Dict[str, Any]] = None) -> int:
    if not chunks:
        return 0
    ids = [_id_for(source, i, c) for i, c in enumerate(chunks)]
    metadatas = [
        {"source": source, "source_type": source_type, "chunk_index": i, **(extra_meta or {})}
        for i, _ in enumerate(chunks)
    ]
    embeddings = _embed(chunks)

    def _do():
        _collection().upsert(ids=ids, documents=chunks, metadatas=metadatas, embeddings=embeddings)
    _retry(_do)
    return len(chunks)


def query(question: str, top_k: int = 5) -> List[Dict[str, Any]]:
    def _do():
        coll = _collection()
        if coll.count() == 0:
            return []
        emb = _embed([question])
        return coll.query(query_embeddings=emb, n_results=top_k)

    res = _retry(_do)
    if not res:
        return []
    docs = res.get("documents", [[]])[0]
    metas = res.get("metadatas", [[]])[0]
    dists = res.get("distances", [[]])[0]
    return [
        {"text": doc, "metadata": meta or {}, "distance": dist}
        for doc, meta, dist in zip(docs, metas, dists)
    ]


def reset() -> None:
    def _do():
        try:
            _get_client().delete_collection(_COLLECTION)
        except Exception:
            pass
    _retry(_do)


def stats() -> Dict[str, int]:
    return {"chunks": _retry(lambda: _collection().count())}


def list_sources() -> List[Dict[str, Any]]:
    """Return aggregated indexed sources.

    Web pages are grouped by domain; Drive files are listed individually.
    Each entry: {type, key, label, count}
    """
    def _do():
        coll = _collection()
        if coll.count() == 0:
            return None
        return coll.get(include=["metadatas"])

    res = _retry(_do)
    if not res:
        return []
    metas = res.get("metadatas") or []

    web: Dict[str, Dict[str, Any]] = {}
    drive: Dict[str, Dict[str, Any]] = {}
    for m in metas:
        if not m:
            continue
        stype = m.get("source_type")
        if stype == "web":
            domain = m.get("domain") or m.get("source", "?")
            entry = web.setdefault(domain, {"type": "web", "key": domain, "label": domain, "count": 0, "pages": set()})
            entry["count"] += 1
            entry["pages"].add(m.get("source"))
        elif stype == "drive":
            name = m.get("source", "?")
            entry = drive.setdefault(name, {"type": "drive", "key": name, "label": name, "count": 0})
            entry["count"] += 1

    out: List[Dict[str, Any]] = []
    for v in web.values():
        v["pages"] = len(v.pop("pages"))
        out.append(v)
    for v in drive.values():
        out.append(v)
    out.sort(key=lambda x: (x["type"], x["label"]))
    return out


def delete_web_domain(domain: str) -> int:
    def _do():
        coll = _collection()
        before = coll.count()
        coll.delete(where={"$and": [{"source_type": {"$eq": "web"}}, {"domain": {"$eq": domain}}]})
        return before - coll.count()
    return _retry(_do)


def delete_drive_file(name: str) -> int:
    def _do():
        coll = _collection()
        before = coll.count()
        coll.delete(where={"$and": [{"source_type": {"$eq": "drive"}}, {"source": {"$eq": name}}]})
        return before - coll.count()
    return _retry(_do)
