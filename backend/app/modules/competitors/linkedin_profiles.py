"""Company profile links only. No LinkedIn fetch, crawl approval or screenshot access."""
import re
import sqlite3
from urllib.parse import urlsplit

# Public profiles checked against the website each lists on 14 December 2026.
# Exact hosts only. Avoid deriving a LinkedIn slug from a product page title.
DOMAIN_MATCHES = {
    "epicor.com": "epicor",
    "sage.com": "sage-software",
    "syspro.com": "syspro",
    "digital.syspro.com": "syspro",
    "winsoftsc.com": "winsoft-software-consultancy",
}
PROFILE = re.compile(
    r"https://(?:(?:www|[a-z]{2})\.)?linkedin\.com/company/([a-z0-9][a-z0-9_-]{0,149})"
    r"(?:/(?:posts|about|people|jobs|life|products))?/?(?:[?#][^\s]*)?", re.I | re.ASCII)
PREFIX = "https://www.linkedin.com/company/"


def normalize(value):
    if not isinstance(value, str):
        return None
    match = PROFILE.fullmatch(value.strip())
    return PREFIX + match[1].lower() + "/" if match else None


def links_in_text(text):
    for candidate in re.findall(r"https://[^\s<>\[\]()\"']+", text or "", re.I):
        link = normalize(candidate.rstrip(".,;"))
        if link:
            yield link


def company_link(row, approvals):
    from app.modules.competitors.explorer import store, store_path
    from app.modules.competitors.service import normalize_url_and_hash

    saved = normalize((row.profile or {}).get("linkedin_company_url"))
    if saved:
        return {"url": saved, "source": "saved"}
    try:
        host = (urlsplit(row.website or "").hostname or "").removeprefix("www.")
    except ValueError:
        return None
    if host in DOMAIN_MATCHES:
        return {"url": PREFIX + DOMAIN_MATCHES[host] + "/", "source": "domain"}
    allowed = {a.url_hash for a in approvals if a.status == "APPROVED" and a.scope == "COMPETITOR_CRAWL"}
    if not host or not allowed or not store_path().is_file():
        return None
    key = f"{row.owner_user_id}/{row.id}/{row.website}"
    found = set()
    try:
        with store(key) as (state, local):
            for page in state["pages"].values():
                if not page["versions"] or normalize_url_and_hash(page["url"])[1] not in allowed:
                    continue
                version = page["versions"][0]
                if "linkedin_companies" in version:
                    found.update(filter(None, map(normalize, version["linkedin_companies"])))
                else:
                    content = local.execute("SELECT content FROM versions WHERE key=? AND id=?",
                                            (key, version["id"])).fetchone()
                    if content:
                        found.update(links_in_text(content[0]))
                if len(found) > 1:
                    return None
    except (sqlite3.Error, OSError, ValueError, KeyError):
        return None
    return {"url": found.pop(), "source": "website"} if found else None
