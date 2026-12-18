"""Read-only, bounded public conversation adapters. Never follow supplied URLs."""
import re
from itertools import zip_longest
from datetime import UTC, datetime, timedelta

import httpx


def availability(settings):
    if getattr(settings, "OPPORTUNITY_BROWSER_ONLY", False):
        return {"Reddit": False, "X": False}
    return {
        "Reddit": bool(settings.OPPORTUNITY_REDDIT_ENABLED and settings.OPPORTUNITY_REDDIT_AGENT
                       and settings.OPPORTUNITY_REDDIT_TOKEN.get_secret_value().strip()),
        "X": bool(settings.OPPORTUNITY_X_ENABLED and settings.OPPORTUNITY_X_TOKEN.get_secret_value().strip()),
    }


def reddit_listing(source, path, limit, phrase="", after=None):
    # Both workflows use the same fixed origin and Reddit listing parameters.
    if (source and not re.fullmatch(r"r/[A-Za-z0-9_]{2,21}", source)) or path not in {"search", "new", "comments"}:
        raise ValueError("Invalid Reddit listing")
    url = "https://oauth.reddit.com/" + (source + "/" if source else "") + path
    params = {"limit": limit}
    if after:
        params["after"] = after
    if phrase:
        params.update(q=phrase, sort="new", restrict_sr="true" if source else "false")
    return url, params


def reddit_read(client, url, params, bearer, agent):
    # Reject arbitrary hosts, redirects and write operations even if the token permits them.
    if not re.fullmatch(r"https://oauth\.reddit\.com/(?:(?:r/[A-Za-z0-9_]{2,21}/)?(?:new|search|comments)|comments/[a-z0-9]+)", url):
        raise ValueError("Unsupported Reddit read operation")
    return client.get(url, params=params, headers={"Authorization": "Bearer " + bearer, "User-Agent": agent},
                      follow_redirects=False)


def reddit(client, settings, source, config, warnings, phrase=""):
    bearer = settings.OPPORTUNITY_REDDIT_TOKEN.get_secret_value()
    feeds = [("search", "Post")] if phrase else [("new", "Post"), ("comments", "Comment")]
    for path, kind in feeds:
        if kind not in config.kinds and not (kind == "Comment" and "Reply" in config.kinds):
            continue
        after = None
        for _ in range(2):
            url, params = reddit_listing(source, path, config.limit, phrase, after)
            response = reddit_read(client, url, params, bearer, settings.OPPORTUNITY_REDDIT_AGENT)
            response.raise_for_status()
            page = response.json()["data"]
            for child in page["children"]:
                d = child["data"]
                author = d.get("author", "")
                path_url = d.get("permalink", "")
                if not author or author == "[deleted]" or not path_url.startswith("/") or d.get("stickied"):
                    continue
                if d.get("subreddit", "").casefold() != source[2:].casefold():
                    continue
                body = d.get("body", d.get("selftext", ""))
                if body in ("[removed]", "[deleted]"):
                    continue
                yield dict(key="reddit:" + d["name"], source=source, author="u/" + author,
                           profile="https://www.reddit.com/user/" + author, url="https://www.reddit.com" + path_url,
                           published=datetime.fromtimestamp(d["created_utc"], UTC),
                           kind="Reply" if d.get("parent_id", "").startswith("t1_") else kind,
                           text=(d.get("title", "") + " " + body).strip()[:4000],
                           thread=d.get("link_id", d["name"]), parent=d.get("link_title", "")[:300], language=d.get("lang") or "")
            after = page.get("after")
            if not after:
                break
        else:
            warnings.append(source + " reached the page limit.")


