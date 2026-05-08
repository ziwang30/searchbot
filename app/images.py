import json
import os
import threading
from typing import Dict, List
from urllib.parse import urlparse

from .config import ROOT

IMG_FILE = ROOT / "data" / "images.json"
IMG_FILE.parent.mkdir(parents=True, exist_ok=True)
_lock = threading.Lock()


def _load() -> Dict[str, List[dict]]:
    if not IMG_FILE.exists():
        return {}
    try:
        return json.loads(IMG_FILE.read_text())
    except Exception:
        return {}


def _save(data: Dict[str, List[dict]]) -> None:
    tmp = IMG_FILE.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data))
    os.replace(tmp, IMG_FILE)


def add(page_url: str, images: List[dict]) -> None:
    if not images:
        return
    with _lock:
        data = _load()
        data[page_url] = images
        _save(data)


def get(page_url: str) -> List[dict]:
    return _load().get(page_url, [])


def delete_domain(domain: str) -> int:
    with _lock:
        data = _load()
        keys = [u for u in data if (urlparse(u).netloc or "").lower() == domain.lower()]
        for k in keys:
            del data[k]
        if keys:
            _save(data)
        return len(keys)


def clear() -> None:
    with _lock:
        if IMG_FILE.exists():
            IMG_FILE.unlink()
