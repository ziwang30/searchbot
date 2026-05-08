import io
import json
from typing import List, Dict, Optional

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import Flow
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseDownload
from pypdf import PdfReader

from .config import GOOGLE_CREDS, GOOGLE_TOKEN, OAUTH_REDIRECT

SCOPES = ["https://www.googleapis.com/auth/drive.readonly"]


def _save_creds(creds: Credentials) -> None:
    GOOGLE_TOKEN.parent.mkdir(parents=True, exist_ok=True)
    GOOGLE_TOKEN.write_text(creds.to_json())


def _load_creds() -> Optional[Credentials]:
    if not GOOGLE_TOKEN.exists():
        return None
    creds = Credentials.from_authorized_user_info(json.loads(GOOGLE_TOKEN.read_text()), SCOPES)
    if creds and creds.expired and creds.refresh_token:
        creds.refresh(Request())
        _save_creds(creds)
    return creds


def is_authenticated() -> bool:
    creds = _load_creds()
    return bool(creds and creds.valid)


def auth_url() -> str:
    if not GOOGLE_CREDS.exists():
        raise FileNotFoundError(
            f"Google OAuth credentials not found at {GOOGLE_CREDS}. "
            "Create an OAuth 'Web application' client in Google Cloud Console "
            f"with redirect URI {OAUTH_REDIRECT} and save the JSON there."
        )
    flow = Flow.from_client_secrets_file(str(GOOGLE_CREDS), scopes=SCOPES, redirect_uri=OAUTH_REDIRECT)
    url, _state = flow.authorization_url(access_type="offline", include_granted_scopes="true", prompt="consent")
    return url


def handle_callback(authorization_response_url: str) -> None:
    flow = Flow.from_client_secrets_file(str(GOOGLE_CREDS), scopes=SCOPES, redirect_uri=OAUTH_REDIRECT)
    flow.fetch_token(authorization_response=authorization_response_url)
    _save_creds(flow.credentials)


def _service():
    creds = _load_creds()
    if not creds or not creds.valid:
        raise RuntimeError("Not authenticated with Google Drive. Visit /drive/auth first.")
    return build("drive", "v3", credentials=creds, cache_discovery=False)


def list_folder(folder_id: str) -> List[Dict]:
    svc = _service()
    files: List[Dict] = []
    page_token = None
    q = f"'{folder_id}' in parents and trashed = false"
    while True:
        resp = svc.files().list(
            q=q,
            fields="nextPageToken, files(id, name, mimeType, size)",
            pageSize=100,
            pageToken=page_token,
        ).execute()
        files.extend(resp.get("files", []))
        page_token = resp.get("nextPageToken")
        if not page_token:
            break
    return files


def _download_bytes(svc, file_id: str) -> bytes:
    req = svc.files().get_media(fileId=file_id)
    buf = io.BytesIO()
    downloader = MediaIoBaseDownload(buf, req)
    done = False
    while not done:
        _status, done = downloader.next_chunk()
    return buf.getvalue()


def _export_text(svc, file_id: str, mime: str) -> str:
    req = svc.files().export_media(fileId=file_id, mimeType=mime)
    buf = io.BytesIO()
    downloader = MediaIoBaseDownload(buf, req)
    done = False
    while not done:
        _status, done = downloader.next_chunk()
    return buf.getvalue().decode("utf-8", errors="replace")


def read_file(file: Dict) -> Optional[str]:
    """Return file text or None if unsupported."""
    svc = _service()
    fid = file["id"]
    mime = file.get("mimeType", "")

    if mime == "application/vnd.google-apps.document":
        return _export_text(svc, fid, "text/plain")
    if mime == "application/vnd.google-apps.spreadsheet":
        return _export_text(svc, fid, "text/csv")
    if mime == "application/pdf":
        data = _download_bytes(svc, fid)
        try:
            reader = PdfReader(io.BytesIO(data))
            return "\n".join((p.extract_text() or "") for p in reader.pages)
        except Exception:
            return None
    if mime in ("text/plain", "text/markdown") or (file.get("name", "").lower().endswith((".txt", ".md"))):
        data = _download_bytes(svc, fid)
        return data.decode("utf-8", errors="replace")
    # Skip Google Slides, images, folders, etc.
    return None