def x_posts(client, settings, source, config, window, now, warnings, phrase=""):
    # Client clock skew and saving the workspace can put a seven-day preset a few seconds over.
    earliest = now - timedelta(days=7) + timedelta(seconds=15)
    archive = window.start < earliest - timedelta(minutes=1)
    start = window.start
    if not archive and start < earliest:
        start = earliest
        warnings.append(source + " starts at " + start.isoformat() + " due to the X recent-search boundary.")
    if archive and not settings.OPPORTUNITY_X_ARCHIVE:
        warnings.append(source + " requires X archive access for this time range. No X request made.")
        return
    endpoint = "all" if archive else "recent"
    headers = {"Authorization": "Bearer " + settings.OPPORTUNITY_X_TOKEN.get_secret_value()}
    params = {"query": source + (" " + phrase if phrase else "") + " -is:retweet", "max_results": max(10, config.limit),
              "tweet.fields": "created_at,referenced_tweets,conversation_id,lang", "expansions": "author_id",
              "start_time": start.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")}
    if window.end < now - timedelta(seconds=30):
        params["end_time"] = window.end.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    for _ in range(2):
        response = client.get("https://api.x.com/2/tweets/search/" + endpoint, headers=headers, params=params)
        response.raise_for_status()
        page = response.json()
        if page.get("errors"):
            warnings.append(source + " returned partial results.")
        authors = {u["id"]: u["username"] for u in page.get("includes", {}).get("users", [])}
        for d in page.get("data", []):
            author = authors.get(d.get("author_id"))
            if not author or not re.fullmatch(r"\w+", author):
                continue
            reply = any(r["type"] == "replied_to" for r in d.get("referenced_tweets", []))
            profile = "https://x.com/" + author
            yield dict(key="x:" + d["id"], source=source, author="@" + author,
                       language=d.get("lang") or "", profile=profile, url=profile + "/status/" + d["id"],
                       kind="Reply" if reply else "Post", text=d["text"][:4000],
                       published=datetime.fromisoformat(d["created_at"].replace("Z", "+00:00")),
                       thread=d.get("conversation_id",d["id"]), parent=d.get("conversation_id", "") if reply else "")
        token = page.get("meta", {}).get("next_token")
        if not token:
            break
        params["next_token"] = token
    else:
        warnings.append(source + " reached the page limit.")


def streams(client, settings, source, config, window, now, warnings):
    # Quote phrases and reject search operators rather than interpolating a raw query.
    phrases = []
    if config.method != "Entire source":
        for entry in config.queries:
            if entry.enabled and (not entry.offering or not config.offerings or entry.offering in config.offerings):
                value = re.sub(r'[^\w -]', ' ', entry.value).strip()
                if value:
                    phrases.append('"' + value + '"')
    selected = []
    for phrase in phrases:
        if len(" OR ".join(selected + [phrase])) > 350:
            warnings.append(source + " provider query truncated. Remaining phrases evaluated locally.")
            break
        selected.append(phrase)
    query = "(" + " OR ".join(selected) + ")" if selected else ""
    if source.startswith("#"):
        if query:
            yield x_posts(client, settings, source, config, window, now, warnings, query)
        if config.method != "Query based" or not query:
            yield x_posts(client, settings, source, config, window, now, warnings)
    else:
        if query and "Post" in config.kinds:
            yield reddit(client, settings, source, config, warnings, query)
        if config.method != "Query based" or not query:
            yield reddit(client, settings, source, config, warnings)
        elif any(k != "Post" for k in config.kinds):
            comments = config.model_copy(update={"kinds": [k for k in config.kinds if k != "Post"]})
            yield reddit(client, settings, source, comments, warnings)


def collect(settings, sources, config, window, now):
    ready = availability(settings)
    rows, warnings = [], []
    with httpx.Client(timeout=8, follow_redirects=False) as client:
        for source in sources:
            platform = "X" if source.startswith("#") else "Reddit"
            if not ready[platform]:
                warnings.append(source + " skipped. " + platform + " access is disabled or unconfigured.")
                continue
            try:
                feeds = streams(client, settings, source, config, window, now, warnings)
                seen = set()
                for row in (item for group in zip_longest(*feeds) for item in group if item):
                    if row["published"] < window.start or row["published"] >= window.end:
                        continue
                    if row["key"] in seen:
                        continue
                    seen.add(row["key"])
                    if config.method == "Query based" and not any(
                        q.enabled and q.value.casefold() in row["text"].casefold() for q in config.queries
                    ):
                        continue
                    rows.append(row)
                    if len(rows) >= config.limit:
                        warnings.append("Conversation limit reached. Remaining results were not checked.")
                        return rows, warnings
            except httpx.HTTPStatusError as exc:
                warnings.append(f"{source} returned HTTP {exc.response.status_code}. Check access and quota.")
            except (httpx.HTTPError, KeyError, TypeError, ValueError, AttributeError, OverflowError):
                warnings.append(source + " could not be retrieved completely.")
    return rows, warnings
