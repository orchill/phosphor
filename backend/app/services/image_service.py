"""Still-image downloads that yt-dlp does not cover, always at source quality.

- Instagram profile pictures (the largest version Instagram will hand out).
- Direct image URLs on the social CDNs (X/Twitter, Reddit, Instagram), with
  the CDN's "original size" variant requested where the URL scheme has one.

Only a fixed allowlist of hosts is ever contacted, over https, and redirects
are re-checked against the same list, so this cannot be used as an SSRF
gadget. Cookie values are only ever sent to instagram.com, never logged.
"""
from __future__ import annotations

import asyncio
import html
import json
import re
import urllib.error
import urllib.request
from http.cookiejar import CookieJar
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from ..config import Config
from ..security import ValidationError
from ..tasks import TaskRecord
from ..utils import file_entry, publish_outputs, sanitize_stem
from .sites import host_matches

IG_APP_ID = "936619743392459"
WEB_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
          "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36")
MOBILE_UA = ("Instagram 275.0.0.27.98 Android (33/13; 420dpi; 1080x2400; samsung; "
             "SM-G991B; o1s; exynos2100; en_US; 458229237)")

IG_API_HOSTS = ("instagram.com",)
IG_CDN_HOSTS = ("cdninstagram.com", "fbcdn.net")
# host suffixes a *direct image* URL may live on
IMAGE_HOSTS = IG_CDN_HOSTS + ("twimg.com", "redd.it", "redditmedia.com")

MAX_IMAGE_BYTES = 50 * 1024 * 1024
_TIMEOUT = 25

_EXT_BY_TYPE = {
    "image/jpeg": ".jpg", "image/jpg": ".jpg", "image/png": ".png",
    "image/webp": ".webp", "image/gif": ".gif", "image/avif": ".avif",
    "image/heic": ".heic",
}
_USERNAME_RE = re.compile(r"^[A-Za-z0-9._]{1,30}$")


class ImageError(RuntimeError):
    """User-presentable failure of an image download."""


# ------------------------------------------------------------ HTTP plumbing
class _SafeRedirect(urllib.request.HTTPRedirectHandler):
    """Follow redirects only to https URLs on allowlisted hosts."""

    def __init__(self, allowed: tuple[str, ...]):
        self.allowed = allowed

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        parts = urlparse(newurl)
        if parts.scheme != "https" or not host_matches((parts.hostname or "").lower(), self.allowed):
            raise urllib.error.URLError("redirect to a host that is not allowed")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _open(url: str, headers: dict[str, str], allowed: tuple[str, ...]):
    parts = urlparse(url)
    if parts.scheme != "https" or not host_matches((parts.hostname or "").lower(), allowed):
        raise ValidationError("That host is not supported for image downloads")
    opener = urllib.request.build_opener(_SafeRedirect(allowed))
    req = urllib.request.Request(url, headers=headers)
    return opener.open(req, timeout=_TIMEOUT)


# ---------------------------------------------------------------- cookies
def instagram_cookie_header(cfg: Config) -> str:
    """`name=value; ...` for instagram.com from the configured sign-in, or ''."""
    src = str(cfg.get("cookie_source") or "none")
    pairs: dict[str, str] = {}
    if src == "file":
        try:
            text = cfg.cookies_path.read_text(encoding="utf-8")
        except OSError:
            return ""
        for line in text.splitlines():
            line = line.strip()
            if line.startswith("#HttpOnly_"):
                line = line[len("#HttpOnly_"):]
            elif line.startswith("#") or not line:
                continue
            f = line.split("\t")
            if len(f) >= 6 and host_matches(f[0].lstrip(".").lower(), IG_API_HOSTS):
                pairs[f[5]] = f[6] if len(f) > 6 else ""
    elif src == "browser":
        browser = str(cfg.get("cookie_browser") or "")
        try:
            from yt_dlp.cookies import extract_cookies_from_browser
            jar: CookieJar = extract_cookies_from_browser(browser)
            for c in jar:
                if host_matches(c.domain.lstrip(".").lower(), IG_API_HOSTS):
                    pairs[c.name] = c.value or ""
        except Exception:
            return ""
    return "; ".join(f"{k}={v}" for k, v in pairs.items())


