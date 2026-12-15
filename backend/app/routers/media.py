"""Media endpoints: metadata lookup, download tasks, cookie sign-in."""
from __future__ import annotations

import asyncio
import os
import re
import subprocess
import tempfile
import threading
import time
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from ..config import COOKIE_BROWSERS, ConfigError, get_config
from ..security import ValidationError, validate_media_url
from ..services import cookie_store, image_service, media_service
from ..services.sites import (COOKIE_DOMAINS, MAX_GALLERY_ITEMS, SITE_LABELS, detect_site,
                              instagram_profile_username)
from ..tasks import TaskManager

router = APIRouter()

# Serializes cookie-file writes/deletes: two concurrent PUTs must never
# interleave through the shared cookies.txt.tmp staging file.
_cookie_file_lock = threading.Lock()


def _harden_cookie_acl(path) -> None:
    """Windows: narrow the cookie file's ACL to the current user, SYSTEM and
    Administrators (drops inherited grants such as Everyone/Users).

    Best-effort hardening only - the file remains a plaintext Netscape
    cookies.txt (yt-dlp's required input format), so this is fully backward
    compatible with existing imports and downloads. Failure never blocks
    sign-in; on POSIX the 0600 chmod attempt below covers the same idea.
    """
    if os.name != "nt":
        return
    user = os.environ.get("USERNAME") or ""
    if not user:
        return
    try:
        subprocess.run(
            ["icacls", str(path), "/inheritance:r",
             "/grant:r", f"{user}:F", "SYSTEM:F", "Administrators:F"],
            capture_output=True, timeout=10, check=False)
    except Exception:
        pass


def _tm(request: Request) -> TaskManager:
    return request.app.state.tm


# ------------------------------------------------------------ cookies API
# Sign-in via the user's OWN browser cookies - the officially supported
# yt-dlp mechanism (--cookies / --cookies-from-browser). This is ordinary
# authentication, not a bypass of any access control.


def _cookie_status() -> dict:
    cfg = get_config()
    src = str(cfg.get("cookie_source") or "none")
    summary = cookie_store.summarize_file(cfg.cookies_path)
    return {
        "source": src,
        "browser": str(cfg.get("cookie_browser") or ""),
        "file_present": cfg.cookies_path.is_file() and summary["cookie_count"] > 0,
        "cookie_count": summary["cookie_count"],
        "domains": summary["domains"],
        "supported_browsers": list(COOKIE_BROWSERS),
    }


@router.get("/media/cookies")
async def get_cookies():
    return _cookie_status()


class CookiePrefsIn(BaseModel):
    source: str                            # none | file | browser
    browser: str = ""                      # used when source == browser
    cookies_text: str | None = None        # used when source == file
    domain: str = cookie_store.HEADER_COOKIE_DEFAULT_DOMAIN
    merge: bool = False                    # keep cookies of other sites already stored


@router.put("/media/cookies")
async def put_cookies(body: CookiePrefsIn):
    """Save cookie sign-in preferences. Cookie values are never logged."""
    cfg = get_config()
    if body.source == "none":
        cfg.set_cookie_prefs("none")
        return _cookie_status()
    if body.source == "browser":
        try:
            cfg.set_cookie_prefs("browser", body.browser)
        except ConfigError as exc:
            raise HTTPException(400, str(exc))
        return _cookie_status()
    if body.source != "file":
        raise HTTPException(400, "source must be one of: none, file, browser")

    text = body.cookies_text or ""
    if not text.strip():
        if cfg.cookies_path.is_file() and cookie_store.summarize_file(cfg.cookies_path)["cookie_count"] > 0:
            # keep the previously stored file, just activate file mode
            cfg.set_cookie_prefs("file")
            return _cookie_status()
        raise HTTPException(400,
                            "No cookies provided. Paste a cookies.txt export (from a "
                            "browser extension such as 'Get cookies.txt LOCALLY') or a "
                            "'Cookie:' header line copied from devtools while logged in.")
    try:
        content = cookie_store.parse_cookie_input(text, body.domain)
    except ValidationError as exc:
        raise HTTPException(400, str(exc))

    path = cfg.cookies_path
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name("cookies.txt.tmp")
    try:
        with _cookie_file_lock:
            if body.merge and path.is_file():
                try:
                    content = cookie_store.merge_documents(
                        path.read_text(encoding="utf-8"), content)
                except (OSError, ValidationError) as exc:
                    raise HTTPException(400, str(exc))
            tmp.write_text(content, encoding="utf-8")
            os.replace(tmp, path)
            try:
                path.chmod(0o600)
            except OSError:
                pass  # Windows: NTFS ACLs govern access; chmod is best-effort
            _harden_cookie_acl(path)
    except OSError as exc:
        raise HTTPException(500, f"Could not store the cookies file: {exc}")
    cfg.set_cookie_prefs("file")
    return _cookie_status()


