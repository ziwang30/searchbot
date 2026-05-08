from typing import Dict, List

from . import images, store, llm
from .config import TOP_K

MAX_IMAGES = 6

SYSTEM = (
    "You are a helpful assistant that answers questions strictly using the provided context. "
    "If the answer is not contained in the context, say: "
    '"I don\'t know based on the provided sources." '
    "When you use information, cite it inline as [n] using the numbered context items."
)


def _build_prompt(question: str, hits: List[Dict]) -> str:
    blocks = []
    for i, h in enumerate(hits, 1):
        meta = h.get("metadata", {})
        src = meta.get("source", "?")
        stype = meta.get("source_type", "")
        label = f"{src}" + (f" ({stype})" if stype else "")
        blocks.append(f"[{i}] (source: {label})\n{h['text']}")
    context = "\n\n".join(blocks) if blocks else "(no context found)"
    return (
        f"Context:\n{context}\n\n"
        f"Question: {question}\n\n"
        "Answer using only the context above. Cite sources like [1], [2]."
    )


def answer(question: str, top_k: int = None) -> Dict:
    hits = store.query(question, top_k=top_k or TOP_K)
    if not hits:
        return {
            "answer": "I don't know based on the provided sources. (Index a website or Drive folder first.)",
            "sources": [],
            "images": [],
        }
    prompt = _build_prompt(question, hits)
    text = llm.chat(prompt, system=SYSTEM)
    sources = []
    seen = set()
    for i, h in enumerate(hits, 1):
        meta = h.get("metadata", {})
        key = (meta.get("source"), meta.get("source_type"))
        if key in seen:
            continue
        seen.add(key)
        sources.append({"n": i, "source": meta.get("source"), "type": meta.get("source_type")})

    # Collect images from web hits, in retrieval order, deduped by src.
    gallery: List[Dict] = []
    seen_src: set = set()
    for h in hits:
        meta = h.get("metadata", {})
        if meta.get("source_type") != "web":
            continue
        page_url = meta.get("source")
        for img in images.get(page_url):
            if img["src"] in seen_src:
                continue
            seen_src.add(img["src"])
            gallery.append({"src": img["src"], "alt": img.get("alt", ""), "page": page_url})
            if len(gallery) >= MAX_IMAGES:
                break
        if len(gallery) >= MAX_IMAGES:
            break

    return {"answer": text, "sources": sources, "images": gallery}
