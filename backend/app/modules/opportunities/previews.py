"""On-demand discussion previews from the web index. No Reddit requests or storage."""
import re
from datetime import UTC, datetime, timedelta
from html import unescape
from typing import Literal
from urllib.parse import urlsplit

import httpx
from fastapi import HTTPException
from pydantic import Field, model_validator

from app.modules.identity.keyring import runtime_keys
from app.modules.competitors.discovery_provider import DiscoverySettings
from .discovery import Strict


def discussion_link(raw: str) -> str:
    """Accept only Reddit discussion permalinks. Never fetch user-supplied URLs."""
    invalid = HTTPException(422, "Paste a Reddit post or comment link, not a profile or search page.")
    try:
        url = urlsplit(raw)
    except ValueError:
        raise invalid
    if url.scheme != "https":
        raise invalid
    host = url.netloc.lower()
    if host == "redd.it" and re.fullmatch(r"/[a-z0-9]+/?", url.path, re.I):
        return "https://www.reddit.com/comments/" + url.path.strip("/").lower() + "/"
    if host not in {"reddit.com", "www.reddit.com", "old.reddit.com", "new.reddit.com", "m.reddit.com"}:
        raise invalid
    if re.fullmatch(r"/r/[a-z0-9_]{2,21}/s/[a-z0-9]+/?", url.path, re.I):
        return "https://www.reddit.com" + url.path.rstrip("/") + "/"
    match = re.fullmatch(
        r"(/r/[a-z0-9_]{2,21})?/comments/([a-z0-9]+)(?:/[\w%.-]+(?:/([a-z0-9]+))?)?/?",
        url.path, re.I,
    )
    if not match:
        raise invalid
    community, post, comment = match.groups()
    suffix = f"_/{comment.lower()}/" if comment else ""
    return f"https://www.reddit.com{community or ''}/comments/{post.lower()}/{suffix}"


class PreviewSearch(Strict):
    phrase: str = Field(default="", max_length=512)
    community: str = Field(default="", pattern=r"^(?:[a-zA-Z0-9_]{2,21})?$")
    kind: Literal["posts", "comments"] = "posts"
    period: Literal["hour", "6h", "12h", "day", "week", "month", "year", "all"] = "week"
    order: Literal["new", "relevance"] = "new"

    @model_validator(mode="after")
    def validate_scope(self):
        if not self.phrase and not self.community:
            raise ValueError("Enter a search phrase or a subreddit.")
        return self


def _plain(value, limit):
    if not isinstance(value, str):
        return ""
    text = " ".join(re.sub(r"<[^>]*>", " ", unescape(value)).split())
    return text if len(text) <= limit else text[:limit-1].rstrip() + "…"


def _published(value):
    if not isinstance(value, str):
        return None
    try:
        date = datetime.fromisoformat(value)
        return date.astimezone(UTC) if date.tzinfo else date.replace(tzinfo=UTC)
    except (ValueError, OverflowError):
        return None


def _cards(rows, search, start, now):
    seen = set()
    cards = []
    for row in rows[:10]:
        if not isinstance(row, dict) or not isinstance(row.get("url"), str):
            continue
        try:
            url = discussion_link(row["url"])
        except HTTPException:
            continue
        path = urlsplit(url).path
        if "/comments/" not in path or "/s/" in path:
            continue
        community, key = path.split("/comments/", 1)
        community = community.lstrip("/")
        if search.community and community.casefold() != "r/" + search.community.casefold():
            continue
        is_comment = "/_/" in key
        if (search.kind == "comments") != is_comment or key in seen:
            continue
        date = _published(row.get("publishedDate"))
        if (date and date > now) or (start and (not date or date < start)):
            continue
        seen.add(key)
        highlights = row.get("highlights")
        snippet = ""
        if isinstance(highlights, list):
            snippet = next((s for h in highlights if (s := _plain(h, 240))), "")
        cards.append({
            "url": url, "community": community or "Reddit",
            "kind": "Comment" if is_comment else "Post", "published": date,
            "title": _plain(row.get("title"), 160) or "Reddit discussion",
            "snippet": snippet or _plain(row.get("description"), 240),
        })
    if search.order == "new":
        cards.sort(key=lambda card: card["published"] or datetime.min.replace(tzinfo=UTC), reverse=True)
    return cards


def search_discussions(search: PreviewSearch, now: datetime):
    settings = runtime_keys(DiscoverySettings())
    key = settings.EXA_API_KEY.get_secret_value().strip()
    if settings.DISCOVERY_PROVIDER != "exa" or not key:
        raise HTTPException(503, "Exa web search is unavailable. Open the search on Reddit.")
    hours = {"hour": 1, "6h": 6, "12h": 12, "day": 24, "week": 168, "month": 720, "year": 8760}
    start = now - timedelta(hours=hours[search.period]) if search.period in hours else None
    domain = "reddit.com"
    if search.community:
        domain += f"/r/{search.community}/comments/"
    query = search.phrase or f"Recent discussions in r/{search.community}"
    if search.kind == "comments":
        query = "Reddit comment permalinks about " + query
    payload = {
        "query": query, "type": "auto", "includeDomains": [domain],
        "numResults": 10, "contents": {"highlights": True},
    }
    if start:
        payload.update(startPublishedDate=start.isoformat(), endPublishedDate=now.isoformat())
    try:
        response = httpx.post(
            "https://api.exa.ai/search", headers={"x-api-key": key}, json=payload,
            timeout=15, follow_redirects=False,
        )
        if response.status_code in (402, 429):
            raise HTTPException(429, "Exa credits or request limit reached. Try the direct Reddit search.")
        response.raise_for_status()
        data = response.json()
        if not isinstance(data, dict) or not isinstance(data.get("results"), list):
            raise ValueError("Missing search results")
    except httpx.TimeoutException:
        raise HTTPException(504, "Web search timed out. Try again or open Reddit.") from None
    except (httpx.HTTPError, ValueError):
        raise HTTPException(502, "Web search failed. Try again or open Reddit.") from None
    return _cards(data["results"], search, start, now)
