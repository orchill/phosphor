"""Site detection for the media downloader.

yt-dlp already knows hundreds of sites; this module only adds what phosphor
needs on top: a short site key (for tailored error text and defaults) and the
recognition of Instagram *profile* URLs, which yt-dlp cannot download.
"""
from __future__ import annotations

import re
from urllib.parse import urlparse

# site key -> registrable domains (subdomains match too)
_SITES: dict[str, tuple[str, ...]] = {
    "youtube": ("youtube.com", "youtu.be", "youtube-nocookie.com"),
    "reddit": ("reddit.com", "redd.it"),
    "twitter": ("twitter.com", "x.com", "t.co", "vxtwitter.com", "fxtwitter.com"),
    "instagram": ("instagram.com", "instagr.am"),
    "tiktok": ("tiktok.com",),
}

SITE_LABELS = {
    "youtube": "YouTube",
    "reddit": "Reddit",
    "twitter": "X / Twitter",
    "instagram": "Instagram",
    "tiktok": "TikTok",
}

# Domains whose cookies help for each site (used for the cookie hints).
COOKIE_DOMAINS = {
    "youtube": ".youtube.com",
    "reddit": ".reddit.com",
    "twitter": ".x.com",
    "instagram": ".instagram.com",
    "tiktok": ".tiktok.com",
}

# Social sites whose posts can hold several videos / images (carousels,
# multi-media tweets, reddit galleries). Everywhere else a playlist URL only
# ever downloads its first entry.
GALLERY_SITES = frozenset({"instagram", "twitter", "reddit", "tiktok"})
MAX_GALLERY_ITEMS = 20

# First path segments on instagram.com that are not user profiles.
_IG_RESERVED = frozenset({
    "p", "reel", "reels", "tv", "stories", "explore", "accounts", "direct",
    "about", "legal", "developer", "web", "api", "oauth", "challenge",
    "lite", "s", "emails", "directory", "ar", "nametag", "session",
})
_IG_USER_RE = re.compile(r"^[A-Za-z0-9._]{1,30}$")


def _host(url: str) -> str:
    try:
        return (urlparse(url).hostname or "").lower().rstrip(".")
    except ValueError:
        return ""


def host_matches(host: str, domains: tuple[str, ...]) -> bool:
    return any(host == d or host.endswith("." + d) for d in domains)


def detect_site(url: str) -> str:
    """'youtube' | 'reddit' | 'twitter' | 'instagram' | 'tiktok' | ''."""
    host = _host(url)
    for key, domains in _SITES.items():
        if host_matches(host, domains):
            return key
    return ""


def instagram_profile_username(url: str) -> str | None:
    """`https://instagram.com/natgeo/` -> 'natgeo'; posts/reels/stories -> None."""
    try:
        parts = urlparse(url)
    except ValueError:
        return None
    if not host_matches((parts.hostname or "").lower(), _SITES["instagram"]):
        return None
    segs = [s for s in parts.path.split("/") if s]
    if not segs:
        return None
    first = segs[0]
    if first.lower() in _IG_RESERVED:
        return None
    if len(segs) > 1 and segs[1].lower() not in ("", "reels", "tagged", "feed", "guide"):
        # /<user>/p/<code>/ style post URLs belong to yt-dlp
        return None
    return first if _IG_USER_RE.match(first) else None


def is_collection_extractor(extractor_key: str) -> bool:
    """True for extractors that return a profile/channel/playlist listing
    rather than the media of one post."""
    k = (extractor_key or "").lower()
    return any(w in k for w in ("tab", "playlist", "user", "channel", "profile",
                                "feed", "search", "hashtag", "collection",
                                "likes", "favorites", "saved", "series"))
