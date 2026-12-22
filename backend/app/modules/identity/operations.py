"""Fine-grained gates in addition to the existing workflow and ownership checks.

Each tuple lists a handler, its inherited permission, and the impact score.
Both the parent and detailed action must permit the operation.
"""
from collections import OrderedDict
from threading import Lock

from app.db.revision13.base import utc_now

RULES = {}
ROUTES = {}


def register(module, feature, parent, actions):
    for handler, action, score in actions:
        pair = feature, action
        RULES[pair] = (parent, score)
        ROUTES[module, handler, feature] = pair


register("competitors", "competitors", "manage", [
    ("patch_competitor", "profile.edit", 7), ("delete_competitor", "profile.delete", 9),
    ("add_competitor_offering", "offering.add", 5), ("update_competitor_offering", "offering.edit", 6),
    ("delete_competitor_offering", "offering.delete", 8)])
register("competitors", "competitors", "read", [
    ("list_competitor_evidence", "evidence.view", 5),
    ("suggest_competitor_instagram_accounts", "instagram.suggest", 7)])
register("discovery", "competitors", "discover", [
    ("create_discovery_session", "discovery.create", 5), ("run_discovery_session", "discovery.run", 8),
    ("decide_suggested_focus_area", "discovery.focus", 6)])
register("discovery", "competitors", "review", [
    ("decide_discovery_candidate", "candidate.review", 6),
    ("apply_bulk_candidate_decision", "candidate.bulk_review", 8)])
register("discovery", "competitors", "manage", [
    ("approve_crawl_url", "crawl.approve", 8), ("revoke_crawl_url", "crawl.revoke", 7)])
register("linkedin", "competitors", "manage", [("create_linkedin_analysis", "linkedin.analyze", 8)])
register("linkedin", "competitors", "read", [("get_linkedin_analysis_image", "linkedin.image", 5)])

for feature in ("company_context", "competitors"):
    register("explorer", feature, "manage", [
        ("start", "website.collect", 8), ("schedule", "website.schedule", 8),
        ("research", "website.research", 8), ("compare", "website.compare", 7),
        ("review", "website.review", 6), ("apply_quote", "website.apply", 7)])
    register("explorer", feature, "read", [("version_content", "website.version", 5)])
register("explorer", "company_context", "manage", [
    ("post_feedback", "recommendations.feedback", 5), ("recommend_posts", "recommendations.generate", 8)])
register("explorer", "company_context", "read", [("copy_post", "recommendations.copy", 7)])
register("company_contexts", "company_context", "read", [
    ("list_offerings", "offering.list", 4), ("list_audiences", "audience.list", 5),
    ("list_locations", "location.list", 4), ("list_markets", "market.list", 4),
    ("list_company_documents", "document.list", 5), ("list_website_sources", "source.list", 5),
    ("list_reader_suggestions", "suggestion.list", 5), ("list_context_revisions", "revision.list", 5),
    ("download_document", "document.download", 8), ("compare_context_revisions", "revision.compare", 5),
    ("get_context_revision", "revision.view", 5)])
register("company_contexts", "company_context", "manage", [
    ("read_company_document", "document.analyze", 7), ("check_website_source", "source.check", 6),
    ("read_website_source", "source.analyze", 7)])
register("company_contexts", "company_context", "review", [
    ("decide_reader_suggestions_bulk", "suggestion.bulk_review", 8)])

register("research", "research", "read", [
    ("preview_reddit", "reddit.preview", 6), ("clear_reddit", "reddit.clear", 7),
    ("compare_iterations", "iteration.compare", 5), ("get_finding_detail", "finding.detail", 5)])
register("research", "research", "start", [
    ("run_agent_independently", "agent.run", 8),
    ("analyze_instagram_collection", "instagram.analyze", 8)])
register("research", "research", "create", [("reanalyze_job", "iteration.reanalyze", 8)])
register("research", "research", "review", [
    ("apply_bulk_finding_review", "finding.bulk_review", 8), ("review_finding", "finding.review", 6),
    ("review_result", "result.review", 6), ("review_conflict", "conflict.review", 7)])

register("brands", "brand_profiles", "manage", [
    ("create", "guide.create", 5), ("default", "guide.default", 7), ("edit", "guide.edit", 7),
    ("files", "source.upload", 7), ("paste", "source.paste", 6), ("remove", "source.delete", 8),
    ("questionnaire", "guide.questionnaire", 6)])
register("brands", "brand_profiles", "read", [("download", "guide.download", 8)])
register("brands", "brand_profiles", "analyze", [
    ("cancel", "analysis.cancel", 6), ("retry", "analysis.retry", 8)])
