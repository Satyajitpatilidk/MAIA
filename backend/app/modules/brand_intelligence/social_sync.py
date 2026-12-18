"""Read-only official API adapters for operator-provisioned OAuth grants."""
from datetime import datetime, timezone
import json
import os
import re
import time
from urllib.parse import quote
import httpx
from fastapi import HTTPException
from cryptography.fernet import Fernet, InvalidToken


def grants(owner, company):
    payload = os.getenv("MISA_SOCIAL_GRANTS", "")
    if not payload:
        return {}
    try:
        grants = json.loads(Fernet(os.environ["MISA_SOCIAL_KEY"]).decrypt(payload.encode()))
        return {x["key"]: x for x in grants if x["owner"] == str(owner) and x["company"] == str(company)
                and re.fullmatch("[a-zA-Z0-9_-]{1,64}", x["key"]) and x["platform"] in ("instagram", "linkedin")
                and x["account_id"].isdigit() and x["token"] and x["version"]}
    except (KeyError, TypeError, ValueError, InvalidToken, AttributeError):
        raise HTTPException(503, "Have the operator check the social grant vault.") from None


def get(url, headers, params):
    for attempt in range(2):
        try:
            r = httpx.get(url, headers=headers, params=params, timeout=8, follow_redirects=False)
            if r.status_code in (401, 403):
                raise HTTPException(
                    409, "Renew this read-only grant and check account permissions.")
            if r.status_code == 429:
                raise HTTPException(429, "Provider throttled. Retry later.")
            if r.status_code >= 500 and not attempt:
                time.sleep(.5)
                continue
            r.raise_for_status()
            return r.json()
        except (httpx.HTTPError, ValueError):
            if attempt:
                raise HTTPException(
                    502, "Provider request failed. Check access, API version and account.") from None


def fetch(g, cursor, check):
    headers = {"Authorization": "Bearer "+g["token"]}
    version = g["version"]
    account = g["account_id"]
    rows = []
    if g["platform"] == "instagram":
        if not re.fullmatch(r"v\d+\.\d+", version):
            raise ValueError()
        base = "https://graph.instagram.com/"+version+"/"
        args = dict(
            fields="id,caption,media_type,media_product_type,permalink,timestamp,like_count,comments_count", limit=10)
        if cursor:
            args["after"] = cursor
        data = get(base+account+"/media", headers, args)
        for p in data["data"]:
            check()
            if not str(p["id"]).isdigit():
                raise ValueError()
            stats = get(base+str(p["id"])+"/insights", headers, {"metric": "reach,saved,shares"})
            m = {"reactions": p.get("like_count"), "comments": p.get("comments_count")}
            for metric in stats["data"]:
                if metric.get("values"):
                    m[{"saved": "saves"}.get(metric["name"], metric["name"])
                      ] = metric["values"][0]["value"]
            fmt = "reel" if p.get("media_product_type") == "REELS" else {
                "IMAGE": "static", "CAROUSEL_ALBUM": "carousel", "VIDEO": "video"}[p["media_type"]]
            rows.append(dict(external_id=p["id"], url=p.get(
                "permalink", ""), published_at=p["timestamp"], format=fmt, caption=p.get("caption", ""), metrics=m, scope="unknown"))
        paging = data.get("paging", {})
        return rows, paging.get("cursors", {}).get("after") if paging.get("next") else None
    if not re.fullmatch(r"\d{6}", version):
        raise ValueError()
    headers.update({"LinkedIn-Version": version, "X-Restli-Protocol-Version": "2.0.0"})
    base = "https://api.linkedin.com/rest/"
    org = "urn:li:organization:"+account
    start = int(cursor or 0)
    data = get(base+"posts", headers, dict(q="author", author=org,
               count=10, start=start, sortBy="CREATED"))
    for p in data["elements"]:
        if p.get("author") != org or p.get("lifecycleState") != "PUBLISHED":
            continue
        check()
        urn = p["id"]
        if not re.fullmatch(r"urn:li:(ugcPost|share):\d+", urn):
            raise ValueError()
        field = "ugcPosts" if ":ugcPost:" in urn else "shares"
        query = "q=organizationalEntity&organizationalEntity=" + \
            quote(org, safe="")+"&"+field+"=List("+quote(urn, safe="")+")"
        stats = get(base+"organizationalEntityShareStatistics?"+query, headers, None)
        stat = next((v.get("totalShareStatistics", {})
                    for v in stats["elements"] if v.get("share") == urn or v.get("ugcPost") == urn), {})
        m = {k: stat.get(v) for k, v in dict(impressions="impressionCount", reactions="likeCount",
                                             comments="commentCount", shares="shareCount", clicks="clickCount").items()}
        content = p.get("content", {})
        media = content.get("media", {}).get("id", "")
        fmt = "poll" if "poll" in content else "document_carousel" if "document" in media else "video" if "video" in media else "static" if media or "multiImage" in content else "text"
        rows.append(dict(external_id=urn, url="https://www.linkedin.com/feed/update/"+urn, published_at=datetime.fromtimestamp(
            p["publishedAt"]/1000, timezone.utc), format=fmt, caption=p.get("commentary", ""), metrics=m, scope="organic"))
    return rows, str(start+10) if len(data["elements"]) == 10 else None
