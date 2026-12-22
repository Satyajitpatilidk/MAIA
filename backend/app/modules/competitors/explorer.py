"""Local website exploration. No live application schema changes."""
import hashlib
from collections import Counter
import json
import re
import sqlite3
import time
import uuid
from contextlib import closing, contextmanager
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit, urlunsplit, unquote

import httpx
from fastapi import HTTPException

from app.modules.identity.keyring import runtime_keys
from app.modules.files.storage import storage_root
from app.modules.competitors import linkedin_profiles
from app.modules.companies.sources import check_approved_website
from app.modules.competitors.discovery_provider import DiscoverySettings
from app.modules.chat.providers import _gemini_model_id

CATEGORIES = {
    "Pricing": "pric|plans|cost",
    "Products": "product|solution|feature|manufactur|/app/",
    "Customers": "customer|case-stud|testimonial",
    "Industries": "industr|sector|vertical",
    "Services": "service|implementation|consulting|support",
    "Partners": "partner|reseller|alliance",
    "Careers": "career|hiring|/jobs",
    "Company": "about|contact|company|mission|vision",
    "Campaigns": "campaign|promotion|webinar|discount|free-trial",
    "Legal": "privacy|terms-of|legal|cookie",
    "Content": "blog|news|resource",
}
BLOCKED = re.compile(r"(^|[/=?&])(login|logout|sign-?in|sign-?out|cart|checkout|delete|unsubscribe|password|admin|register)([/=?&.]|$)|\.(zip|jpg|png|gif|svg|webp|css|js|docx?|xlsx?|mp4)(\?|$)", re.I)


def canonical(raw, base):
    try:
        if not isinstance(raw, str) or len(raw) > 2000 or re.search(r"[\x00-\x20\\]", raw.strip()):
            return None
        u = urlsplit(urljoin(base, raw.strip()))
        root = urlsplit(base)
        host = u.hostname or ""
        if (u.scheme not in ("https", "http") or u.username is not None or u.port is not None
                or not re.fullmatch(r"[a-z0-9.-]+\.[a-z]{2,}", host)
                or host.removeprefix("www.") != (root.hostname or "").removeprefix("www.")
                or (root.scheme == "https" and u.scheme != "https")
                or BLOCKED.search(unquote(u.path + "?" + u.query))):
            return None
        query = "&".join(x for x in u.query.split("&") if not x.lower().startswith(("utm_", "gclid=", "fbclid=")))
        url = urlunsplit((u.scheme, host, u.path or "/", query, ""))
        return url if len(url) <= 2000 else None
    except ValueError:
        return None


class Navigation(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = {}
        self.headings = []
        self.zone = "body"
        self.anchor = self.heading = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in ("header", "nav", "footer"):
            self.zone = tag
        if tag == "a" and attrs.get("href"):
            self.anchor = [attrs["href"], attrs.get("aria-label") or ""]
        if tag == "img" and self.anchor:
            self.anchor[1] += attrs.get("alt") or ""
        if re.fullmatch("h[1-6]", tag):
            self.heading = []

    def handle_data(self, data):
        if self.anchor:
            self.anchor[1] += data
        if self.heading is not None:
            self.heading.append(data)

    def handle_endtag(self, tag):
        if tag in ("header", "nav", "footer"):
            self.zone = "body"
        if tag == "a" and self.anchor:
            href, label = self.anchor
            self.links.setdefault(href, (" ".join(label.split())[:150], self.zone))
            self.anchor = None
        if self.heading is not None and re.fullmatch("h[1-6]", tag):
            self.headings.append(" ".join(self.heading).strip()[:250])
            self.heading = None


def store_path():
    return storage_root() / "website-explorer.sqlite3"


@contextmanager
def store(key, write=False):
    path = store_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path, timeout=12)) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS sessions (key TEXT PRIMARY KEY, body TEXT)")
        db.execute("CREATE TABLE IF NOT EXISTS versions (key TEXT, id TEXT PRIMARY KEY, content TEXT)")
        db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        row = db.execute("SELECT body FROM sessions WHERE key=?", (key,)).fetchone()
        state = json.loads(row[0]) if row else dict(pages={}, history=[], reports=[], active=None)
        if state["active"] and time.time() - state["active"]["heartbeat"] > 180:
            for page in state["pages"].values():
                if page["status"] in ("Queued", "Running"):
                    page.update(status="Failed", error="Interrupted. Select to retry.")
            state["active"] = None
        yield state, db
        if write:
            db.execute("INSERT OR REPLACE INTO sessions VALUES (?,?)", (key, json.dumps(state)))


