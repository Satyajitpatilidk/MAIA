"""Read-only research previews. Only user inputs and operational status enter the graph."""
from __future__ import annotations

import base64
from datetime import UTC, datetime
import hmac
import math
import re
import time
from typing import Literal
from uuid import uuid4

import httpx
from cryptography.fernet import Fernet, InvalidToken
from fastapi import HTTPException
from pydantic import BaseModel, Field
from redis import Redis, RedisError
from sqlalchemy import select

from app.modules.identity.keyring import runtime_keys
from app.api.v1.deps import has_feature_permission
from app.core.config import get_settings
from app.db.revision13.models import CompanyContext, ResearchAgentAvailability, ResearchJob, UserAccount
from app.modules.competitors.discovery_provider import DiscoverySettings
from app.modules.opportunities.connectors import reddit_listing, reddit_read
from app.modules.opportunities.previews import PreviewSearch, discussion_link, search_discussions
from app.modules.research.schemas import RedditSelection

TTL = 180
PREFIX = "misa:research:reddit:"
LIMITED = "Reddit search budget exhausted. Try again later."
UNAVAILABLE = "Reddit previews temporarily unavailable. Check the provider and volatile Redis."
AUTH = "Reddit authentication failed. Ask the administrator to check OAuth credentials."


def cipher(settings, key):
    # Bind every short-lived payload to its scope. Redis command logs see ciphertext only.
    secret = hmac.digest(settings.JWT_SECRET_KEY.encode(), key.encode(), "sha256")
    return Fernet(base64.urlsafe_b64encode(secret))


class PreviewError(RuntimeError):
    """Only fixed public messages may cross the graph boundary."""


class Removed(PreviewError):
    """An inaccessible post invalidates the temporary sample as a whole."""


class Item(BaseModel):
    ref: str
    url: str
    subreddit: str
    title: str = ""
    body: str = ""
    published: datetime | None = None
    score: int | None = None
    comment_count: int | None = None
    parent: str | None = None


class Preview(BaseModel):
    provider: Literal["native", "exa"]
    items: list[Item] = Field(max_length=30)
    coverage: str
    expires: int


def permitted(db, actor):
    return actor and actor.is_active and all(has_feature_permission(db, actor, feature, action)
        for feature, action in (("research", "read"), ("research", "start"), ("company_context", "read"),
                                ("opportunities", "read"), ("opportunities", "discover")))


def providers(settings, db=None, actor=None):
    discovery = runtime_keys(DiscoverySettings())
    forbidden = actor is not None and not permitted(db, actor)
    configured = {
        "native": bool(settings.RESEARCH_REDDIT_CLIENT_ID.strip()
                       and settings.RESEARCH_REDDIT_CLIENT_SECRET.get_secret_value().strip()
                       and settings.OPPORTUNITY_REDDIT_AGENT.strip()),
        "exa": discovery.DISCOVERY_PROVIDER == "exa" and bool(discovery.EXA_API_KEY.get_secret_value().strip()),
    }
    override = db.get(ResearchAgentAvailability, "reddit") if db is not None else None
    result = []
    for key, label in (("native", "Reddit Data API"), ("exa", "Exa · indexed Reddit posts")):
        if forbidden:
            reason = "Research and opportunity discovery permissions required."
        elif not configured[key]:
            reason = "Provider credentials not configured."
        elif not getattr(settings, f"RESEARCH_REDDIT_{key.upper()}_AUTHORIZED"):
            reason = "Awaiting commercial authorization for transient research previews."
        elif not settings.RESEARCH_REDDIT_ENABLED or (override and not override.is_enabled):
            reason = "Disabled by administrator."
        elif not settings.RESEARCH_REDDIT_QPM or not settings.RESEARCH_REDDIT_VOLATILE_URL.get_secret_value():
            reason = "Request budget or volatile preview store not configured."
        else:
            reason = None
        result.append(dict(key=key, label=label, available=reason is None, reason=reason))
    return result


def volatile(settings):
    # Never put previews in the Celery broker, a snapshot, or a replicated cache.
    try:
        cache = Redis.from_url(settings.RESEARCH_REDDIT_VOLATILE_URL.get_secret_value(),
                               decode_responses=True, socket_connect_timeout=2, socket_timeout=2)
        replication = cache.info("replication")
        if (cache.config_get("save").get("save") != "" or cache.config_get("appendonly").get("appendonly") != "no"
                or replication.get("role") != "master" or replication.get("connected_slaves") != 0):
            raise PreviewError(UNAVAILABLE)
        return cache
    except (RedisError, ValueError, TypeError):
        raise PreviewError(UNAVAILABLE) from None


