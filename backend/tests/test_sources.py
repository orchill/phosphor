"""Multi-site support, source-quality defaults and still-image downloads."""
from __future__ import annotations

import json

import pytest

from backend.app.security import ValidationError, validate_media_url
from backend.app.services import cookie_store, image_service, media_service
from backend.app.services.sites import detect_site, instagram_profile_username

from .conftest import wait_task


# ------------------------------------------------------------- site detection
@pytest.mark.parametrize("url,site", [
    ("https://www.youtube.com/watch?v=abc", "youtube"),
    ("https://youtu.be/abc", "youtube"),
    ("https://old.reddit.com/r/x/comments/1/t/", "reddit"),
    ("https://v.redd.it/abc", "reddit"),
    ("https://x.com/u/status/1", "twitter"),
    ("https://twitter.com/u/status/1", "twitter"),
    ("https://vm.tiktok.com/abc/", "tiktok"),
    ("https://www.instagram.com/reel/abc/", "instagram"),
    ("https://notyoutube.com/x", ""),
    ("https://example.com/x.com", ""),
])
def test_detect_site(url, site):
    assert detect_site(url) == site


@pytest.mark.parametrize("url,user", [
    ("https://www.instagram.com/natgeo/", "natgeo"),
    ("https://instagram.com/nat.geo", "nat.geo"),
    ("https://www.instagram.com/natgeo/reels/", "natgeo"),
    ("https://www.instagram.com/p/ABC123/", None),
    ("https://www.instagram.com/reel/ABC123/", None),
    ("https://www.instagram.com/stories/natgeo/123/", None),
    ("https://www.instagram.com/natgeo/p/ABC123/", None),
    ("https://www.instagram.com/", None),
    ("https://example.com/natgeo/", None),
])
def test_instagram_profile_username(url, user):
    assert instagram_profile_username(url) == user


# ------------------------------------------------------------ source quality
def test_default_video_args_are_source_quality():
    args = media_service._build_format_args({"mode": "video"}, None)
    assert ["-f", "bv*+ba/b"] == args[args.index("-f"):args.index("-f") + 2]
    assert "-S" not in args                       # no H.264 / codec forcing
    assert args[args.index("--merge-output-format") + 1] == "mp4/mkv"


def test_compat_mode_is_opt_in():
    args = media_service._build_format_args({"mode": "video", "prefer_h264": True}, None)
    assert "vcodec:h264" in args[args.index("-S") + 1]


def test_audio_default_is_untouched_source_and_skips_video():
    args = media_service._build_format_args({"mode": "audio"}, None)
    assert args[:2] == ["-f", "ba/b"]
    assert args[args.index("--audio-format") + 1] == "best"
    assert "--audio-quality" not in args


def test_stream_plan_scales_with_gallery_items():
    assert media_service._stream_plan({"max_items": 3})[0] == 6
    assert media_service._stream_plan({"mode": "audio", "max_items": 2})[0] == 2


