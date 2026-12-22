"""Review the generated matrix when exposing any new operation or navigation entry."""
from pathlib import Path
import re

from tests.conftest import app

ROOT = Path(__file__).resolve().parents[2]
OUTPUT = ROOT / "docs/ROLE-ROUTE-INVENTORY.md"
PUBLIC = {
    "/api/health": "Public liveness only",
    "/api/v1/auth/login": "Public credential exchange",
    "/api/v1/auth/password-setup": "Single-use setup session required",
}
ACCOUNT = {
    "permissions": "Own effective capabilities only",
    "directory": "SA or A with directory or detailed read. A targets U only",
    "activity": "Own or SA or A with security activity for U. Redacted for non-SA",
    "sessions": "Own or SA or delegated security read for U",
    "end": "Own or SA for A/U or delegated revoke_sessions for U",
    "download": "SA or delegated PDF for U. Issuer only, fresh credential",
    "list_accounts": "SA or directory read for A targeting U",
    "get_account": "Own or explicit account read grant",
    "create_account": "SA for A/U or delegated create for U. Separate issue permission",
    "update_account_status": "SA for A/U or delegated suspend/reactivate for U. Offboard SA only",
    "reset_password": "SA for A/U or delegated issue for first setup or reset for U",
    "account_status_history": "SA or directory read for A targeting U",
}
PRIVATE = {
    "Company Context": "company_context",
    "Competitor Directory": "competitors",
    "Competitor Discovery": "competitors",
    "Competitor LinkedIn Analysis": "competitors",
    "Chat": "chat",
    "Research Orchestration": "research",
    "Geo Locator": "geo",
    "Brand intelligence": "brand_profiles / brand_ideas",
    "Our posts": "company_context / brand_profiles",
    "Opportunity Intelligence": "opportunities",
}


def policy(path, method, tag, operation):
    route = path.removeprefix("/api/v1/")
    if path in PUBLIC:
        return PUBLIC[path]
    if route.startswith(("auth/", "me/")):
        return "Authenticated self only"
    if route.startswith("notifications"):
        return "notifications.read, own only"
    if route.startswith("admin/audit-logs"):
        return "SA or A with admin.audit.read, operational allowlist for A"
    if route.startswith(("admin/monitoring", "admin/active-jobs")) or path == "/api/metrics":
        if method == "post":
            return "SA or A with monitoring read and delegated stop for U, audited"
        return "SA or A with monitoring read, aggregate or restricted job metadata"
    if route.startswith(("admin/", "research/admin/")):
        return "SA only, privileged platform data. Role changes limited to A/U"
    if route.startswith("accounts"):
        return ACCOUNT[operation]
    if operation == "download_document" or (tag == "Brand intelligence" and operation == "download"):
        return "Owner only, feature read and files.read + files.download"
    if route.startswith(("reports", "files")):
        feature = route.split("/")[0]
        extra = " + create" if method == "post" else " + download" if operation == "file_download" else ""
        return feature + ".read" + extra + ", own record and version only"
    if tag == "Website intelligence":
        return route.split("/")[0] + " own workspace, approved targets for collection"
    feature = PRIVATE[tag]
    scope = ""
    if tag == "Brand intelligence" and operation == "show":
        scope = " or brand_idea:read grant"
    elif tag == "Brand intelligence" and operation in {"read", "versions", "details"}:
        scope = " or brand_profile:read grant"
    elif tag == "Geo Locator" and operation in {"detail", "audience", "traffic"}:
        scope = " or geo.read grant on run"
    elif tag == "Competitor Directory" and operation in {
        "get_competitor", "get_competitor_profile", "list_competitor_offerings", "list_competitor_evidence"
    }:
        scope = " or competitor:read grant"
    elif tag == "Company Context" and method == "get":
        scope = " or category-wide grant" if operation == "list_company_contexts" else " or company_context:read on parent"
    return feature + " private, own" + scope