@router.delete("/media/cookies")
async def delete_cookies():
    """Forget stored cookies entirely (file deleted, sign-in disabled)."""
    cfg = get_config()
    try:
        with _cookie_file_lock:
            if cfg.cookies_path.is_file():
                cfg.cookies_path.unlink()
            tmp = cfg.cookies_path.with_name("cookies.txt.tmp")
            if tmp.is_file():
                tmp.unlink()
    except OSError as exc:
        raise HTTPException(500, f"Could not delete the cookies file: {exc}")
    cfg.set_cookie_prefs("none")
    return _cookie_status()


@router.post("/media/cookies/test")
async def test_cookies():
    """Verify the configured sign-in by fetching a stable public video."""
    cfg = get_config()
    if not media_service.cookie_args(cfg):
        return {"ok": False, "message":
                "No cookie sign-in is configured. Choose 'Paste cookies file' or "
                "'Use browser cookies' in the Cookies / Sign-in tab first."}
    started = time.time()
    try:
        info = await media_service.fetch_info(cfg, media_service.TEST_VIDEO_URL)
    except RuntimeError as exc:
        return {"ok": False,
                "message": str(exc),
                "elapsed_s": round(time.time() - started, 1)}
    return {"ok": True,
            "message": f"Sign-in works - fetched '{info['title']}' successfully.",
            "elapsed_s": round(time.time() - started, 1)}


# ------------------------------------------------------------- info
def _picture_info(kind: str, title: str, uploader: str, thumb: str, url: str,
                  detail: str, extra: dict | None = None) -> dict:
    """Info record for a still image (no yt-dlp formats)."""
    return {
        "kind": kind, "id": "", "title": title, "uploader": uploader,
        "duration": None, "thumbnail": thumb, "is_live": False,
        "extractor": "Instagram" if "instagram" in url else "image",
        "webpage_url": url, "formats": [], "video_formats": [], "audio_formats": [],
        "signed_out_fallback": False, "site": detect_site(url),
        "site_label": SITE_LABELS.get(detect_site(url), ""),
        "cookie_domain": COOKIE_DOMAINS.get(detect_site(url), ""),
        "entry_count": 1, "is_gallery": False, "max_items": 1,
        "best": {"height": None, "fps": None, "vcodec": "", "audio_ext": "", "abr": None},
        "detail": detail, **(extra or {}),
    }


@router.get("/media/info")
async def media_info(url: str):
    cfg = get_config()
    try:
        # getaddrinfo can block for seconds: keep it off the event loop
        url = await asyncio.to_thread(validate_media_url, url)
    except ValidationError as exc:
        raise HTTPException(400, str(exc))

    username = instagram_profile_username(url)
    if username:
        try:
            found = await asyncio.to_thread(
                image_service.lookup_instagram_profile_pic, cfg, username)
        except image_service.ImageError as exc:
            raise HTTPException(502, str(exc))
        except ValidationError as exc:
            raise HTTPException(400, str(exc))
        size = (f"{found['width']} px" if found["width"] else "")
        full_size = found["width"] >= 640
        return _picture_info(
            "profile_picture", f"@{found['username']} - profile picture",
            found["full_name"] or f"@{found['username']}", found["url"], url,
            (size + (" (full size)" if full_size else
                     " - sign in with your Instagram cookies for the full-size picture")).strip(),
            {"username": found["username"], "width": found["width"]})
    if image_service.is_direct_image_url(url):
        return _picture_info("image", url.rsplit("/", 1)[-1].split("?")[0][:80] or "image",
                             "", image_service.source_image_url(url), url,
                             "original size")

    try:
        info = await media_service.fetch_info(cfg, url)
    except RuntimeError as exc:
        raise HTTPException(502, str(exc))
    info["kind"] = "video"
    max_hours = int(cfg.get("max_duration_hours") or 0)
    duration = info.get("duration")
    if max_hours > 0 and duration and duration > max_hours * 3600:
        raise HTTPException(400,
                            f"This video is longer than the configured maximum duration "
                            f"({max_hours} h). Adjust the limit in Settings if appropriate.")
    return info