# --------------------------------------------------------- instagram lookup
def _ig_json(url: str, ua: str, cookie: str, extra: dict | None = None) -> dict:
    headers = {"User-Agent": ua, "Accept": "application/json",
               "X-IG-App-ID": IG_APP_ID, "Accept-Language": "en-US,en;q=0.9"}
    if cookie:
        headers["Cookie"] = cookie
        m = re.search(r"(?:^|; )csrftoken=([^;]+)", cookie)
        if m:
            headers["X-CSRFToken"] = m.group(1)
    headers.update(extra or {})
    try:
        with _open(url, headers, IG_API_HOSTS) as resp:
            return json.loads(resp.read(2_000_000).decode("utf-8", "replace"))
    except urllib.error.HTTPError as exc:
        raise ImageError(_http_message(exc.code, bool(cookie))) from None
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise ImageError(f"Could not reach Instagram: {getattr(exc, 'reason', exc)}") from None
    except ValueError:
        raise ImageError("Instagram answered with something that is not JSON "
                         "(it usually wants you signed in - add your cookies).") from None


def _http_message(code: int, signed_in: bool) -> str:
    if code == 404:
        return "No Instagram account with that name."
    if code in (401, 403):
        return ("Instagram refused the request. "
                + ("Your cookies may have expired - re-export them." if signed_in else
                   "Add your Instagram cookies in the Cookies / Sign-in tab and retry."))
    if code == 429:
        return "Instagram is rate-limiting you (HTTP 429). Wait a few minutes and retry."
    return f"Instagram answered HTTP {code}."


def _best_hd(user: dict) -> str:
    """Largest picture URL found in a /users/{id}/info/ payload."""
    best, best_w = "", -1
    info = user.get("hd_profile_pic_url_info") or {}
    if info.get("url"):
        best, best_w = info["url"], int(info.get("width") or 0)
    for v in user.get("hd_profile_pic_versions") or []:
        w = int(v.get("width") or 0)
        if v.get("url") and w > best_w:
            best, best_w = v["url"], w
    return best


FB_BOT_UA = "facebookexternalhit/1.1"
_OG_IMAGE_RE = re.compile(r'<meta[^>]+property="og:image"[^>]+content="([^"]+)"', re.I)
_OG_TITLE_RE = re.compile(r'<meta[^>]+property="og:title"[^>]+content="([^"]*)"', re.I)


def _scrape_public_picture(username: str) -> tuple[str, str]:
    """Signed-out fallback: the link-preview picture (150 px - all Instagram
    shows without a login). -> (url, display name)."""
    url = f"https://www.instagram.com/{username}/"
    try:
        with _open(url, {"User-Agent": FB_BOT_UA, "Accept-Language": "en-US,en;q=0.9"},
                   IG_API_HOSTS) as resp:
            page = resp.read(2_000_000).decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        raise ImageError(_http_message(exc.code, False)) from None
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise ImageError(f"Could not reach Instagram: {getattr(exc, 'reason', exc)}") from None
    m = _OG_IMAGE_RE.search(page)
    if not m:
        raise ImageError("Instagram did not show a profile picture for this account "
                         "(it may not exist, or it wants you signed in - add your cookies).")
    title = _OG_TITLE_RE.search(page)
    name = re.split(r"\s*[\(•]", html.unescape(title.group(1)))[0].strip() if title else ""
    return html.unescape(m.group(1)), name


def lookup_instagram_profile_pic(cfg: Config, username: str) -> dict:
    """Blocking. -> {username, full_name, url, width, private}.

    Signed out, Instagram only reveals a 150 px preview. With the user's own
    session the mobile API returns the original (up to 1080 px), so that is
    tried first whenever cookies exist.
    """
    username = username.strip().lstrip("@")
    if not _USERNAME_RE.match(username):
        raise ValidationError("That is not a valid Instagram username")
    cookie = instagram_cookie_header(cfg)
    url, full_name, width, private = "", "", 0, False
    api_err: ImageError | None = None
    if cookie:
        try:
            data = _ig_json(
                "https://www.instagram.com/api/v1/users/web_profile_info/?"
                + urlencode({"username": username}), WEB_UA, cookie,
                {"Referer": f"https://www.instagram.com/{username}/"})
            user = (data.get("data") or {}).get("user") or {}
            url = str(user.get("profile_pic_url_hd") or user.get("profile_pic_url") or "")
            width = 320 if url else 0
            full_name, private = str(user.get("full_name") or ""), bool(user.get("is_private"))
            uid = str(user.get("id") or "")
            if uid:
                info = _ig_json(f"https://i.instagram.com/api/v1/users/{uid}/info/",
                                MOBILE_UA, cookie)
                hd = _best_hd(info.get("user") or {})
                if hd:
                    url = hd
                    width = int(((info.get("user") or {}).get("hd_profile_pic_url_info") or {})
                                .get("width") or 1080)
        except ImageError as exc:
            api_err = exc           # fall through to the public preview
    if not url:
        try:
            url, full_name = _scrape_public_picture(username)
            width = 150
        except ImageError as exc:
            raise api_err or exc
    return {"username": username, "full_name": full_name, "url": url,
            "width": width, "private": private}


