"""Revision 13 Company Context vertical-slice API and ownership tests."""
from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select

from app.core.security import hash_password
from tests.identity_session import create_access_token
from app.db.revision13.base import utc_now
from app.db.revision13.models import (
    CompanyContext, CompanyContextRevision, CompanyOffering, FeaturePermission,
    ReaderSuggestion, UserAccount, UserPreference,
)


def make_user(db_session, login_id: str, role: str = "USER") -> tuple[dict[str, str], UserAccount]:
    user = UserAccount(
        id=uuid.uuid4(), username=login_id, user_role=role, login_id=login_id,
        password_hash=hash_password("test-password-for-contexts"), is_active=1,
        datecreated=utc_now(), datetimepc=utc_now(),
    )
    db_session.add(user)
    db_session.commit()
    token = create_access_token(user.id, user.password_hash)
    return {"Authorization": f"Bearer {token}"}, user


@pytest.fixture
def users(client, db_session):
    owner_headers, owner = make_user(db_session, "context-owner")
    other_headers, other = make_user(db_session, "context-other")
    return owner_headers, owner, other_headers, other


def create_context(client, headers, name="Northstar Labs"):
    response = client.post("/api/v1/company-contexts", json={"name": name}, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def test_context_create_edit_overview_switch_and_history(client, db_session, users):
    owner_headers, owner, _, _ = users
    context = create_context(client, owner_headers)
    assert context["version"] == 1
    assert client.post("/api/v1/company-contexts", json={"description": "missing name"}, headers=owner_headers).status_code == 422

    listing = client.get("/api/v1/company-contexts?search=north", headers=owner_headers)
    assert listing.status_code == 200 and [row["id"] for row in listing.json()] == [context["id"]]
    overview = client.get(f"/api/v1/company-contexts/{context['id']}/overview", headers=owner_headers).json()
    assert overview["can_delete"] is False and overview["completed_steps"] == 0

    updated = client.patch(f"/api/v1/company-contexts/{context['id']}", json={
        "version": 1, "industry": "Software", "description": "Research platform",
        "profile": {"mission": "Help teams understand markets", "founded_year": 2021},
    }, headers=owner_headers)
    assert updated.status_code == 200 and updated.json()["version"] == 2
    assert updated.json()["profile"]["_provenance"]["mission"] == "MANUAL"
    stale = client.patch(f"/api/v1/company-contexts/{context['id']}", json={"version": 1, "name": "Overwrite"}, headers=owner_headers)
    assert stale.status_code == 409

    switched = client.patch("/api/v1/me/preferences", json={"active_company_context_id": context["id"]}, headers=owner_headers)
    assert switched.status_code == 200
    assert client.get("/api/v1/me/preferences", headers=owner_headers).json()["active_company_context_id"] == context["id"]
    assert client.patch("/api/v1/me/preferences", json={"active_company_context_id": str(uuid.uuid4())}, headers=owner_headers).status_code == 404

    revisions = client.get(f"/api/v1/company-contexts/{context['id']}/revisions", headers=owner_headers).json()
    assert [item["revision"] for item in revisions] == [2, 1]
    assert revisions[0]["changed_by_user_id"] == str(owner.id)
    compare = client.get(f"/api/v1/company-contexts/{context['id']}/revisions/compare?from_revision=1&to_revision=2", headers=owner_headers)
    assert compare.status_code == 200
    assert any(item["field"] == "context.profile.mission" for item in compare.json()["changes"])


def test_offerings_audiences_markets_locations_and_ownership(client, users):
    owner_headers, _, other_headers, _ = users
    context = create_context(client, owner_headers)
    context_id = context["id"]
    version = context["version"]
    product = client.post(f"/api/v1/company-contexts/{context_id}/offerings", json={
        "expected_context_version": version, "offering_type": "PRODUCT", "name": "Signal", "description": "Insights",
    }, headers=owner_headers)
    assert product.status_code == 201
    context = client.get(f"/api/v1/company-contexts/{context_id}", headers=owner_headers).json()
    service = client.post(f"/api/v1/company-contexts/{context_id}/offerings", json={
        "expected_context_version": context["version"], "offering_type": "SERVICE", "name": "Advisory",
    }, headers=owner_headers)
    assert service.status_code == 201
    assert [row["offering_type"] for row in client.get(f"/api/v1/company-contexts/{context_id}/offerings", headers=owner_headers).json()] == ["PRODUCT", "SERVICE"]
    context = client.get(f"/api/v1/company-contexts/{context_id}", headers=owner_headers).json()
    edited = client.patch(f"/api/v1/company-contexts/{context_id}/offerings/{product.json()['id']}", json={
        "expected_context_version": context["version"], "offering_type": "PRODUCT", "name": "Signal Pro",
        "description": "Updated", "attributes": {"tier": "enterprise"},
    }, headers=owner_headers)
    assert edited.status_code == 200 and edited.json()["name"] == "Signal Pro"

    context = client.get(f"/api/v1/company-contexts/{context_id}", headers=owner_headers).json()
    audience = client.post(f"/api/v1/company-contexts/{context_id}/audience-segments", json={
        "expected_context_version": context["version"], "name": "Growth teams", "customer_type": "B2B",
        "industry": "Software", "country": "India", "needs": "Market evidence",
        "buying_factors": ["Coverage"], "target_roles": ["CMO", "Analyst"],
    }, headers=owner_headers)
    assert audience.status_code == 201
    assert audience.json()["target_roles"] == ["CMO", "Analyst"]

    context = client.get(f"/api/v1/company-contexts/{context_id}", headers=owner_headers).json()
    location = client.post(f"/api/v1/company-contexts/{context_id}/locations", json={
        "expected_context_version": context["version"], "country": "India", "state": "Karnataka", "city": "Bengaluru",
        "latitude": 12.9716, "longitude": 77.5946,
    }, headers=owner_headers)
    assert location.status_code == 201
    context = client.get(f"/api/v1/company-contexts/{context_id}", headers=owner_headers).json()
    market = client.post(f"/api/v1/company-contexts/{context_id}/markets", json={
        "expected_context_version": context["version"], "name": "South India", "country": "India", "state": "Karnataka",
    }, headers=owner_headers)
    assert market.status_code == 201
    assert client.post(f"/api/v1/company-contexts/{context_id}/locations", json={
        "expected_context_version": context["version"], "country": "India", "latitude": 100,
    }, headers=owner_headers).status_code == 422

    assert client.get(f"/api/v1/company-contexts/{context_id}", headers=other_headers).status_code == 404
    assert client.get(f"/api/v1/company-contexts/{context_id}/offerings", headers=other_headers).status_code == 404
    assert client.patch(f"/api/v1/company-contexts/{context_id}", json={"version": context["version"], "name": "Intrusion"}, headers=other_headers).status_code == 404
    assert client.post("/api/v1/company-contexts", json={"name": "Fake", "owner_user_id": str(other_headers)}, headers=owner_headers).status_code == 422


def test_document_upload_reader_review_conflict_bulk_and_restore(client, db_session, users, monkeypatch, tmp_path):
    from app.modules.companies import files
    monkeypatch.setattr(files, "storage_root", lambda: tmp_path)
    owner_headers, _, _, _ = users
    context = create_context(client, owner_headers, "Reader Test Co")
    context_id = context["id"]
    updated = client.patch(f"/api/v1/company-contexts/{context_id}", json={
        "version": context["version"], "profile": {"mission": "Manually maintained mission"},
    }, headers=owner_headers).json()
    text = (
        "Business Description: Teams use market signals to prioritize growth.\n"
        "Mission: Make market decisions clearer.\n"
        "Product: Signal Desk | Market monitoring workspace\n"
        "Service: Market Advisory | Research support\n"
        "Audience: Growth teams | B2B | Software | India | Karnataka | Bengaluru | Better evidence | Quality; speed | CMO; Analyst\n"
        "Operating Location: India | Karnataka | Bengaluru | Main office | 12.9716 | 77.5946\n"
        "Target Market: South India | India | Karnataka | Bengaluru | Regional customers\n"
    )
    uploaded = client.post(f"/api/v1/company-contexts/{context_id}/documents?expected_context_version={updated['version']}",
                           files={"file": ("profile.txt", text.encode(), "text/plain")}, headers=owner_headers)
    assert uploaded.status_code == 201, uploaded.text
    file_id = uploaded.json()["file_asset_id"]
    assert client.get(uploaded.json()["download_url"], headers=owner_headers).content == text.encode()
    from tests.test_revision13_identity import _account, _headers
    approver = _account(db_session, "SUPER_ADMIN", "doc-approver")
    support = _account(db_session, "ADMIN", "doc-support")
    assert client.post("/api/v1/admin/access-grants", headers=_headers(approver), json={
        "grantee_user_id":str(support.id), "target_user_id":str(users[1].id), "resource_id":context_id,
        "scopes":["company_context:read"], "reason":"Read metadata"}).status_code == 201
    assert client.get("/api/v1/documents/"+file_id, headers=_headers(support)).status_code == 200
    assert client.get(uploaded.json()["download_url"], headers=_headers(support)).status_code == 404
    run = client.post(f"/api/v1/documents/{file_id}/reader-runs", headers=owner_headers)
    assert run.status_code == 201 and run.json()["provider_mode"] == "DETERMINISTIC_FAKE"
    assert run.json()["suggestion_count"] == 7
    suggestions = client.get(f"/api/v1/company-contexts/{context_id}/reader-suggestions?review_status=PENDING", headers=owner_headers).json()
    assert len(suggestions) == 7
    mission = next(item for item in suggestions if item["field_path"] == "profile.mission")
    assert mission["conflict"] and mission["existing_value"] == "Manually maintained mission"
    before = client.get(f"/api/v1/company-contexts/{context_id}", headers=owner_headers).json()
    rejected = client.post(f"/api/v1/reader-suggestions/{mission['id']}/decision", json={
        "expected_context_version": before["version"], "decision": "ACCEPT",
    }, headers=owner_headers)
    assert rejected.status_code == 409
    assert client.get(f"/api/v1/company-contexts/{context_id}", headers=owner_headers).json()["profile"]["mission"] == "Manually maintained mission"

    # First explicitly review/replace the conflict, then bulk review distinct suggestions atomically.
    accepted = client.post(f"/api/v1/reader-suggestions/{mission['id']}/decision", json={
        "expected_context_version": before["version"], "decision": "ACCEPT", "replace_existing": True,
    }, headers=owner_headers)
    assert accepted.status_code == 200
    current = client.get(f"/api/v1/company-contexts/{context_id}", headers=owner_headers).json()
    assert current["profile"]["mission"] == "Make market decisions clearer."
    assert current["profile"]["_provenance"]["mission"] == "READER_APPROVED"

    pending = client.get(f"/api/v1/company-contexts/{context_id}/reader-suggestions?review_status=PENDING", headers=owner_headers).json()
    requests = [{"suggestion_id": item["id"], "decision": "ACCEPT" if item["target_kind"] == "offering" else "REJECT"}
                for item in pending]
    body = {"expected_context_version": current["version"], "decisions": requests}
    preview = client.post(f"/api/v1/company-contexts/{context_id}/reader-suggestions/bulk-preview", json=body, headers=owner_headers)
    assert preview.status_code == 200 and preview.json()["preview_only"] is True
    result = client.post(f"/api/v1/company-contexts/{context_id}/reader-suggestions/bulk-decision", json=body, headers=owner_headers)
    assert result.status_code == 200 and result.json()["accepted"] == 2 and result.json()["rejected"] == 4
    offers = client.get(f"/api/v1/company-contexts/{context_id}/offerings", headers=owner_headers).json()
    assert {item["name"] for item in offers} == {"Signal Desk", "Market Advisory"}

    all_suggestions = client.get(f"/api/v1/company-contexts/{context_id}/reader-suggestions", headers=owner_headers).json()
    assert {item["status"] for item in all_suggestions} == {"ACCEPTED", "REJECTED"}
    revisions = client.get(f"/api/v1/company-contexts/{context_id}/revisions", headers=owner_headers).json()
    latest = client.get(f"/api/v1/company-contexts/{context_id}/revisions/{revisions[-1]['revision']}", headers=owner_headers)
    old_revision = next(item["revision"] for item in revisions if item["revision"] == 2)
    current = client.get(f"/api/v1/company-contexts/{context_id}", headers=owner_headers).json()
    restored = client.post(f"/api/v1/company-contexts/{context_id}/restore", json={
        "source_revision": old_revision, "expected_context_version": current["version"],
    }, headers=owner_headers)
    assert restored.status_code == 200 and restored.json()["new_revision"] == current["version"] + 1
    after = client.get(f"/api/v1/company-contexts/{context_id}/offerings", headers=owner_headers).json()
    assert after == []  # the earlier saved revision predates Reader-approved offerings
    assert len(client.get(f"/api/v1/company-contexts/{context_id}/revisions", headers=owner_headers).json()) == len(revisions) + 1


def test_approved_website_source_and_source_history(client, users):
    owner_headers, _, _, _ = users
    context = create_context(client, owner_headers)
    context_id = context["id"]
    source = client.post(f"/api/v1/company-contexts/{context_id}/sources", json={
        "expected_context_version": context["version"], "source_url": "https://example.com/about",
    }, headers=owner_headers)
    assert source.status_code == 201 and source.json()["status"] == "NOT_CHECKED"
    assert source.json()["approval_user_id"]
    current = client.get(f"/api/v1/company-contexts/{context_id}", headers=owner_headers).json()
    checked = client.post(f"/api/v1/sources/{source.json()['id']}/check", json={
        "expected_context_version": current["version"], "content_text": "Mission: Build useful tools for teams.",
    }, headers=owner_headers)
    assert checked.status_code == 201 and checked.json()["adapter_mode"] == "USER_SUPPLIED_CONTENT"
    run = client.post(f"/api/v1/sources/{source.json()['id']}/reader-runs", headers=owner_headers)
    assert run.status_code == 201 and run.json()["suggestion_count"] == 1
    history = client.get(f"/api/v1/sources/{source.json()['id']}/checks", headers=owner_headers)
    assert history.status_code == 200 and len(history.json()) == 1
    assert client.post(f"/api/v1/company-contexts/{context_id}/sources", json={
        "expected_context_version": current["version"], "source_url": "file:///etc/passwd",
    }, headers=owner_headers).status_code == 422