class FormatIds(BaseModel):
    video: str = ""
    audio: str = ""


class MediaDownloadIn(BaseModel):
    url: str
    mode: str = "video"                    # video | audio
    video_format: str = "best"             # best (source: mp4, else mkv) | mp4
    audio_format: str = "best"             # best (source, no re-encode) | mp3 | m4a
    audio_quality: int | None = None       # kbps: 320/256/192/128/96/64
    height: int | None = None              # resolution cap for video mode
    prefer_h264: bool = False              # opt-in: trades resolution/quality for compatibility
    max_items: int = 1                     # carousel / multi-video posts: items to fetch
    format_ids: FormatIds | None = None    # advanced: explicit ids from /media/info
    video_id: str = ""
    title: str = ""
    is_live: bool = False


def _image_runner(cfg, params: dict):
    async def runner(rec):
        try:
            return await image_service.image_task(rec, cfg, params)
        except image_service.ImageError as exc:
            raise RuntimeError(str(exc)) from None
    return runner


@router.post("/media/download")
async def media_download(request: Request, body: MediaDownloadIn):
    cfg = get_config()
    try:
        url = await asyncio.to_thread(validate_media_url, body.url)
    except ValidationError as exc:
        raise HTTPException(400, str(exc))
    if body.mode not in ("video", "audio"):
        raise HTTPException(400, "mode must be 'video' or 'audio'")
    if body.mode == "audio":
        # Video-only selectors must never leak into an audio task (e.g. a
        # stale explicit format id left over from a previous video attempt).
        body.height = None
        body.format_ids = None
        body.prefer_h264 = False

    vid = body.video_id if re.fullmatch(r"[A-Za-z0-9_\-\.]{1,64}", body.video_id or "") else ""
    title = re.sub(r"[\r\n\t]+", " ", (body.title or ""))[:120]

    max_items = max(1, min(int(body.max_items or 1), MAX_GALLERY_ITEMS))
    if max_items > 1:
        body.format_ids = None             # ids differ per item: use the automatic best

    params = {
        "url": url,
        "max_items": max_items,
        "mode": body.mode,
        "video_format": body.video_format,
        "audio_format": body.audio_format,
        "audio_quality": body.audio_quality,
        "height": body.height,
        "prefer_h264": body.prefer_h264,
        "format_ids": body.format_ids.model_dump() if body.format_ids else None,
        "video_id": vid,
        "title": title or "media",
        "is_live": body.is_live,
        "merge": True,
    }
    tm = _tm(request)

    # Still images yt-dlp cannot fetch: Instagram profile pictures and direct
    # CDN image links. Always saved at source quality.
    username = instagram_profile_username(url)
    if username or image_service.is_direct_image_url(url):
        cfg.ensure_dirs()
        temp_dir = Path(tempfile.mkdtemp(prefix="media_image-", dir=cfg.tmp_dir))
        img_params = {"username": username} if username else {"url": url}
        task_id = tm.submit(
            "media_image", f"Download: {title or (('@' + username) if username else url[:60])}",
            _image_runner(cfg, img_params), meta={"mode": "image"}, temp_dir=temp_dir)
        return {"task_id": task_id}

    kind = "media_audio" if body.mode == "audio" else "media_video"
    # Private temp dir per download: partial/intermediate files never mix
    # with other tasks'. The task manager removes it when the task ends.
    cfg.ensure_dirs()
    temp_dir = Path(tempfile.mkdtemp(prefix=f"{kind}-", dir=cfg.tmp_dir))
    task_id = tm.submit(kind, f"Download: {title or url[:60]}",
                        media_service.download_task_wrapper(cfg, params),
                        meta={"mode": body.mode, "video_id": vid},
                        temp_dir=temp_dir)
    return {"task_id": task_id}