def test_read_final_paths_returns_every_item(tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    a, b = out / "a [1].mp4", out / "b [2].mp4"
    a.write_bytes(b"x")
    b.write_bytes(b"y")
    marker = tmp_path / "final.txt"
    marker.write_text(f"{a}\n{b}\n{tmp_path / 'outside.mp4'}\n{a}\n", encoding="utf-8")
    assert media_service._read_final_paths(marker, out) == [a.resolve(), b.resolve()]


def test_friendly_errors_for_other_sites():
    from backend.app.config import Config
    cfg = Config(__import__("pathlib").Path("nonexistent-config.json"))
    msg = media_service._friendly(cfg, "ERROR: [Reddit] x: Account authentication is required.")
    assert "Cookies / Sign-in" in msg
    msg = media_service._friendly(cfg, "ERROR: [Instagram] x: login required")
    assert "signed-in" in msg
    assert "YouTube" not in msg


# ------------------------------------------------------------- image service
def test_twitter_media_url_is_rewritten_to_original():
    out = image_service.source_image_url("https://pbs.twimg.com/media/ABC.jpg?name=small")
    assert "name=orig" in out and "format=jpg" in out
    out = image_service.source_image_url("https://pbs.twimg.com/media/ABC?format=png&name=900x900")
    assert "format=png" in out and "name=orig" in out


def test_reddit_preview_url_points_at_the_original():
    assert image_service.source_image_url(
        "https://preview.redd.it/abc.jpg?width=640&s=sig") == "https://i.redd.it/abc.jpg"


def test_direct_image_detection():
    assert image_service.is_direct_image_url("https://pbs.twimg.com/media/ABC.jpg")
    assert image_service.is_direct_image_url("https://i.redd.it/abc.png")
    assert not image_service.is_direct_image_url("https://i.redd.it/video")
    assert not image_service.is_direct_image_url("https://example.com/a.png")
    assert not image_service.is_direct_image_url("https://pbs.twimg.com/ext_tw_video_thumb/1/a.jpg")


def test_image_download_refuses_unlisted_hosts(tmp_path):
    with pytest.raises(ValidationError):
        image_service.download_image("https://evil.example/a.png", tmp_path, "a")
    with pytest.raises(ValidationError):
        image_service.download_image("http://pbs.twimg.com/media/a.png", tmp_path, "a")


def test_redirects_are_confined_to_the_allowlist():
    handler = image_service._SafeRedirect(image_service.IMAGE_HOSTS)
    import urllib.error
    import urllib.request
    req = urllib.request.Request("https://pbs.twimg.com/media/a.jpg")
    with pytest.raises(urllib.error.URLError):
        handler.redirect_request(req, None, 302, "Found", {}, "https://169.254.169.254/x")
    with pytest.raises(urllib.error.URLError):
        handler.redirect_request(req, None, 302, "Found", {}, "http://pbs.twimg.com/x")


def test_instagram_cookie_header_only_uses_instagram_cookies(tmp_path):
    from backend.app.config import Config
    cfg_file = tmp_path / "config.json"
    cfg_file.write_text(json.dumps({"data_dir": str(tmp_path / "d"),
                                    "output_dir": str(tmp_path / "o")}), encoding="utf-8")
    cfg = Config(cfg_file)
    cfg.cookies_path.parent.mkdir(parents=True)
    cfg.cookies_path.write_text(
        ".youtube.com\tTRUE\t/\tTRUE\t0\tSID\tyt\n"
        "#HttpOnly_.instagram.com\tTRUE\t/\tTRUE\t0\tsessionid\tig1\n"
        ".instagram.com\tTRUE\t/\tTRUE\t0\tcsrftoken\tig2\n", encoding="utf-8")
    cfg.set_cookie_prefs("file")
    header = image_service.instagram_cookie_header(cfg)
    assert header == "sessionid=ig1; csrftoken=ig2"
    assert "yt" not in header


# --------------------------------------------------------------- cookie merge
def test_merge_documents_keeps_other_sites_and_replaces_same_cookie():
    old = (".youtube.com\tTRUE\t/\tTRUE\t0\tSID\told\n"
           ".instagram.com\tTRUE\t/\tTRUE\t0\tsessionid\tig\n")
    new = ".youtube.com\tTRUE\t/\tTRUE\t0\tSID\tnew\n"
    merged = cookie_store.merge_documents(old, new)
    assert "SID\tnew" in merged and "SID\told" not in merged
    assert "sessionid\tig" in merged


def test_put_cookies_merge_flag(client):
    client.delete("/api/media/cookies")
    ig = ".instagram.com\tTRUE\t/\tTRUE\t1900000000\tsessionid\tabc\n"
    yt = ".youtube.com\tTRUE\t/\tTRUE\t1900000000\tSID\txyz\n"
    assert client.put("/api/media/cookies", json={"source": "file", "cookies_text": ig}).status_code == 200
    r = client.put("/api/media/cookies", json={"source": "file", "cookies_text": yt, "merge": True})
    assert sorted(r.json()["domains"]) == [".instagram.com", ".youtube.com"]
    r = client.put("/api/media/cookies", json={"source": "file", "cookies_text": yt})
    assert r.json()["domains"] == [".youtube.com"]          # default still replaces
    client.delete("/api/media/cookies")


# ----------------------------------------------------------------- SSRF guard
def test_fake_ip_range_used_by_proxy_clients_is_allowed(monkeypatch):
    import socket
    monkeypatch.setattr(socket, "getaddrinfo",
                        lambda *a, **k: [(2, 1, 6, "", ("198.18.0.5", 0))])
    assert validate_media_url("https://www.instagram.com/p/x/")
    monkeypatch.setattr(socket, "getaddrinfo",
                        lambda *a, **k: [(2, 1, 6, "", ("10.0.0.5", 0))])
    with pytest.raises(ValidationError):
        validate_media_url("https://www.instagram.com/p/x/")


# ---------------------------------------------------------------------- API
def test_info_for_instagram_profile_url_skips_ytdlp(client, monkeypatch):
    from backend.app.routers import media as router
    monkeypatch.setattr(router, "validate_media_url", lambda u: u)
    monkeypatch.setattr(router.image_service, "lookup_instagram_profile_pic",
                        lambda cfg, u: {"username": u, "full_name": "Nat Geo",
                                        "url": "https://scontent.cdninstagram.com/a.jpg",
                                        "width": 150, "private": False})

    async def boom(*a, **k):
        raise AssertionError("yt-dlp must not run for a profile URL")
    monkeypatch.setattr(router.media_service, "fetch_info", boom)
    r = client.get("/api/media/info", params={"url": "https://www.instagram.com/natgeo/"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["kind"] == "profile_picture" and body["username"] == "natgeo"
    assert "cookies" in body["detail"]           # 150 px -> tells the user how to get more


def test_profile_picture_download_task_saves_the_file(client, monkeypatch):
    from backend.app.routers import media as router
    monkeypatch.setattr(router, "validate_media_url", lambda u: u)
    monkeypatch.setattr(router.image_service, "lookup_instagram_profile_pic",
                        lambda cfg, u: {"username": u, "full_name": "", "width": 1080,
                                        "url": "https://scontent.cdninstagram.com/a.jpg",
                                        "private": False})

    def fake_download(url, dest, stem):
        dest.mkdir(parents=True, exist_ok=True)
        p = dest / f"{stem}.jpg"
        p.write_bytes(b"\xff\xd8\xff fake jpeg")
        return p
    monkeypatch.setattr(router.image_service, "download_image", fake_download)
    r = client.post("/api/media/download", json={"url": "https://www.instagram.com/natgeo/"})
    assert r.status_code == 200, r.text
    task = wait_task(client, r.json()["task_id"])
    assert task["status"] == "completed", task
    assert task["kind"] == "media_image"
    out = task["result"]["outputs"][0]
    assert out["name"].startswith("natgeo - instagram profile picture")


def test_download_defaults_are_source_quality(client, monkeypatch):
    from backend.app.routers import media as router
    captured: dict = {}

    def fake_wrapper(cfg, params):
        captured.update(params)

        async def runner(rec):
            return {}
        return runner
    monkeypatch.setattr(router.media_service, "download_task_wrapper", fake_wrapper)
    monkeypatch.setattr(router, "validate_media_url", lambda u: u)
    assert client.post("/api/media/download",
                       json={"url": "https://example.com/v"}).status_code == 200
    assert captured["prefer_h264"] is False
    assert captured["audio_format"] == "best"
    assert captured["video_format"] == "best"
    assert captured["max_items"] == 1


def test_gallery_downloads_drop_per_item_format_ids(client, monkeypatch):
    from backend.app.routers import media as router
    captured: dict = {}

    def fake_wrapper(cfg, params):
        captured.update(params)

        async def runner(rec):
            return {}
        return runner
    monkeypatch.setattr(router.media_service, "download_task_wrapper", fake_wrapper)
    monkeypatch.setattr(router, "validate_media_url", lambda u: u)
    client.post("/api/media/download", json={
        "url": "https://example.com/v", "max_items": 99,
        "format_ids": {"video": "137", "audio": ""}})
    assert captured["max_items"] == 20 and captured["format_ids"] is None


# ------------------------------------------------------------ static UI speed
def test_static_ui_is_cached_and_compressed(client):
    from backend.app.main import _DIST
    if not (_DIST / "index.html").exists():
        pytest.skip("UI not built")
    assets = sorted((_DIST / "assets").glob("*.js"))
    r = client.get(f"/assets/{assets[0].name}", headers={"Accept-Encoding": "gzip"})
    assert r.status_code == 200
    assert "immutable" in r.headers["cache-control"]
    assert r.headers.get("content-encoding") == "gzip"
    r = client.get("/", headers={"Accept-Encoding": "gzip"})
    assert r.headers["cache-control"] == "no-cache"