def render():
    lines = [
        "# Role route inventory", "",
        "The operation column identifies the handler and action. Private operations require an active session "
        "and the applicable feature permissions. SA, A and U may use their own business data. "
        "An explicit scoped read requires a live independent approval. A may only inspect U records. "
        "The absence of a grant check on a private route leaves it owner-only. Reads never imply permission "
        "to mutate or export. Platform configuration and unredacted audit events are sensitive.", "",
        "| Method and path | Operation | Boundary |", "|---|---|---|",
    ]
    from app.modules.identity.operations import RULES, DYNAMIC, operation
    from app.modules.identity.permission_risk import SCORES, describe
    modules = {
        "Company Context": "company_contexts", "Competitor Directory": "competitors",
        "Competitor Discovery": "discovery", "Competitor LinkedIn Analysis": "linkedin",
        "Website intelligence": "explorer", "Brand intelligence": "brands", "Our posts": "publications",
        "Research Orchestration": "research", "Opportunity Intelligence": "opportunities",
        "Chat": "chat", "Geo Locator": "geo", "Reports and Files": "reports", "MISA administration": "admin",
    }
    covered = set()
    paths = app.openapi()["paths"]
    for path, methods in sorted(paths.items()):
        for method, data in sorted(methods.items()):
            assert bool(data.get("security")) == (path not in PUBLIC), path
            op = data["operationId"].split("_api_")[0]
            boundary = policy(path, method, data["tags"][0], op)

            module = modules.get(data["tags"][0])
            params = {"context_id": True} if "/company-contexts/" in path else {}
            pair = operation(module, op, params)
            if pair:
                covered.add(pair)
                boundary += f", requires {pair[0]}:{pair[1]}"
            if (module, op) in DYNAMIC:
                feature, prefix, _, options = DYNAMIC[module, op]
                covered.update((feature, prefix+"."+key) for key in options)
                boundary += f", {feature}:{prefix} action checks"
            lines.append(f"| `{method.upper()} {path}` | {op} | {boundary} |")
    lines.extend([
        "| Hidden GET /api/v1/admin/integrations/instagram/facebook-login/callback | OAuth callback | Single-use state bound to initiating active SA session |",
        "| GET /docs, /redoc, /docs/oauth2-redirect, /openapi.json | Framework documentation | Public API schema and documentation assets only |",
        "", "## Angular navigation", "",
        "The sign-in and password setup screens precede workspace access. The API checks each request independently.", "",
    ])
    assert covered == set(RULES), set(RULES) - covered
    routes = (ROOT / "frontend/src/app/app.routes.ts").read_text(encoding="utf8")
    rules = {"admin": "SA and authorized A tabs, U redirected to profile",
             "agents": "Business agent catalog, global changes SA only",
             "profile": "Personal security and usage", "notifications": "Personal notifications",
             "": "Redirect to company contexts", "**": "Fallback to company contexts"}
    for route in re.findall(r"path:\s*'([^']*)'", routes):
        lines.append(f"- `/{route}`  " + rules.get(route, "Private workspace subject to feature permissions"))
    lines.extend(["", "## Background work and delivery", "",
        "- Research and exports check the active owner and feature access before publishing. File delivery requires a separate owner check.",
        "- Geo jobs check the owner at progress checkpoints and before commit. Website collection checks approval and access before fetching and saving.",
        "- Chat streams recheck the active owner and send or retry permission at provider events and before completion.",
        "- Discovery, LinkedIn analysis, opportunity collection and brand analysis recheck owner access during execution. Support grants confer no worker authority.",
        "- Credential monitoring and integration callbacks are platform operations. Operational views receive availability only.",
        ""])
    from app.api.v1.deps import DELEGATED, catalog
    lines.extend(["## Permission catalogue", "",
        "Scores rate potential impact. Parent requirements are additional to ownership and workflow checks. "
        "Detailed Company Context writes inherit Manage unless explicitly set.", "",
        "| Action | Eligible scope | Required parent | Impact | Consequence |",
        "|---|---|---|---|---|"])
    for f, a in sorted(catalog("ADMIN", True)):
        rule = describe(f, a)
        scope = ("Individual Admin" if (f, a) in DELEGATED else
                 "User and Admin" if (f, a) in catalog("USER") else "Admin")
        lines.append(f"| `{f}:{a}` | {scope} | {rule['requires'] or '-'} | "
                     f"{rule['risk']} {SCORES[f][a]}/10 | {rule['impact']} |")
    lines.append("")
    return "\n".join(lines)


def test_documented_routes():
    assert OUTPUT.read_text(encoding="utf8") == render()


if __name__ == "__main__":
    OUTPUT.write_text(render(), encoding="utf8")
