"""Phase 4 provider-independent chat persistence, ownership, tools, and streaming."""

import json
import uuid

from app.api.v1.chat import get_chat_provider
import app.api.v1.chat as chat_api
from app.core.config import Settings
from app.core.security import hash_password
from tests.identity_session import create_access_token
from app.db.revision13.base import utc_now
from app.db.revision13.models import ChatConversation, ChatMessage, CompanyContext, UserAccount
from app.main import app
from app.modules.chat.providers import (
    ChatProviderEvent,
    DeterministicFakeChatProvider,
)
from app.modules.chat.tools import ChatToolRegistry, ToolFailure
from app.modules.chat.service import stream_generation


def _user(db, login: str):
    user = UserAccount(
        id=uuid.uuid4(),
        username=login,
        user_role="USER",
        login_id=login,
        password_hash=hash_password("chat-test-password"),
        is_active=1,
        datecreated=utc_now(),
        datetimepc=utc_now(),
    )
    db.add(user)
    db.commit()
    return user, {"Authorization": f"Bearer {create_access_token(user.id, user.password_hash)}"}


def _events(response_text: str) -> list[tuple[str, dict]]:
    result = []
    for frame in response_text.split("\n\n"):
        event = "message"
        data = []
        for line in frame.splitlines():
            if line.startswith("event:"):
                event = line[6:].strip()
            elif line.startswith("data:"):
                data.append(line[5:].strip())
        if data:
            result.append((event, json.loads("\n".join(data))))
    return result


def test_chat_stream_persists_and_replays_idempotently(client, db_session):
    owner, headers = _user(db_session, "chat-owner")
    conversation = client.post("/api/v1/chat/conversations", headers=headers, json={"title": "Mock chat"})
    assert conversation.status_code == 201, conversation.text
    conversation_id = conversation.json()["id"]

    payload = {"content": "Summarize what you can do", "idempotency_key": "chat-idempotency-key-0001"}
    first = client.post(
        f"/api/v1/chat/conversations/{conversation_id}/messages/stream",
        headers=headers,
        json=payload,
    )
    assert first.status_code == 200
    first_events = _events(first.text)
    start = next(data for event, data in first_events if event == "start")
    done = next(data for event, data in first_events if event == "done")
    assert start["is_simulated"] is True
    assert done["status"] == "COMPLETED"
    assert "[DETERMINISTIC MOCK]" in done["content"]

    second = client.post(
        f"/api/v1/chat/conversations/{conversation_id}/messages/stream",
        headers=headers,
        json={"content": "Tell me more", "idempotency_key": "chat-idempotency-key-0002"},
    )
    assert second.status_code == 200, second.text
    assert _events(second.text)[-1][1]["status"] == "COMPLETED"

    replay = client.post(
        f"/api/v1/chat/conversations/{conversation_id}/messages/stream",
        headers=headers,
        json=payload,
    )
    assert replay.status_code == 200
    replay_start = next(data for event, data in _events(replay.text) if event == "start")
    assert replay_start["message_id"] == start["message_id"]

    messages = client.get(f"/api/v1/chat/conversations/{conversation_id}/messages", headers=headers)
    assert messages.status_code == 200
    assert [row["role"] for row in messages.json()] == ["USER", "ASSISTANT", "USER", "ASSISTANT"]
    assert messages.json()[1]["content"] == done["content"]
    assert db_session.query(ChatMessage).filter(ChatMessage.owner_user_id == owner.id).count() == 4


def test_provider_readiness_disables_fake_adapter_in_production(client, db_session, monkeypatch):
    _, headers = _user(db_session, "chat-provider-status")
    production_settings = Settings(
        DATABASE_URL="sqlite:///:memory:",
        APP_SIGNING_SECRET="isolated-test-signing-secret-long-enough",
        ENVIRONMENT="production",
        CHAT_PROVIDER="deterministic_fake",
    )
    monkeypatch.setattr(chat_api, "get_settings", lambda: production_settings)
    response = client.get("/api/v1/chat/provider/status", headers=headers)
    assert response.status_code == 200
    assert response.json()["configured"] is False
    assert response.json()["is_simulated"] is False
    assert "production" in response.json()["notice"].lower() or "adapter" in response.json()["notice"].lower()