def page_for(url, depth, label="", zone="manual"):
    cat = "PDF" if urlsplit(url).path.lower().endswith(".pdf") else next((c for c, pattern in CATEGORIES.items() if re.search(pattern, url+" "+label, re.I)), "Other")
    return dict(url=url, label=label or urlsplit(url).path, category=cat, depth=depth,
                parents=[], zone=zone, status="Discovered", versions=[], error="")


def queue(state, urls, refresh):
    pages = state["pages"]
    if state["active"]:
        raise HTTPException(409, "A batch is already running.")
    started = any(p["depth"] == 0 and p["versions"] for p in pages.values())
    if not started and len(urls) != 1:
        raise HTTPException(422, "Collect one landing page first.")
    if len(set(pages).union(urls)) > 2000:
        raise HTTPException(409, "This workspace has reached its 2,000 page discovery limit.")
    for url in urls:
        page = pages.setdefault(url, page_for(url, int(started)))
        if page["depth"] > 4:
            raise HTTPException(422, "Depth limit reached.")
        if page["versions"] and not refresh and page["status"] != "Failed":
            raise HTTPException(409, "Use Refresh to collect an existing page again.")
        page.update(status="Queued", error="")
    if sum(bool(p["versions"]) or p["status"] == "Queued" for p in pages.values()) > 100:
        raise HTTPException(409, "This workspace has reached its 100 page limit.")
    batch = uuid.uuid4().hex
    state["active"] = dict(id=batch, heartbeat=time.time(), total=len(urls), done=0)
    return batch


def changes(previous, current):
    def lines(body):
        return Counter(" ".join(line.split()) for line in body.splitlines() if line.strip())

    old, new = lines(previous), lines(current)
    def sample(delta):
        return [line[:400] for line in list(delta.elements())[:10]]
    return {"added": sample(new - old), "removed": sample(old - new)}