def reserve(cache, settings, provider):
    # Atomic sliding minute shared by HTTP workers, Celery and interactive thread reads.
    allowed = cache.eval("""
        local now = redis.call('TIME')
        local ms = now[1]*1000 + math.floor(now[2]/1000)
        if redis.call('EXISTS', KEYS[2]) == 1 then return 0 end
        redis.call('ZREMRANGEBYSCORE', KEYS[1], '-inf', ms-60000)
        if redis.call('ZCARD', KEYS[1]) >= tonumber(ARGV[1]) then return 0 end
        redis.call('ZADD', KEYS[1], ms, ARGV[2])
        redis.call('EXPIRE', KEYS[1], 61)
        return 1
    """, 2, PREFIX + provider + ":usage", PREFIX + provider + ":blocked",
        settings.RESEARCH_REDDIT_QPM, uuid4().hex)
    if not allowed:
        raise PreviewError(LIMITED)


def token(client, settings, cache, agent):
    # A shared short-lived token and lock avoid refresh bursts after expiry.
    key = PREFIX + "oauth:" + settings.RESEARCH_REDDIT_CLIENT_ID
    box = cipher(settings, key)

    def cached():
        encrypted = cache.get(key)
        if not encrypted:
            return None
        try:
            return box.decrypt(encrypted.encode()).decode()
        except InvalidToken:
            return None

    value = cached()
    if not value:
        with cache.lock(key + ":renew", timeout=20, blocking_timeout=3):
            value = cached()
            if not value:
                reserve(cache, settings, "native")
                response = client.post("https://www.reddit.com/api/v1/access_token",
                    auth=(settings.RESEARCH_REDDIT_CLIENT_ID, settings.RESEARCH_REDDIT_CLIENT_SECRET.get_secret_value()),
                    headers={"User-Agent": agent}, data={"grant_type": "client_credentials"})
                check_response(response, cache)
                data = response.json()
                value = data.get("access_token")
                if not isinstance(value, str) or not value or data.get("token_type", "").lower() != "bearer":
                    raise PreviewError(AUTH)
                lifetime = int(data["expires_in"])
                if lifetime <= 0:
                    raise PreviewError(AUTH)
                if lifetime > 30:
                    cache.set(key, box.encrypt(value.encode()).decode(), ex=lifetime - 30)
    return key, value


def check_response(response, cache):
    if response.status_code == 429 or float(response.headers.get("X-Ratelimit-Remaining", "1")) < 1:
        delay = max(1, math.ceil(float(response.headers.get("Retry-After", "0"))),
                    math.ceil(float(response.headers.get("X-Ratelimit-Reset", "60"))))
        cache.eval("""
            if redis.call('TTL',KEYS[1]) < tonumber(ARGV[1]) then
                redis.call('SET',KEYS[1],'1','EX',ARGV[1])
            end
        """, 1, PREFIX + "native:blocked", delay)
    if response.status_code == 429:
        raise PreviewError(LIMITED)
    if response.status_code in (400, 401):
        raise PreviewError(AUTH)
    if response.status_code in (403, 404, 410):
        raise Removed("Reddit resource unavailable or access denied.")
    response.raise_for_status()


def native_get(settings, cache, url, params, active):
    agent = settings.OPPORTUNITY_REDDIT_AGENT
    with httpx.Client(timeout=4, follow_redirects=False) as client:
        for attempt in range(2):
            active()
            key, value = token(client, settings, cache, agent)
            active()
            reserve(cache, settings, "native")
            try:
                response = reddit_read(client, url, params, value, agent)
            except httpx.TimeoutException:
                if attempt:
                    raise
                time.sleep(.25)
                continue
            if response.status_code == 401:
                current = cache.get(key)
                if current and cipher(settings, key).decrypt(current.encode()).decode() == value:
                    cache.eval("if redis.call('GET',KEYS[1])==ARGV[1] then return redis.call('DEL',KEYS[1]) end",
                               1, key, current)
                if not attempt:
                    continue
            if response.status_code in (502, 503, 504) and not attempt:
                time.sleep(.25)
                continue
            check_response(response, cache)
            return response.json()
    raise PreviewError(UNAVAILABLE)


def normalize(children, community="", thread=None):
    # Exclude identity, inaccessible content, malformed links and unrelated branches.
    items = []
    seen = set()
    def visit(nodes, parent, depth):
        for node in nodes:
            if len(items) >= (30 if thread else 10) or depth > 4:
                return
            kind = "t1" if thread else "t3"
            if node.get("kind") != kind:
                continue
            row = node["data"]
            ref = row["name"]
            sub = row["subreddit"]
            body = row.get("body" if thread else "selftext") or ""
            if (not re.fullmatch(kind + "_[a-z0-9]+", ref) or ref in seen
                    or not re.fullmatch("[a-zA-Z0-9_]{2,21}", sub)
                    or (community and sub.lower() != community.lower())
                    or row.get("subreddit_type") != "public" or row.get("over_18")
                    or row.get("removed_by_category") or row.get("author") == "[deleted]"
                    or body in ("[deleted]", "[removed]") or row.get("title") in ("[deleted]", "[removed]")
                    or (thread and (row.get("link_id") != thread or row.get("parent_id") != parent))):
                continue
            post = (thread or ref)[3:]
            suffix = f"_/{ref[3:]}/" if thread else ""
            url = f"https://www.reddit.com/r/{sub}/comments/{post}/{suffix}"
            if not thread:
                try:
                    if discussion_link("https://www.reddit.com" + row["permalink"]).lower() != url.lower():
                        continue
                except HTTPException:
                    continue
            seen.add(ref)
            items.append(Item(ref=ref, url=url, subreddit=sub, title=(row.get("title") or "")[:300],
                body=body[:2000], published=datetime.fromtimestamp(row["created_utc"], UTC),
                score=None if row.get("score_hidden") else row.get("score"),
                comment_count=row.get("num_comments"), parent=parent))
            if thread and isinstance(row.get("replies"), dict):
                visit(row["replies"]["data"]["children"], ref, depth + 1)
    visit(children, thread, 1)
    return items