def test_chat_rate_limit_blocks_new_messages_but_allows_idempotent_replay(client, db_session, monkeypatch):
    _, headers = _user(db_session, "chat-rate-limit")
    settings = Settings(
        DATABASE_URL="sqlite:///:memory:",
        APP_SIGNING_SECRET="isolated-test-signing-secret-long-enough",
        CHAT_RATE_LIMIT_PER_MINUTE=1,
    )
    monkeypatch.setattr(chat_api, "get_settings", lambda: settings)
    conversation = client.post("/api/v1/chat/conversations", headers=headers, json={}).json()
    path = f"/api/v1/chat/conversations/{conversation['id']}/messages/stream"
    first_payload = {"content": "First message", "idempotency_key": "chat-rate-limit-first-0001"}

    first = client.post(path, headers=headers, json=first_payload)
    assert first.status_code == 200
    replay = client.post(path, headers=headers, json=first_payload)
    assert replay.status_code == 200
    assert _events(replay.text)[-1][1]["status"] == "COMPLETED"
    limited = client.post(
        path,
        headers=headers,
        json={"content": "Second message", "idempotency_key": "chat-rate-limit-second-0001"},
    )
    assert limited.status_code == 429


def test_chat_conversations_context_and_messages_are_owner_private(client, db_session):
    owner, owner_headers = _user(db_session, "chat-private-owner")
    other, other_headers = _user(db_session, "chat-private-other")
    context = CompanyContext(owner_user_id=owner.id, name="Private Context", version=1)
    db_session.add(context)
    db_session.commit()

    created = client.post(
        "/api/v1/chat/conversations",
        headers=owner_headers,
        json={"company_context_id": str(context.id)},
    )
    assert created.status_code == 201
    conversation_id = created.json()["id"]
    assert client.get("/api/v1/chat/conversations", headers=other_headers).json() == []
    assert client.get(f"/api/v1/chat/conversations/{conversation_id}/messages", headers=other_headers).status_code == 404
    assert client.patch(
        f"/api/v1/chat/conversations/{conversation_id}",
        headers=other_headers,
        json={"title": "Stolen"},
    ).status_code == 404
    assert client.post(
        "/api/v1/chat/conversations",
        headers=other_headers,
        json={"company_context_id": str(context.id)},
    ).status_code == 404


def test_fake_context_tool_creates_only_authorized_source_citations(client, db_session):
    owner, headers = _user(db_session, "chat-tool-owner")
    context = CompanyContext(owner_user_id=owner.id, name="Asteria Labs", industry="Biotech", version=1)
    db_session.add(context)
    db_session.commit()
    conversation = client.post(
        "/api/v1/chat/conversations",
        headers=headers,
        json={"company_context_id": str(context.id)},
    ).json()

    response = client.post(
        f"/api/v1/chat/conversations/{conversation['id']}/messages/stream",
        headers=headers,
        json={"content": "Tell me about our company context", "idempotency_key": "chat-context-tool-0001"},
    )
    assert response.status_code == 200
    events = _events(response.text)
    assert any(event == "tool" and data["status"] == "SUCCEEDED" for event, data in events)
    message = next(data for event, data in events if event == "done")
    assert "Asteria Labs" in message["content"]
    assert len(message["citations"]) == 1
    citation = client.get(f"/api/v1/chat/citations/{message['citations'][0]['id']}", headers=headers)
    assert citation.status_code == 200
    assert citation.json()["source_type"] == "COMPANY_CONTEXT"


def test_chat_tool_registry_rejects_unknown_invalid_and_unauthorized_calls(client, db_session):
    owner, _ = _user(db_session, "chat-tool-auth-owner")
    other, _ = _user(db_session, "chat-tool-auth-other")
    context = CompanyContext(owner_user_id=owner.id, name="Owned Context", version=1)
    db_session.add(context)
    db_session.commit()
    registry = ChatToolRegistry(timeout_seconds=1)

    for kwargs, expected_code in (
        ({"name": "unrestricted_sql", "arguments": {}}, "TOOL_NOT_ALLOWED"),
        ({"name": "get_company_context", "arguments": {"owner_user_id": str(owner.id)}}, "TOOL_INVALID_INPUT"),
        ({"name": "get_company_context", "arguments": {}}, "TOOL_FORBIDDEN"),
    ):
        try:
            registry.execute(
                **kwargs,
                owner_user_id=other.id,
                context_id=context.id if kwargs["name"] == "get_company_context" else None,
            )
        except ToolFailure as exc:
            assert exc.code == expected_code
        else:
            raise AssertionError(f"Expected tool failure {expected_code}")