def collect(key, batch, urls, authorize, safe_http=False, scheduled=False):
    for url in urls:
        with store(key, True) as (state, _):
            if (state["active"] or {}).get("id") != batch:
                return
            state["pages"][url]["status"] = "Running"
            state["active"]["heartbeat"] = time.time()
        provider, error, content = "", "", None
        nav = Navigation()
        transient = False
        try:
            for attempt in range(3):
                authorize(url)
                extra = {}
                status, provider, title, content = check_approved_website(url, navigation=extra, safe_http=safe_http)
                if status == "HEALTHY" and content:
                    nav.feed(extra.get("html", ""))
                    for href in extra.get("links", []):
                        if isinstance(href, str):
                            nav.links.setdefault(href, ("", "link"))
                    break
                transient = status == "UNAVAILABLE" or content in (
                    "DNS_LOOKUP_FAILED", "REQUEST_TIMEOUT", "FIRECRAWL_RATE_LIMITED", "HTTP_429", "FIRECRAWL_HTTP_503")
                error = content or "No readable content"
                if error not in ("DNS_LOOKUP_FAILED", "REQUEST_TIMEOUT", "FIRECRAWL_RATE_LIMITED", "HTTP_429", "FIRECRAWL_HTTP_503") or attempt == 2:
                    break
                time.sleep(2 ** attempt)
            if status == "HEALTHY" and content:
                authorize(url)
                error = ""
        except HTTPException as exc:
            error = str(exc.detail)
        except Exception:
            transient = True
            error = "Could not verify access or read the page. Check the connection and retry."
        with store(key, True) as (state, db):
            if (state["active"] or {}).get("id") != batch:
                return
            pages = state["pages"]
            page = pages[url]
            now = time.time()
            page.update(status="Failed" if error else "Collected", error=error)
            if not error:
                digest = hashlib.sha256(content.encode()).hexdigest()
                previous = page["versions"][0] if page["versions"] else None
                changed = previous is not None and previous["hash"] != digest
                delta = None
                if changed:
                    prior = db.execute("SELECT content FROM versions WHERE key=? AND id=?",
                                       (key, previous["id"])).fetchone()[0]
                    delta = changes(prior, content)
                vid = uuid.uuid4().hex
                db.execute("INSERT INTO versions VALUES (?,?,?)", (key, vid, content))
                page["versions"].insert(0, dict(id=vid, at=now, provider=provider, hash=digest,
                                               title=title, headings=nav.headings[:80], delta=delta))
                profiles = set(linkedin_profiles.links_in_text(content))
                profiles.update(filter(None, map(linkedin_profiles.normalize, nav.links)))
                page["versions"][0]["linkedin_companies"] = sorted(profiles)[:10]
                page["label"] = title or page["label"]
                if page["depth"] < 4:
                    for href, (label, zone) in nav.links.items():
                        child = canonical(href, url)
                        if not child or child == url or (len(pages) >= 2000 and child not in pages):
                            continue
                        link = pages.setdefault(child, page_for(child, page["depth"]+1, label, zone))
                        link["depth"] = min(link["depth"], page["depth"]+1)
                        if url not in link["parents"]:
                            link["parents"].append(url)
            monitor = page.get("monitor")
            if scheduled and monitor:
                if error.startswith("Website or approval"):
                    page.pop("monitor", None)
                else:
                    delay = monitor["days"] * 86400
                    if error and transient:
                        retries = monitor.get("retries", 0)
                        if retries < 3:
                            delay = (900, 3600, 14400)[retries]
                            monitor["retries"] = retries + 1
                        else:
                            monitor.pop("retries", None)
                    else:
                        if not error:
                            monitor["last_success"] = now
                        monitor.pop("retries", None)
                    monitor["next"] = now + delay
            state["history"].insert(0, dict(batch=batch, url=url, at=now, provider=provider,
                                            scheduled=scheduled, changed=not error and changed,
                                            status=page["status"], error=error))
            state["active"]["done"] += 1
            state["active"]["heartbeat"] = now
            if state["active"]["done"] == len(urls):
                state["active"] = None


def analysis_model():
    settings = runtime_keys(DiscoverySettings())
    return _gemini_model_id(settings.DEFAULT_LLM_MODEL or settings.LLM_MODEL or "gemini-3.1-flash-lite")


def gemini(task, data, *, schema=None):
    settings = runtime_keys(DiscoverySettings())
    key = settings.GEMINI_API_KEY.get_secret_value().strip()
    if not key:
        raise HTTPException(409, "Gemini is unavailable. You can still collect pages.")
    model = analysis_model()
    from app.modules.brand_intelligence.evaluation import begin_call, record_usage
    metric = begin_call(model, "review" if isinstance(data,dict) and "drafts" in data else "score")
    config = {"responseMimeType": "application/json"}
    if metric is not None:
        config["maxOutputTokens"] = min(16000, 2048 + 950*len(data.get("items", data.get("drafts", {}))) + 180*sum(len(d["sentences"]) for d in data.get("drafts", {}).values()))
    if schema:
        config["responseSchema"] = schema
    try:
        result = httpx.post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                            headers={"x-goog-api-key": key}, timeout=60,
                            json={"systemInstruction": {"parts": [{"text": task}]},
                                  "contents": [{"parts": [{"text": json.dumps(data)}]}],
                                  "generationConfig": config})
        result.raise_for_status()
        response = result.json()
        record_usage(metric,response)
        payload = json.loads(response["candidates"][0]["content"]["parts"][0]["text"])
        # Gemini may emit the array directly despite the requested JSON envelope.
        items = payload.get("items") if isinstance(payload, dict) else payload
        if isinstance(items, list):
            return [i for i in items[:30] if isinstance(i, dict)]
    except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError):
        pass
    raise HTTPException(503, "Gemini could not complete this request. Saved pages are available for retry.")
