"""Growth Profile: validation, persistence, readiness, ownership and history."""
from __future__ import annotations

import copy

import pytest

from app.modules.companies.growth import growth_readiness, normalize_growth
from app.modules.companies.service import PROFILE_FIELDS
from tests.test_company_contexts import create_context, make_user


@pytest.fixture
def users(client, db_session):
    owner_headers, owner = make_user(db_session, "growth-owner")
    other_headers, other = make_user(db_session, "growth-other")
    return owner_headers, other_headers


FULL = {
    "ideal_customer": "  Manufacturers with   50-500 staff  ",
    "target_industries": ["Manufacturing", "manufacturing", " Distribution ", ""],
    "target_regions": ["Maharashtra", "Gujarat"],
    "company_size": "50-500 employees",
    "buyer_roles": ["Owner", "Finance head", "IT head"],
    "customer_problems": ["Stock mismatch", "GST filing errors"],
    "why_we_win": ["Local support", "GST-ready"],
    "brand_voice": "Professional, plain language",
    "words_to_avoid": ["cheapest"],
    "proof": [
        {"kind": "case_study", "title": "Pump maker cut billing time", "permission_granted": True,
         "url": "http://example.com/case-1"},
        {"kind": "testimonial", "title": "Distributor testimonial", "permission_granted": True},
    ],
    "offers": ["Free ERP-fit checklist", "Monthly webinar"],
    "social_accounts": [{"platform": "linkedin", "url": "https://www.linkedin.com/company/acme"}],
    "current_results": {
        "channels": [{"channel": "linkedin", "leads_per_month": 10, "qualified_leads_per_month": 4},
                     {"channel": "referral", "leads_per_month": 3}],
        "close_rate_percent": 12.5, "sales_cycle_days": 120, "average_deal_value_inr": 500000, "demos_per_month": 6,
    },
}


def patch_growth(client, headers, context, growth):
    return client.patch(f"/api/v1/company-contexts/{context['id']}",
                        json={"version": context["version"], "profile": {"growth": growth}}, headers=headers)


