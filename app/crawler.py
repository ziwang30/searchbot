from collections import deque
from typing import List, Tuple, Set
from urllib.parse import urljoin, urldefrag, urlparse

import httpx
from bs4 import BeautifulSoup

from .config import MAX_PAGES, CRAWL_DEPTH

USER_AGENT = "SearchBot/0.1 (+https://example.local)"


def _normalize(url: str) -> str:
    url, _ = urldefrag(url)
    return url.rstrip("/")


def _same_domain(a: str, b: str) -> bool:
    pa, pb = urlparse(a), urlparse(b)
    return (pa.netloc or "").lower() == (pb.netloc or "").lower()


def domain_of(url: str) -> str:
    return (urlparse(url).netloc or "").lower()


def _extract(html: str, base_url: str) -> Tuple[str, List[str], List[dict]]:
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "noscript", "header", "footer", "nav"]):
        tag.decompose()
    text = " ".join(soup.get_text(" ").split())
    links = [a.get("href") for a in soup.find_all("a", href=True)]

    images: List[dict] = []
    seen: set = set()
    for img in soup.find_all("img"):
        src = (img.get("src") or img.get("data-src") or "").strip()
        if not src or src.startswith("data:"):
            continue
        src_abs = urljoin(base_url, src)
        # Skip very small images by declared dimensions
        try:
            w = int(img.get("width") or 0)
            h = int(img.get("height") or 0)
        except (TypeError, ValueError):
            w = h = 0
        if 0 < w < 80 or 0 < h < 80:
            continue
        if src_abs in seen:
            continue
        seen.add(src_abs)
        images.append({"src": src_abs, "alt": (img.get("alt") or "").strip()[:200]})
        if len(images) >= 12:
            break
    return text, links, images


def crawl_site(start_url: str, max_pages: int = None, max_depth: int = None) -> List[dict]:
    """BFS crawl, same-domain only. Returns [{url, text, images}, ...]."""
    max_pages = max_pages or MAX_PAGES
    max_depth = max_depth or CRAWL_DEPTH

    start = _normalize(start_url)
    visited: Set[str] = set()
    results: List[dict] = []
    queue = deque([(start, 0)])

    headers = {"User-Agent": USER_AGENT, "Accept": "text/html,*/*;q=0.5"}
    with httpx.Client(timeout=10.0, follow_redirects=True, headers=headers) as client:
        while queue and len(results) < max_pages:
            url, depth = queue.popleft()
            if url in visited:
                continue
            visited.add(url)
            try:
                r = client.get(url)
            except Exception:
                continue
            if r.status_code != 200:
                continue
            ctype = r.headers.get("content-type", "")
            if "text/html" not in ctype.lower():
                continue
            text, links, images = _extract(r.text, str(r.url))
            if text:
                results.append({"url": url, "text": text, "images": images})
            if depth < max_depth:
                for href in links:
                    if not href:
                        continue
                    nxt = _normalize(urljoin(url, href))
                    if nxt.startswith(("http://", "https://")) and _same_domain(start, nxt) and nxt not in visited:
                        queue.append((nxt, depth + 1))
    return results