# ----------------------------------------------------------- direct images
def source_image_url(url: str) -> str:
    """Rewrite a CDN image URL to its original-size variant."""
    parts = urlparse(url)
    host = (parts.hostname or "").lower()
    if host_matches(host, ("twimg.com",)) and host.startswith("pbs."):
        q = dict(parse_qsl(parts.query))
        if "format" not in q:
            m = re.search(r"\.(jpg|jpeg|png|webp)$", parts.path, re.I)
            if m:
                q["format"] = m.group(1).lower().replace("jpeg", "jpg")
                parts = parts._replace(path=parts.path[:m.start()])
        q["name"] = "orig"
        return urlunparse(parts._replace(query=urlencode(q)))
    if host == "preview.redd.it":
        # preview.redd.it/<id>.jpg?width=...&s=... is a downscaled, signed copy;
        # the original lives on i.redd.it under the same file name.
        return urlunparse(parts._replace(netloc="i.redd.it", query=""))
    return url


def is_direct_image_url(url: str) -> bool:
    parts = urlparse(url)
    host = (parts.hostname or "").lower()
    if not host_matches(host, IMAGE_HOSTS):
        return False
    if host.startswith("pbs.") and host_matches(host, ("twimg.com",)):
        return "/media/" in parts.path or "/profile_images/" in parts.path
    return bool(re.search(r"\.(jpe?g|png|webp|gif|avif|heic)$", parts.path, re.I)) \
        or host_matches(host, IG_CDN_HOSTS)


def download_image(url: str, dest_dir: Path, stem: str) -> Path:
    """Blocking. Fetch one allowlisted image into `dest_dir` and return its path."""
    url = source_image_url(url)
    headers = {"User-Agent": WEB_UA, "Accept": "image/*,*/*;q=0.5"}
    try:
        with _open(url, headers, IMAGE_HOSTS) as resp:
            ctype = (resp.headers.get_content_type() or "").lower()
            if not ctype.startswith("image/"):
                raise ImageError("The link did not return an image.")
            ext = _EXT_BY_TYPE.get(ctype) or ("." + ctype.split("/", 1)[1].split("+")[0])
            dest = dest_dir / f"{sanitize_stem(stem)}{ext}"
            dest_dir.mkdir(parents=True, exist_ok=True)
            total = 0
            with dest.open("wb") as fh:
                while True:
                    chunk = resp.read(256 * 1024)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > MAX_IMAGE_BYTES:
                        raise ImageError("The image is larger than 50 MB.")
                    fh.write(chunk)
    except urllib.error.HTTPError as exc:
        raise ImageError(f"The image server answered HTTP {exc.code}.") from None
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        if isinstance(exc, ImageError):
            raise
        raise ImageError(f"Could not download the image: {getattr(exc, 'reason', exc)}") from None
    if total == 0:
        dest.unlink(missing_ok=True)
        raise ImageError("The server returned an empty image.")
    return dest


# ------------------------------------------------------------------ tasks
async def image_task(rec: TaskRecord, cfg: Config, params: dict) -> dict:
    """TaskManager runner for `kind='media_image'`.

    params: either {"username": ...} (Instagram profile picture) or
    {"url": ...} (direct CDN image).
    """
    temp_dir = rec.temp_dir
    if temp_dir is None:
        raise RuntimeError("image task needs a private temp dir")
    temp_dir.mkdir(parents=True, exist_ok=True)
    rec.report("Looking up the picture", 0.1)
    if params.get("username"):
        found = await asyncio.to_thread(lookup_instagram_profile_pic, cfg, params["username"])
        rec.add_log(f"profile picture found ({found['width'] or '?'} px)")
        src_url, stem = found["url"], f"{found['username']} - instagram profile picture"
        if not found["width"] or found["width"] < 640:
            rec.message = (f"Saved the {found['width']} px version - add your Instagram cookies "
                           "to get the full-size picture.")
    else:
        src_url = params["url"]
        stem = Path(urlparse(src_url).path).stem or "image"
    if rec.cancel_event.is_set():
        from ..tasks import TaskCancelled
        raise TaskCancelled("Cancelled by user")
    rec.report("Downloading", 0.5)
    path = await asyncio.to_thread(download_image, src_url, temp_dir, stem)
    rec.report("Saving", 0.95)
    result = publish_outputs({"outputs": [file_entry(path)]}, temp_dir, cfg.output_dir)
    final = result["outputs"][0]
    rec.message = rec.message or f"Saved {final['name']} ({final['size'] / 1e3:.0f} KB)"
    return result