register("brands", "brand_ideas", "generate", [("rescore", "idea.rescore", 7)])
register("brands", "brand_ideas", "review", [
    ("feedback", "idea.feedback", 5), ("copy", "idea.copy", 7)])
register("publications", "brand_profiles", "manage", [
    ("create", "post.create", 6), ("edit", "post.edit", 7), ("archive", "post.archive", 7),
    ("observe", "post.metrics", 6), ("attach", "post.upload", 7), ("apply_batch", "post.import", 8),
    ("reverse", "post.reverse", 9), ("extract", "post.extract", 7), ("research", "post.research", 8)])
register("publications", "brand_profiles", "read", [("download", "post.download", 8)])

register("geo", "geo", "manage", [
    ("lookup", "run.lookup", 7), ("upload", "run.upload", 8), ("cancel", "run.cancel", 6),
    ("remove", "run.delete", 8), ("create", "override.add", 6), ("edit", "override.edit", 7),
    ("drop", "override.delete", 8)])
register("geo", "geo", "export", [
    ("export_traffic", "traffic.export", 8), ("download", "run.export", 8)])
register("geo", "geo", "read", [("audience", "audience.view", 5), ("traffic", "traffic.view", 5)])

register("opportunities", "opportunities", "manage", [
    ("save", "configuration.edit", 7), ("remove_lead", "lead.delete", 8)])
register("opportunities", "opportunities", "discover", [
    ("reddit_search", "discovery.reddit", 7), ("suggestions", "discovery.suggest", 7),
    ("run", "discovery.run", 8)])
register("opportunities", "opportunities", "review", [
    ("bookmark", "lead.bookmark", 5), ("review", "lead.review", 6)])
register("opportunities", "opportunities", "campaigns", [("campaign", "campaign.create", 7)])
register("chat", "chat", "create", [("rename_conversation", "conversation.rename", 4)])
register("chat", "chat", "read", [
    ("get_citation", "citation.view", 5), ("list_tool_executions", "tools.view", 6)])
register("reports", "reports", "create", [("report_new_version", "version.create", 7)])
register("reports", "reports", "read", [("report_version_preview", "version.preview", 5)])
register("reports", "files", "read", [("file_preview", "file.preview", 5), ("file_detail", "file.details", 4)])
register("admin", "notifications", "read", [
    ("mark_notification_read", "message.mark_read", 2), ("mark_all_notifications_read", "message.mark_all", 3)])

DYNAMIC = {
    ("opportunities", "manage"): ("opportunities", "campaign", "campaigns",
        dict(delete=9, run=8, duplicate=6, pause=5, resume=7)),
    ("opportunities", "control"): ("opportunities", "discovery", "discover", dict(cancel=6, retry=8)),
    ("publications", "sync"): ("brand_profiles", "social", "manage",
        dict(connect=9, disconnect=8, sync=8, next=7)),
    ("brands", "generate"): ("brand_ideas", "generation", "generate",
        dict(generate=7, expand=7, improve=7, convert=7, another=7, restore=7, section=7)),
    ("opportunities", "respond"): ("opportunities", "outreach", "draft",
        dict(generate=6, ai=8, edit=6, discard=7)),
    ("brands", "change_guide"): ("brand_profiles", "guide", "manage",
        dict(rename=5, archive=7, restore=8, duplicate=5, delete=9)),
}
for feature, prefix, parent, options in DYNAMIC.values():
    for verb, score in options.items():
        RULES[feature, f"{prefix}.{verb}"] = (parent, score)

LOOKUP = {(module, handler): pair for (module, handler, _), pair in ROUTES.items()}


def operation(module, handler, params):
    if module == "explorer":
        feature = "company_context" if "context_id" in params else "competitors"
        return ROUTES.get((module, handler, feature))
    if (module, handler) in DYNAMIC:
        feature, prefix, _, options = DYNAMIC[module, handler]
        action = params.get("action")
        if action in options:
            return feature, f"{prefix}.{action}"
        return None
    return LOOKUP.get((module, handler))


# Bounded, process-local activity. Do not store URLs, request bodies or record IDs.
_started = utc_now()
_activity = OrderedDict()
_lock = Lock()


def observe(user_id, pair):
    key = (str(user_id), ":".join(pair))
    with _lock:
        _activity[key] = utc_now()
        _activity.move_to_end(key)
        if len(_activity) > 25000:
            _activity.popitem(last=False)


def activity():
    with _lock:
        return _started, list(_activity.items())