def test_provider_failure_persists_partial_output_and_retry_is_a_new_attempt(client, db_session):
    class PartialFailureProvider:
        provider_name = "test_failure"
        provider_mode = "TEST"
        is_simulated = True

        def stream_chat(self, request):
            yield ChatProviderEvent(event_type="delta", text="Partial output")
            raise RuntimeError("private provider error")

    owner, headers = _user(db_session, "chat-retry-owner")
    conversation = client.post("/api/v1/chat/conversations", headers=headers, json={}).json()
    app.dependency_overrides[get_chat_provider] = lambda: PartialFailureProvider()
    try:
        failed_response = client.post(
            f"/api/v1/chat/conversations/{conversation['id']}/messages/stream",
            headers=headers,
            json={"content": "Please answer", "idempotency_key": "chat-provider-error-0001"},
        )
        failed_events = _events(failed_response.text)
        failed = next(data for event, data in failed_events if event == "done")
        assert failed["status"] == "FAILED"
        assert failed["content"] == "Partial output"
        assert any(event == "error" for event, _ in failed_events)

        app.dependency_overrides[get_chat_provider] = lambda: DeterministicFakeChatProvider()
        retry = client.post(
            f"/api/v1/chat/messages/{failed['id']}/retry/stream",
            headers=headers,
            json={"idempotency_key": "chat-retry-attempt-key-0001"},
        )
        assert retry.status_code == 200
        retry_done = next(data for event, data in _events(retry.text) if event == "done")
        assert retry_done["status"] == "COMPLETED"
        assert retry_done["id"] != failed["id"]
        rows = client.get(
            f"/api/v1/chat/conversations/{conversation['id']}/messages",
            headers=headers,
        ).json()
        assert len([row for row in rows if row["role"] == "ASSISTANT"]) == 2
    finally:
        app.dependency_overrides.pop(get_chat_provider, None)


def test_chat_cancel_request_is_owner_scoped_and_persisted(client, db_session):
    owner, headers = _user(db_session, "chat-cancel-owner")
    _, other_headers = _user(db_session, "chat-cancel-other")
    conversation = client.post("/api/v1/chat/conversations", headers=headers, json={}).json()
    user_message = ChatMessage(
        owner_user_id=owner.id,
        conversation_id=uuid.UUID(conversation["id"]),
        sequence=1,
        role="USER",
        content="Please stop",
        status="COMPLETED",
        idempotency_key="chat-cancel-user-message-0001",
        metadata_json={},
        cancel_requested=False,
        created_at=utc_now(),
        updated_at=utc_now(),
        completed_at=utc_now(),
    )
    db_session.add(user_message)
    db_session.flush()
    assistant = ChatMessage(
        owner_user_id=owner.id,
        conversation_id=uuid.UUID(conversation["id"]),
        sequence=2,
        role="ASSISTANT",
        content="",
        status="QUEUED",
        reply_to_message_id=user_message.id,
        metadata_json={},
        cancel_requested=False,
        created_at=utc_now(),
        updated_at=utc_now(),
    )
    db_session.add(assistant)
    db_session.commit()

    path = f"/api/v1/chat/messages/{assistant.id}/cancel"
    assert client.post(path, headers=other_headers).status_code == 404
    response = client.post(path, headers=headers)
    assert response.status_code == 200
    assert response.json()["status"] == "CANCELLATION_REQUESTED"
    db_session.refresh(assistant)
    assert assistant.cancel_requested is True

    conversation_row = db_session.get(ChatConversation, uuid.UUID(conversation["id"]))
    events = list(stream_generation(
        assistant_message_id=assistant.id,
        user_message_id=user_message.id,
        conversation=conversation_row,
        provider=DeterministicFakeChatProvider(),
        model_name="deterministic-v1",
        registry=ChatToolRegistry(),
        request_timeout_seconds=5,
        max_output_tokens=2048,
        max_tool_rounds=0,
    ))
    assert any("event: cancelled" in event for event in events)
    db_session.refresh(assistant)
    assert assistant.status == "CANCELLED"