def overview(client, headers, context):
    response = client.get(f"/api/v1/company-contexts/{context['id']}/overview", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def test_save_normalizes_and_records_history(client, users):
    headers, _ = users
    context = create_context(client, headers)
    response = patch_growth(client, headers, context, FULL)
    assert response.status_code == 200, response.text
    body = response.json()
    growth = body["profile"]["growth"]
    assert body["version"] == 2
    assert growth["ideal_customer"] == "Manufacturers with 50-500 staff"
    assert growth["target_industries"] == ["Manufacturing", "Distribution"]  # trimmed, de-duplicated, blanks dropped
    assert growth["proof"][0]["url"] == "https://example.com/case-1"  # upgraded to https
    assert body["profile"]["_provenance"]["growth"] == "MANUAL"

    revisions = client.get(f"/api/v1/company-contexts/{context['id']}/revisions", headers=headers).json()
    assert revisions[0]["changed_fields"] == ["profile.growth"]
    compare = client.get(f"/api/v1/company-contexts/{context['id']}/revisions/compare?from_revision=1&to_revision=2",
                         headers=headers).json()
    assert any(item["field"].startswith("context.profile.growth") for item in compare["changes"])


def test_resaving_identical_growth_makes_no_new_revision(client, users):
    headers, _ = users
    context = create_context(client, headers)
    saved = patch_growth(client, headers, context, FULL).json()
    again = patch_growth(client, headers, saved, saved["profile"]["growth"])
    assert again.status_code == 200
    assert again.json()["version"] == saved["version"]


def test_growth_can_be_cleared_and_restored(client, users):
    headers, _ = users
    context = create_context(client, headers)
    saved = patch_growth(client, headers, context, FULL).json()
    cleared = client.patch(f"/api/v1/company-contexts/{context['id']}",
                           json={"version": saved["version"], "profile": {"growth": None}}, headers=headers)
    assert cleared.status_code == 200 and "growth" not in cleared.json()["profile"]
    restored = client.post(f"/api/v1/company-contexts/{context['id']}/restore",
                           json={"source_revision": saved["version"], "expected_context_version": cleared.json()["version"]},
                           headers=headers)
    assert restored.status_code == 200, restored.text
    current = client.get(f"/api/v1/company-contexts/{context['id']}", headers=headers).json()
    assert current["profile"]["growth"]["buyer_roles"] == ["Owner", "Finance head", "IT head"]


@pytest.mark.parametrize("bad", [
    {"unknown_field": "x"},
    {"social_accounts": [{"platform": "linkedin", "url": "https://evil.example.com/company/acme"}]},
    {"social_accounts": [{"platform": "linkedin", "url": "https://user:pw@linkedin.com/company/acme"}]},
    {"social_accounts": [{"platform": "linkedin", "url": "ftp://linkedin.com/company/acme"}]},
    {"social_accounts": [{"platform": "linkedin", "url": "https://notlinkedin.com/company/acme"}]},
    {"social_accounts": [{"platform": "linkedin", "url": "https://linkedin.com/company/a"},
                         {"platform": "linkedin", "url": "https://LinkedIn.com/company/a/"}]},
    {"proof": [{"kind": "press_release", "title": "x"}]},
    {"proof": [{"kind": "case_study", "title": "   "}]},
    {"proof": [{"kind": "case_study", "title": "x", "url": "javascript:alert(1)"}]},
    {"current_results": {"close_rate_percent": 101}},
    {"current_results": {"close_rate_percent": -1}},
    {"current_results": {"sales_cycle_days": -5}},
    {"current_results": {"channels": [{"channel": "linkedin", "leads_per_month": 2, "qualified_leads_per_month": 5}]}},
    {"current_results": {"channels": [{"channel": "linkedin"}, {"channel": "linkedin"}]}},
    {"current_results": {"channels": [{"channel": "tiktok"}]}},
    {"buyer_roles": [f"role {n}" for n in range(31)]},
    {"offers": ["x" * 301]},
    {"ideal_customer": "x" * 2001},
])
def test_invalid_growth_is_rejected_and_nothing_is_saved(client, users, bad):
    headers, _ = users
    context = create_context(client, headers)
    response = patch_growth(client, headers, context, bad)
    assert response.status_code == 422, response.text
    current = client.get(f"/api/v1/company-contexts/{context['id']}", headers=headers).json()
    assert current["version"] == 1 and "growth" not in (current["profile"] or {})


def test_growth_requires_current_version_and_owner(client, users):
    headers, other_headers = users
    context = create_context(client, headers)
    patch_growth(client, headers, context, FULL)
    stale = patch_growth(client, headers, context, {"ideal_customer": "Stale"})
    assert stale.status_code == 409
    assert patch_growth(client, other_headers, context, FULL).status_code == 404
    assert client.get(f"/api/v1/company-contexts/{context['id']}/overview", headers=other_headers).status_code == 404


def test_other_profile_fields_still_validated_alongside_growth(client, users):
    headers, _ = users
    context = create_context(client, headers)
    response = client.patch(f"/api/v1/company-contexts/{context['id']}", json={
        "version": 1, "profile": {"growth": {"ideal_customer": "SMBs"}, "founded_year": 99999}}, headers=headers)
    assert response.status_code == 422
    assert client.get(f"/api/v1/company-contexts/{context['id']}", headers=headers).json()["version"] == 1


def test_overview_reports_readiness_for_empty_and_complete_profiles(client, users):
    headers, _ = users
    context = create_context(client, headers)
    empty = overview(client, headers, context)
    readiness = empty["growth_readiness"]
    assert readiness["ready"] is False
    assert readiness["target"]["missing"] == ["ideal customer", "target industry or region", "buyer roles"]
    assert readiness["message"]["missing"] == ["customer problems", "why customers choose us"]
    assert {gap["key"] for gap in readiness["gaps"]} >= {"proof", "offers", "baseline", "social_accounts"}
    assert empty["completed_steps"] == 0 and empty["total_steps"] == 11

    saved = patch_growth(client, headers, context, FULL).json()
    full = overview(client, headers, saved)
    assert full["growth_readiness"]["ready"] is True
    assert full["growth_readiness"]["gaps"] == []
    done = {item["key"] for item in full["checklist"] if item["complete"]}
    assert {"growth_target", "growth_message", "growth_proof", "growth_baseline"} <= done


def test_readiness_flags_missing_proof_permission_and_linkedin():
    base = normalize_growth(FULL)
    no_permission = copy.deepcopy(base)
    for item in no_permission["proof"]:
        item["permission_granted"] = False
    keys = {gap["key"] for gap in growth_readiness({"growth": no_permission})["gaps"]}
    assert "proof_permission" in keys and "proof" not in keys

    one_usable = copy.deepcopy(base)
    one_usable["proof"][1]["permission_granted"] = False
    gap = next(gap for gap in growth_readiness({"growth": one_usable})["gaps"] if gap["key"] == "proof_count")
    assert gap["severity"] == "medium"

    no_linkedin = copy.deepcopy(base)
    no_linkedin["social_accounts"] = [{"platform": "youtube", "url": "https://youtube.com/@acme"}]
    assert "linkedin" in {gap["key"] for gap in growth_readiness({"growth": no_linkedin})["gaps"]}


def test_readiness_handles_missing_or_empty_profile():
    for profile in (None, {}, {"growth": None}, {"growth": {}}):
        result = growth_readiness(profile)
        assert result["ready"] is False and result["baseline"]["recorded"] is False
    # A recorded close rate of 0 is real data, not "missing".
    assert growth_readiness({"growth": {"current_results": {"close_rate_percent": 0}}})["baseline"]["recorded"] is True


def test_reader_cannot_write_growth():
    assert not any(field.startswith("profile.growth") for field in PROFILE_FIELDS)


def test_saving_back_a_loaded_profile_with_provenance_works(client, users):
    """The Information tab used to fail with 422 on its second save because it echoed _provenance."""
    headers, _ = users
    context = create_context(client, headers)
    first = client.patch(f"/api/v1/company-contexts/{context['id']}",
                         json={"version": 1, "profile": {"mission": "Help teams"}}, headers=headers).json()
    assert "_provenance" in first["profile"]
    second = client.patch(f"/api/v1/company-contexts/{context['id']}",
                          json={"version": 2, "profile": {**first["profile"], "vision": "Grow"}}, headers=headers)
    assert second.status_code == 200, second.text
    assert second.json()["profile"]["vision"] == "Grow"
    # Clients cannot forge provenance.
    forged = client.patch(f"/api/v1/company-contexts/{context['id']}",
                          json={"version": 3, "profile": {"_provenance": {"mission": "READER_APPROVED"}}}, headers=headers)
    assert forged.status_code == 200
    assert forged.json()["profile"]["_provenance"]["mission"] == "MANUAL"