def collect(selection, settings, cache, active, post=None):
    active()
    if selection.provider == "exa":
        if post:
            raise PreviewError("Indexed previews do not support comment threads.")
        reserve(cache, settings, "exa")
        try:
            cards = search_discussions(PreviewSearch(phrase=selection.query, community=selection.subreddit,
                                                    period="all"), datetime.now(UTC))
        except HTTPException as exc:
            if exc.status_code == 429:
                cache.set(PREFIX + "exa:blocked", "1", ex=60)
                raise PreviewError("Exa credits or search limit reached.") from None
            raise PreviewError("Indexed Reddit search temporarily unavailable.") from None
        items = [Item(ref="t3_" + card["url"].split("/comments/")[1].strip("/"),
                      url=card["url"], title=card["title"], body=card["snippet"],
                      subreddit=card["community"].removeprefix("r/"), published=card["published"])
                 for card in cards]
        coverage = "Up to 10 indexed posts. Dates and snippets may be missing. Exa credits apply."
    elif post:
        data = native_get(settings, cache, "https://oauth.reddit.com/comments/" + post.ref[3:],
                          {"limit": 30, "depth": 4}, active)
        roots = normalize(data[0]["data"]["children"], post.subreddit)
        if not roots or roots[0].ref != post.ref:
            raise Removed("This post is no longer available.")
        items = normalize(data[1]["data"]["children"], post.subreddit, post.ref)
        coverage = "Partial thread, up to 30 comments and four levels. Hidden branches omitted."
    else:
        source = "r/" + selection.subreddit if selection.subreddit else ""
        url, params = reddit_listing(source, "search" if selection.query else "new", 10, selection.query)
        if selection.query:
            params["type"] = "link"
        params["raw_json"] = 1
        data = native_get(settings, cache, url, params, active)
        items = normalize(data["data"]["children"], selection.subreddit)
        coverage = "One page of up to 10 recent public posts. Filtered sample, not complete history."
    active()
    return Preview(provider=selection.provider, items=items, coverage=coverage, expires=int(time.time()) + TTL)



def preview_key(job, iteration_id):
    return f"{PREFIX}preview:{job.owner_user_id}:{job.company_context_id}:{job.id}:{iteration_id}"


def authorize(db, actor, job, selection, settings):
    if not actor or actor.id != job.owner_user_id or not db.scalar(select(CompanyContext.id).where(
            CompanyContext.id == job.company_context_id, CompanyContext.owner_user_id == actor.id)):
        raise PreviewError("Company access unavailable.")
    if job.stop_requested or job.status == "STOPPED":
        raise PreviewError("Research stopped.")
    state = next(p for p in providers(settings, db, actor) if p["key"] == selection.provider)
    if not state["available"]:
        raise PreviewError(state["reason"])


def run(context, factory):
    from app.db.session import session_scope
    from app.modules.research.agents import AgentUnavailable, AgentResult

    try:
        settings = get_settings()
        selection = RedditSelection.model_validate((context.job.context_snapshot or {}).get("reddit"))
        if context.task.permitted_sources != ["reddit:" + selection.provider]:
            raise PreviewError("Reddit provider outside the approved research scope.")
        deadline = time.monotonic() + context.task.timeout_seconds

        def active():
            with session_scope(factory) as db:
                job = db.get(ResearchJob, context.job.id)
                if (not job or job.owner_user_id != context.owner_user_id or time.monotonic() >= deadline
                        or job.pause_requested or job.current_iteration != context.job.current_iteration):
                    raise PreviewError("Reddit collection interrupted.")
                authorize(db, db.get(UserAccount, context.owner_user_id), job, selection, settings)

        active()
        cache = volatile(settings)
        preview = collect(selection, settings, cache, active)
        # Only this expiring handoff contains results. Never emit findings or raw provider data.
        key = preview_key(context.job, context.task.iteration_id)
        encrypted = cipher(settings, key).encrypt(preview.model_dump_json().encode())
        cache.set(key, encrypted.decode(), ex=TTL)
        return AgentResult(is_simulated=False, limitations=[preview.coverage])
    except PreviewError as exc:
        raise AgentUnavailable(str(exc)) from None
    except (RedisError, InvalidToken, httpx.HTTPError, ValueError, KeyError, TypeError, IndexError,
            AttributeError, OverflowError, OSError):
        raise AgentUnavailable(UNAVAILABLE) from None
