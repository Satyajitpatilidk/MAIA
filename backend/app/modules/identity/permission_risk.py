"""Impact ratings for the permission editor. Scores describe impact, not likelihood."""

from .operations import RULES

CONTEXT_WRITES = {
    ("company_context", f"{kind}.{action}")
    for kind in ("offering", "audience", "location", "market")
    for action in ("add", "edit", "delete")
} | {("company_context", key) for key in ("information.edit", "document.upload", "source.add")}

SCORES = {
    "company_context": dict(read=4, create=5, switch=2, manage=8, review=6, restore=9),
    "competitors": dict(read=4, create=5, manage=8, discover=7, review=6),
    "research": dict(read=5, create=5, start=8, pause=5, resume=7, stop=7, retry=7,
                     approve=8, review=6, write=7),
    "opportunities": dict(read=4, manage=8, discover=7, review=6, campaigns=8, draft=6,
                          approve=8, analytics=5, export=8, connect=9, publish=10),
    "brand_profiles": dict(read=4, manage=8, analyze=7, approve=8),
    "brand_ideas": dict(generate=7, review=5, export=8),
    "chat": dict(read=5, create=3, send=7, cancel=3, retry=6),
    "geo": dict(read=4, manage=7, export=8),
    "reports": dict(read=5, create=6),
    "files": dict(read=5, download=8),
    "notifications": dict(read=2),
    "admin.users": dict(read=7, create=8, issue=10, reset=10, pdf=10, suspend=9,
                        reactivate=9, revoke_sessions=8),
    "admin.security": dict(read=8, activity=8),
    "admin.monitoring": dict(read=6, stop=8),
    "admin.audit": dict(read=7),
}
for _, action in CONTEXT_WRITES:
    SCORES["company_context"][action] = {"add": 5, "edit": 6, "delete": 8, "upload": 7}[action.split(".")[1]]
SCORES["company_context"]["information.edit"] = 7

for (feature, action), (_, score) in RULES.items():
    SCORES[feature][action] = score

IMPACT = {
    "feedback": "Changes the feedback used to refine recommendations.",
    "rescore": "Re-evaluates ideas and may consume provider credits.",
    "review": "Changes review decisions that influence later work.",
    "cancel": "Stops processing before results are complete.",
    "questionnaire": "Saves style preferences used for future content.",
    "rename": "Changes the display name of a saved record.",
    "extract": "Processes uploaded material to extract reusable content.",
    "metrics": "Changes performance measurements used in analysis.",
    "paste": "Adds supplied text to the evidence used in analysis.",
    "switch": "Changes the active company for subsequent work.",
    "check": "Contacts an external website to verify a source.",
    "version": "Reads a previously collected page version.",
    "focus": "Changes which areas discovery investigates.",
    "suggest": "Requests suggestions and may consume paid provider credits.",
    "image": "Opens an uploaded LinkedIn analysis image.",
    "lookup": "Processes IP addresses and may consume provider quota.",
    "analytics": "Reveals campaign performance measurements.",
    "pause": "Interrupts scheduled or active processing.",
    "reddit": "Sends search requests to external providers.",
    "draft": "Prepares outreach content for later review.",
    "bookmark": "Saves a discussion as an opportunity.",
    "discard": "Removes an outreach draft.",
    "detail": "Reveals supporting evidence for a finding.",
    "reanalyze": "Creates another iteration that can consume provider credits.",
    "list": "Displays this list in Company Context. Other modules and snapshots have separate permissions.",
    "details": "Displays private file metadata.",
    "create": "Adds new records or starts a workflow.",
    "clear": "Removes the current preview or selection.",
    "mark_all": "Marks all personal notifications as read.",
    "mark_read": "Marks a personal notification as read.",
    "duplicate": "Copies an existing configuration.",
    "default": "Changes the default style guide for new work.",
    "next": "Retrieves more posts from a connected account.",
    "revoke": "Withdraws approval to collect a website.",
    "ai": "Sends content to a model and can consume paid credits.",
    "analyze": "Processes content using an external provider.",
    "research": "Starts external research that may consume credits.",
    "compare": "Compares stored information and may process external content.",
    "schedule": "Enables repeated collection and provider costs.",
    "collect": "Fetches content from approved websites.",
    "run": "Starts processing that may consume paid resources.",
    "import": "Writes multiple records in one operation.",
    "reverse": "Undoes a previous import and removes records.",
    "disconnect": "Interrupts access to a linked account.",
    "sync": "Transfers data from a connected account.",
    "bulk_review": "Applies decisions across multiple records.",
    "archive": "Removes the record from active use.",
    "apply": "Copies website findings into stored business records.",
    "copy": "Copies business content for use outside the workspace.",
    "edit": "Updates stored business information.",
    "add": "Creates a new business record.",
    "view": "Displays information within the permitted scope.",
    "preview": "Displays content without downloading the original.",
    "restore": "Replaces current information and related records with a saved revision.",
    "manage": "Allows broad changes to stored data.",
    "publish": "Publishes externally under a connected identity.",
    "connect": "Links an external account.",
    "reset": "Changes another account's credentials.",
    "issue": "Issues credentials for another account.",
    "pdf": "Provides a downloadable copy of credentials.",
    "suspend": "Blocks another account from signing in.",
    "reactivate": "Restores access for a suspended account.",
    "delete": "Removes a saved record from the company.",
    "export": "Creates a portable copy of business data.",
    "download": "Copies stored documents outside the workspace.",
    "revoke_sessions": "Ends another account's active sessions.",
    "approve": "Authorizes the next stage of a workflow.",
    "stop": "Interrupts active processing.",
    "read": "Exposes information within the permitted scope.",
    "upload": "Stores documents that may contain sensitive data.",
    "activity": "Exposes account security events.",
    "campaigns": "Changes campaign operations.",
    "write": "Modifies research content.",
}
for action in ("analyze", "discover", "generate", "start", "resume", "retry", "send"):
    IMPACT[action] = "May consume paid provider resources."


def describe(feature, action):
    score = SCORES[feature][action]
    level = "Critical" if score >= 9 else "High" if score >= 7 else "Medium" if score >= 4 else "Low"
    impact = IMPACT.get(action.split(".")[-1], "Changes workspace data or activity.")
    if (feature, action) == ("company_context", "manage"):
        impact = "Controls other workspace writes and supplies the default for detailed edits."
    parent = RULES.get((feature, action), (None,))[0]
    if feature == "brand_ideas" and action.startswith("generation."):
        impact = "Generates marketing content and may consume provider credits."
    if action == "guide.restore":
        impact = "Returns an archived style guide to active use."
    return dict(requires=parent, feature=feature, action=action, score=score, risk=level, impact=impact,
                fallback="manage" if (feature, action) in CONTEXT_WRITES else parent)
