from pathlib import Path
from typing import Optional

from fastapi import Cookie, Depends, FastAPI, Form, HTTPException, Request
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import auth, crawler, drive, images, rag, store
from .chunker import split_text

ROOT = Path(__file__).resolve().parent.parent
STATIC_DIR = ROOT / "static"

app = FastAPI(title="SearchBot")
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


# ---- auth dependency ----------------------------------------------------

def require_admin(searchbot_session: Optional[str] = Cookie(default=None)) -> str:
    user = auth.get_session(searchbot_session)
    if not user:
        raise HTTPException(status_code=401, detail="Login required")
    return user


# ---- pydantic models ----------------------------------------------------

class IndexWebsiteReq(BaseModel):
    url: str


class IndexDriveReq(BaseModel):
    folder_id: str


class ChatReq(BaseModel):
    question: str


# ---- public pages -------------------------------------------------------

@app.get("/")
def root():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/health")
def health():
    return {
        "ok": True,
        **store.stats(),
        "drive_authenticated": drive.is_authenticated(),
        "admin_setup": auth.is_setup(),
    }


@app.post("/chat")
def chat(req: ChatReq):
    if not req.question.strip():
        raise HTTPException(status_code=400, detail="Empty question.")
    try:
        return rag.answer(req.question)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Chat failed: {e}")


# ---- setup / login / logout --------------------------------------------

@app.get("/setup")
def setup_page():
    if auth.is_setup():
        return RedirectResponse("/login")
    return FileResponse(STATIC_DIR / "setup.html")


@app.post("/setup")
def setup_submit(username: str = Form(...), password: str = Form(...)):
    if auth.is_setup():
        raise HTTPException(status_code=400, detail="Admin already set up. Use /login.")
    try:
        auth.create_admin(username, password)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    token = auth.create_session(username)
    resp = RedirectResponse("/admin", status_code=303)
    resp.set_cookie(auth.COOKIE_NAME, token, httponly=True, samesite="lax")
    return resp


@app.get("/login")
def login_page():
    if not auth.is_setup():
        return RedirectResponse("/setup")
    return FileResponse(STATIC_DIR / "login.html")


@app.post("/login")
def login_submit(username: str = Form(...), password: str = Form(...)):
    if not auth.verify(username, password):
        # Re-render login with an error query param so JS can show it.
        return RedirectResponse("/login?error=1", status_code=303)
    token = auth.create_session(username)
    resp = RedirectResponse("/admin", status_code=303)
    resp.set_cookie(auth.COOKIE_NAME, token, httponly=True, samesite="lax")
    return resp


@app.post("/logout")
def logout(searchbot_session: Optional[str] = Cookie(default=None)):
    auth.delete_session(searchbot_session)
    resp = RedirectResponse("/", status_code=303)
    resp.delete_cookie(auth.COOKIE_NAME)
    return resp


# ---- protected admin page + actions -------------------------------------

@app.get("/admin")
def admin_page(request: Request, searchbot_session: Optional[str] = Cookie(default=None)):
    if not auth.is_setup():
        return RedirectResponse("/setup")
    if not auth.get_session(searchbot_session):
        return RedirectResponse("/login")
    return FileResponse(STATIC_DIR / "admin.html")


@app.post("/index/website")
def index_website(req: IndexWebsiteReq, _user: str = Depends(require_admin)):
    url = (req.url or "").strip()
    if url and not url.startswith(("http://", "https://")):
        url = "https://" + url
    domain = crawler.domain_of(url)
    if not domain:
        raise HTTPException(status_code=400, detail="Invalid URL. Try a full URL like https://example.com")
    req.url = url
    # Re-indexing replaces: wipe any existing chunks + images for this domain first.
    removed = store.delete_web_domain(domain)
    images.delete_domain(domain)
    pages = crawler.crawl_site(req.url)
    total_chunks = 0
    total_images = 0
    for page in pages:
        url = page["url"]
        chunks = split_text(page["text"])
        total_chunks += store.add_chunks(
            source=url, source_type="web", chunks=chunks, extra_meta={"domain": domain}
        )
        if page.get("images"):
            images.add(url, page["images"])
            total_images += len(page["images"])
    return {
        "pages": len(pages),
        "chunks": total_chunks,
        "images": total_images,
        "replaced": removed,
        "domain": domain,
    }


@app.get("/drive/auth")
def drive_auth(_user: str = Depends(require_admin)):
    try:
        url = drive.auth_url()
    except FileNotFoundError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return RedirectResponse(url)


@app.get("/drive/callback")
def drive_callback(request: Request, _user: str = Depends(require_admin)):
    try:
        drive.handle_callback(str(request.url))
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"OAuth callback failed: {e}")
    return RedirectResponse("/admin?drive=ok")


@app.get("/drive/status")
def drive_status(_user: str = Depends(require_admin)):
    return {"authenticated": drive.is_authenticated()}


@app.post("/index/drive")
def index_drive(req: IndexDriveReq, _user: str = Depends(require_admin)):
    if not drive.is_authenticated():
        raise HTTPException(status_code=401, detail="Drive not authenticated. Click 'Connect Drive' first.")
    try:
        files = drive.list_folder(req.folder_id)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Failed to list folder: {e}")

    indexed: list[str] = []
    skipped: list[str] = []
    total_chunks = 0
    for f in files:
        text: Optional[str]
        try:
            text = drive.read_file(f)
        except Exception:
            text = None
        if not text:
            skipped.append(f.get("name", f.get("id", "?")))
            continue
        chunks = split_text(text)
        total_chunks += store.add_chunks(
            source=f.get("name", f["id"]),
            source_type="drive",
            chunks=chunks,
            extra_meta={"file_id": f["id"], "mime": f.get("mimeType", "")},
        )
        indexed.append(f.get("name", f["id"]))
    return {"indexed": indexed, "skipped": skipped, "chunks": total_chunks}


@app.post("/reset")
def reset(_user: str = Depends(require_admin)):
    store.reset()
    images.clear()
    return {"ok": True}


# ---- source listing / deletion -----------------------------------------

class DeleteSourceReq(BaseModel):
    type: str  # "web" or "drive"
    key: str   # domain (for web) or filename (for drive)


@app.get("/sources")
def list_sources(_user: str = Depends(require_admin)):
    return {"sources": store.list_sources()}


@app.post("/sources/delete")
def delete_source(req: DeleteSourceReq, _user: str = Depends(require_admin)):
    if req.type == "web":
        removed = store.delete_web_domain(req.key)
        images.delete_domain(req.key)
    elif req.type == "drive":
        removed = store.delete_drive_file(req.key)
    else:
        raise HTTPException(status_code=400, detail="type must be 'web' or 'drive'")
    return {"removed": removed}
