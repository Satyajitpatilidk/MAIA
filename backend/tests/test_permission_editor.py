from app.api.v1.deps import catalog, decision
from app.modules.identity.permission_risk import SCORES
from tests.test_company_contexts import create_context
from tests.test_role_scopes import ADMIN, people, policy


def test_catalog_and_inheritance():
    assert {(f, a) for f, actions in SCORES.items() for a in actions} == catalog("ADMIN", True)
    action = ("company_context", "offering.delete")
    manage = ("company_context", "manage")
    assert decision("USER", action, {}, {})
    assert not decision("ADMIN", action, {}, {}, stage="protected")
    assert not decision("USER", action, {manage: False}, {action: True})
    assert not decision("USER", action, {manage: True}, {action: False})
    assert decision("USER", action, {action: True}, {manage: False})


def test_batch_atomicity_and_granular_writes(people, client):
    (_, root), (_, admin), (user, headers) = people
    rules = client.get(ADMIN + "/permissions", headers=root).json()["catalog"]["ADMIN"]
    assert all(1 <= rule["score"] <= 10 and rule["impact"] for rule in rules)
    url = ADMIN + "/policy"
    changes = [dict(feature="company_context", action=action, enabled=False, expected=None)
               for action in ("market.add", "offering.delete")]
    body = dict(role="USER", reason="Review", changes=changes)
    assert client.put(url, headers=admin, json=body).status_code == 403
    changes[1]["expected"] = True
    assert client.put(url, headers=root, json=body).status_code == 409
    changes[1]["expected"] = None
    assert client.put(url, headers=root, json=body).is_success
    actions = client.get("/api/v1/me/profile", headers=headers).json()["context_actions"]
    assert "offering.delete" not in actions and "offering.edit" in actions
    context = create_context(client, headers)
    base = "/api/v1/company-contexts/" + context["id"]
    data = dict(expected_context_version=context["version"], offering_type="PRODUCT", name="Sample")
    created = client.post(base + "/offerings", headers=headers, json=data)
    assert created.status_code == 201
    item = base + "/offerings/" + created.json()["id"]
    data.update(name="Updated", expected_context_version=client.get(base, headers=headers).json()["version"])
    assert client.patch(item, headers=headers, json=data).is_success
    params = dict(expected_context_version=client.get(base, headers=headers).json()["version"])
    assert client.delete(item, headers=headers, params=params).status_code == 403
    assert policy(client, root, user, "company_context", "offering.delete").is_success
    assert client.delete(item, headers=headers, params=params).is_success


def test_all_detail_gates_follow_parents_and_support_denial():
    from app.modules.identity.operations import RULES
    for pair, (parent, score) in RULES.items():
        base = pair[0], parent
        assert base in catalog("USER") and 1 <= score <= 10
        for role in ("USER", "ADMIN"):
            for stage in ("protected", "business", "delegation"):
                assert decision(role, pair, {}, {}, stage=stage) == decision(role, base, {}, {}, stage=stage)
                assert not decision(role, pair, {pair: True}, {base: False}, stage=stage)
                assert not decision(role, pair, {pair: False}, {base: True}, stage=stage)
                assert decision(role, pair, {}, {base: True}, stage=stage)


def test_preview_history_and_restoration(people, client):
    (_, root), (_, admin), (user, headers) = people
    path = ADMIN + "/policy"
    body = {"role":"USER", "account":str(user.id), "changes":[
        {"feature":"notifications", "action":"message.mark_all", "expected":None, "enabled":False},
        {"feature":"chat", "action":"create", "expected":None, "enabled":False}]}
    for auth in (admin, headers):
        assert client.post(path + "/preview", headers=auth, json=body).status_code == 403
        assert client.get(path + "/history", headers=auth).status_code == 403
    diff = client.post(path + "/preview", headers=root, json=body).json()
    assert diff["affected"] == 1
    assert {row["action"] for row in diff["changes"]} == {"create", "conversation.rename", "message.mark_all"}
    assert client.post("/api/v1/notifications/read-all", headers=headers).is_success
    assert client.put(path, headers=root, json=dict(body,reason="Review bulk writes")).is_success
    assert client.post("/api/v1/notifications/read-all", headers=headers).status_code == 403
    assert client.post(path + "/preview", headers=root, json=body).status_code == 409
    log = client.get(path + "/history",headers=root).json()["items"]
    assert len(log) == 1 and log[0]["changes"] == body["changes"]
    for change in body["changes"]:
        change["enabled"], change["expected"] = change["expected"], change["enabled"]
    assert client.put(path, headers=root, json=dict(body,reason="Restore")).is_success
    assert client.post("/api/v1/notifications/read-all", headers=headers).is_success
    assert client.put(path, headers=root, json=dict(body,reason="Stale")).status_code == 409
    activity = client.get(ADMIN + "/access-grants",headers=root).json()["observations"]
    assert any(a["permission"]=="notifications:message.mark_all" and a["account"]==str(user.id) for a in activity)


def test_operation_boundaries(people, client):
    from uuid import uuid4
    (_, root), _, (user, headers) = people
    key = uuid4()
    for method, route, feature, action in [
        ("DELETE", f"/competitors/{key}", "competitors", "profile.delete"),
        ("GET", f"/files/{key}/preview", "files", "file.preview"),
        ("POST", f"/opportunities/{key}/campaigns/{key}/delete", "opportunities", "campaign.delete"),
        ("POST", f"/company-contexts/{key}/website-intelligence/batches", "company_context", "website.collect"),
        ("GET", f"/reports/{key}/versions/{key}/preview", "reports", "version.preview"),
    ]:
        assert policy(client,root,user,feature,action,False).is_success
        response = client.request(method, "/api/v1" + route, headers=headers)
        assert response.status_code == 403 and action in response.json()["detail"]
