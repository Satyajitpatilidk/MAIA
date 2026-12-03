# --- tests/helpers.py: small helpers shared by test files (module: tests) ---
"""Create organizations/users quickly and send authenticated requests."""


def signup(client, email, org="Org", password="password-1234"):
    """Sign up a new organization owner; returns (headers, user_json)."""
    r = client.post("/api/auth/signup", json={"email": email, "password": password, "organization_name": org})
    assert r.status_code == 201, r.text
    body = r.json()
    return {"Authorization": f"Bearer {body['access_token']}"}, body["user"]


def invite_and_accept(client, owner_headers, email, role="member", password="password-1234"):
    """Owner invites someone and they accept; returns (headers, user_json)."""
    inv = client.post("/api/organization/invitations", json={"email": email, "role": role}, headers=owner_headers)
    assert inv.status_code == 201, inv.text
    acc = client.post("/api/auth/accept-invitation", json={"token": inv.json()["token"], "password": password})
    assert acc.status_code == 201, acc.text
    body = acc.json()
    return {"Authorization": f"Bearer {body['access_token']}"}, body["user"]


def make_workspace(client, headers, name="WS"):
    """Create a workspace as an org owner/admin."""
    r = client.post("/api/workspaces", json={"name": name}, headers=headers)
    assert r.status_code == 201, r.text
    return r.json()
