"""Provider-independent chatbot APIs with owner-scoped persistence and SSE."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from datetime import timedelta
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.v1.deps import CurrentUserAccount
from app.core.config import get_settings
from app.db.revision13.base import utc_now
from app.db.revision13.models import (
    ChatCitation,
    ChatConversation,
    ChatMessage,
    ChatToolExecution,
    CompanyContext,
    UserAccount,
)
from app.db.session import get_db
from app.modules.chat.providers import (
    ChatProvider,
    ProviderNotConfiguredError,
    chat_provider_configuration,
    resolve_chat_provider,
)
from app.modules.chat.service import (
    _encode_event,
    load_conversation,
    require_chat_feature,
    serialize_conversation,
    serialize_message,
    stream_generation,
)
from app.modules.chat.tools import ChatToolRegistry, verify_citation_access

router = APIRouter(prefix="/api/v1/chat", tags=["Chat"])


class StrictRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CreateConversationRequest(StrictRequest):
    title: str | None = Field(default=None, max_length=240)
    company_context_id: uuid.UUID | None = None


class RenameConversationRequest(StrictRequest):
    title: str = Field(min_length=1, max_length=240)

    @field_validator("title")
    @classmethod
    def trim_title(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Conversation title is required")
        return value


class SendMessageRequest(StrictRequest):
    content: str = Field(min_length=1, max_length=12000)
    idempotency_key: str = Field(min_length=16, max_length=160)

    @field_validator("content")
    @classmethod
    def trim_content(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Message cannot be blank")
        return value


class RetryMessageRequest(StrictRequest):
    idempotency_key: str = Field(min_length=16, max_length=160)


def get_chat_provider() -> ChatProvider:
    settings = get_settings()
    provider_name, _, api_key = chat_provider_configuration(settings)
    try:
        return resolve_chat_provider(provider_name, settings.ENVIRONMENT, api_key)
    except ProviderNotConfiguredError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


def _tool_registry() -> ChatToolRegistry:
    return ChatToolRegistry(timeout_seconds=get_settings().CHAT_TOOL_TIMEOUT_SECONDS)


def _stream_response(iterator: Iterator[str]) -> StreamingResponse:
    return StreamingResponse(
        iterator,
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )


def _start_generation(
    *,
    assistant_id: uuid.UUID,
    user_message_id: uuid.UUID,
    conversation: ChatConversation,
    provider: ChatProvider,
    action: str = "send",
) -> StreamingResponse:
    settings = get_settings()
    _, model_name, _ = chat_provider_configuration(settings)
    return _stream_response(
        stream_generation(
            action=action,
            assistant_message_id=assistant_id,
            user_message_id=user_message_id,
            conversation=conversation,
            provider=provider,
            model_name=model_name,
            registry=_tool_registry(),
            request_timeout_seconds=settings.CHAT_REQUEST_TIMEOUT_SECONDS,
            max_output_tokens=settings.CHAT_MAX_OUTPUT_TOKENS,
            max_tool_rounds=settings.CHAT_MAX_TOOL_ROUNDS,
        )
    )


def _message_sequence(db: Session, conversation_id: uuid.UUID) -> int:
    return (db.scalar(select(func.max(ChatMessage.sequence)).where(ChatMessage.conversation_id == conversation_id)) or 0) + 1


def _new_assistant(
    db: Session,
    *,
    actor: UserAccount,
    conversation: ChatConversation,
    user_message_id: uuid.UUID,
    sequence: int,
    idempotency_key: str | None = None,
) -> ChatMessage:
    message = ChatMessage(
        owner_user_id=actor.id,
        conversation_id=conversation.id,
        sequence=sequence,
        role="ASSISTANT",
        content="",
        status="QUEUED",
        idempotency_key=idempotency_key,
        reply_to_message_id=user_message_id,
        metadata_json={"usage": None},
        cancel_requested=False,
        created_at=utc_now(),
        updated_at=utc_now(),
    )
    db.add(message)
    return message


def _replay_completed(db: Session, assistant: ChatMessage) -> Iterator[str]:
    yield _encode_event(
        "start",
        {
            "message_id": str(assistant.id),
            "user_message_id": str(assistant.reply_to_message_id),
            "provider_mode": assistant.provider_mode,
            "provider_name": assistant.provider_name,
            "model_name": assistant.model_name,
            "is_simulated": assistant.provider_mode == "DETERMINISTIC_FAKE",
            "replayed": True,
        },
    )
    if assistant.content:
        yield _encode_event("delta", {"message_id": str(assistant.id), "text": assistant.content})
    citations = db.scalars(
        select(ChatCitation).where(
            ChatCitation.owner_user_id == assistant.owner_user_id,
            ChatCitation.message_id == assistant.id,
        )
    ).all()
    if citations:
        yield _encode_event(
            "citations",
            {
                "message_id": str(assistant.id),
                "items": [
                    {
                        "id": str(item.id),
                        "source_type": item.source_type,
                        "source_id": str(item.source_id),
                        "title": item.title,
                        "source_url": item.source_url,
                        "created_at": item.created_at.isoformat(),
                    }
                    for item in citations
                ],
            },
        )
    yield _encode_event("done", serialize_message(db, assistant))


@router.get("/provider/status")
def provider_status(actor: CurrentUserAccount) -> dict[str, Any]:
    settings = get_settings()
    provider_name, model_name, api_key = chat_provider_configuration(settings)
    try:
        provider = resolve_chat_provider(provider_name, settings.ENVIRONMENT, api_key)
    except ProviderNotConfiguredError:
        return {
            "configured": False,
            "provider_name": provider_name,
            "model_name": model_name,
            "provider_mode": None,
            "is_simulated": False,
            "notice": "No chat provider adapter is configured for this environment.",
        }
    return {
        "configured": True,
        "provider_name": provider.provider_name,
        "model_name": model_name,
        "provider_mode": provider.provider_mode,
        "is_simulated": provider.is_simulated,
        "notice": (
            "DETERMINISTIC MOCK mode active. Responses are local simulations, not live model output."
            if provider.is_simulated
            else "Configured provider is available."
        ),
    }


@router.get("/contexts")
def list_chat_contexts(
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    require_chat_feature(db, actor, "create")
    contexts = db.scalars(
        select(CompanyContext)
        .where(CompanyContext.owner_user_id == actor.id)
        .order_by(CompanyContext.name)
    ).all()
    return [{"id": item.id, "name": item.name, "industry": item.industry} for item in contexts]


@router.get("/conversations")
def list_conversations(
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
    limit: int = Query(default=50, ge=1, le=100),
) -> list[dict[str, Any]]:
    require_chat_feature(db, actor, "read")
    rows = db.scalars(
        select(ChatConversation)
        .where(ChatConversation.owner_user_id == actor.id)
        .order_by(ChatConversation.updated_at.desc(), ChatConversation.id)
        .limit(limit)
    ).all()
    return [serialize_conversation(db, row) for row in rows]


@router.post("/conversations", status_code=status.HTTP_201_CREATED)
def create_conversation(
    body: CreateConversationRequest,
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    require_chat_feature(db, actor, "create")
    if body.company_context_id is not None:
        owned_context = db.scalar(
            select(CompanyContext.id).where(
                CompanyContext.id == body.company_context_id,
                CompanyContext.owner_user_id == actor.id,
            )
        )
        if owned_context is None:
            raise HTTPException(status_code=404, detail="Company Context not found")
    title = (body.title or "New conversation").strip() or "New conversation"
    now = utc_now()
    row = ChatConversation(
        owner_user_id=actor.id,
        company_context_id=body.company_context_id,
        title=title[:240],
        created_at=now,
        updated_at=now,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return serialize_conversation(db, row)


@router.patch("/conversations/{conversation_id}")
def rename_conversation(
    conversation_id: uuid.UUID,
    body: RenameConversationRequest,
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    require_chat_feature(db, actor, "create")
    row = load_conversation(db, conversation_id, actor)
    row.title = body.title
    row.updated_at = utc_now()
    db.commit()
    db.refresh(row)
    return serialize_conversation(db, row)


@router.get("/conversations/{conversation_id}/messages")
def list_messages(
    conversation_id: uuid.UUID,
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
    limit: int = Query(default=200, ge=1, le=200),
) -> list[dict[str, Any]]:
    require_chat_feature(db, actor, "read")
    conversation = load_conversation(db, conversation_id, actor)
    rows = db.scalars(
        select(ChatMessage)
        .where(
            ChatMessage.owner_user_id == actor.id,
            ChatMessage.conversation_id == conversation.id,
        )
        .order_by(ChatMessage.sequence.desc())
        .limit(limit)
    ).all()
    return [serialize_message(db, row) for row in reversed(rows)]


@router.post("/conversations/{conversation_id}/messages/stream")
def send_message(
    conversation_id: uuid.UUID,
    body: SendMessageRequest,
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
    provider: ChatProvider = Depends(get_chat_provider),
) -> StreamingResponse:
    require_chat_feature(db, actor, "send")
    conversation = load_conversation(db, conversation_id, actor)
    existing_user = db.scalar(
        select(ChatMessage).where(
            ChatMessage.owner_user_id == actor.id,
            ChatMessage.conversation_id == conversation.id,
            ChatMessage.role == "USER",
            ChatMessage.idempotency_key == body.idempotency_key,
        )
    )
    if existing_user is not None:
        assistant = db.scalar(
            select(ChatMessage).where(
                ChatMessage.owner_user_id == actor.id,
                ChatMessage.conversation_id == conversation.id,
                ChatMessage.reply_to_message_id == existing_user.id,
                ChatMessage.role == "ASSISTANT",
            )
        )
        if assistant is None:
            raise HTTPException(status_code=409, detail="The message is already being accepted; refresh conversation history.")
        if assistant.status == "COMPLETED":
            return _stream_response(_replay_completed(db, assistant))
        raise HTTPException(status_code=409, detail="This message has already been processed; use Retry for a failed response.")

    rate_window_start = utc_now() - timedelta(minutes=1)
    accepted_messages = db.scalar(
        select(func.count(ChatMessage.id)).where(
            ChatMessage.owner_user_id == actor.id,
            ChatMessage.role == "USER",
            ChatMessage.created_at >= rate_window_start,
        )
    ) or 0
    if accepted_messages >= get_settings().CHAT_RATE_LIMIT_PER_MINUTE:
        raise HTTPException(status_code=429, detail="Chat message rate limit reached; wait before sending another message.")

    if len(body.content) > get_settings().CHAT_MAX_MESSAGE_CHARS:
        raise HTTPException(status_code=422, detail="Message exceeds the configured character limit")
    sequence = _message_sequence(db, conversation.id)
    now = utc_now()
    user_message = ChatMessage(
        owner_user_id=actor.id,
        conversation_id=conversation.id,
        sequence=sequence,
        role="USER",
        content=body.content,
        status="COMPLETED",
        idempotency_key=body.idempotency_key,
        metadata_json={},
        cancel_requested=False,
        created_at=now,
        updated_at=now,
        completed_at=now,
    )
    try:
        db.add(user_message)
        db.flush()
        assistant = _new_assistant(
            db,
            actor=actor,
            conversation=conversation,
            user_message_id=user_message.id,
            sequence=sequence + 1,
        )
        if conversation.title == "New conversation":
            conversation.title = body.content[:68].strip() or "New conversation"
        conversation.updated_at = now
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="The conversation changed. Retry with the same message key.") from exc
    db.refresh(assistant)
    db.refresh(conversation)
    return _start_generation(
        assistant_id=assistant.id,
        user_message_id=user_message.id,
        conversation=conversation,
        provider=provider,
    )


@router.post("/messages/{message_id}/retry/stream")
def retry_message(
    message_id: uuid.UUID,
    body: RetryMessageRequest,
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
    provider: ChatProvider = Depends(get_chat_provider),
) -> StreamingResponse:
    require_chat_feature(db, actor, "retry")
    failed = db.scalar(
        select(ChatMessage).where(
            ChatMessage.id == message_id,
            ChatMessage.owner_user_id == actor.id,
            ChatMessage.role == "ASSISTANT",
        )
    )
    if failed is None:
        raise HTTPException(status_code=404, detail="Assistant message not found")
    if failed.status not in {"FAILED", "CANCELLED"} or failed.reply_to_message_id is None:
        raise HTTPException(status_code=409, detail="Only a failed or cancelled response can be retried")
    conversation = load_conversation(db, failed.conversation_id, actor)
    previous_retry = db.scalar(
        select(ChatMessage).where(
            ChatMessage.owner_user_id == actor.id,
            ChatMessage.conversation_id == conversation.id,
            ChatMessage.idempotency_key == body.idempotency_key,
        )
    )
    if previous_retry:
        if previous_retry.status == "COMPLETED":
            return _stream_response(_replay_completed(db, previous_retry))
        raise HTTPException(status_code=409, detail="This retry key has already been used")
    attempts = db.scalar(
        select(func.count(ChatMessage.id)).where(
            ChatMessage.owner_user_id == actor.id,
            ChatMessage.conversation_id == conversation.id,
            ChatMessage.reply_to_message_id == failed.reply_to_message_id,
            ChatMessage.role == "ASSISTANT",
        )
    ) or 0
    if attempts >= get_settings().CHAT_MAX_RETRIES + 1:
        raise HTTPException(status_code=409, detail="The configured retry limit has been reached")
    assistant = _new_assistant(
        db,
        actor=actor,
        conversation=conversation,
        user_message_id=failed.reply_to_message_id,
        sequence=_message_sequence(db, conversation.id),
        idempotency_key=body.idempotency_key,
    )
    conversation.updated_at = utc_now()
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="A retry with this idempotency key was already accepted") from exc
    db.refresh(assistant)
    db.refresh(conversation)
    user_message = db.get(ChatMessage, failed.reply_to_message_id)
    if user_message is None or user_message.owner_user_id != actor.id:
        raise HTTPException(status_code=404, detail="Original user message not found")
    return _start_generation(
        action="retry",
        assistant_id=assistant.id,
        user_message_id=user_message.id,
        conversation=conversation,
        provider=provider,
    )


@router.post("/messages/{message_id}/cancel")
def cancel_message(
    message_id: uuid.UUID,
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    require_chat_feature(db, actor, "cancel")
    message = db.scalar(
        select(ChatMessage).where(
            ChatMessage.id == message_id,
            ChatMessage.owner_user_id == actor.id,
            ChatMessage.role == "ASSISTANT",
        )
    )
    if message is None:
        raise HTTPException(status_code=404, detail="Assistant message not found")
    if message.status not in {"QUEUED", "STREAMING"}:
        raise HTTPException(status_code=409, detail="This response is no longer active")
    message.cancel_requested = True
    message.updated_at = utc_now()
    db.commit()
    return {"message_id": message.id, "status": "CANCELLATION_REQUESTED"}


@router.get("/citations/{citation_id}")
def get_citation(
    citation_id: uuid.UUID,
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    require_chat_feature(db, actor, "read")
    citation = db.scalar(
        select(ChatCitation).where(
            ChatCitation.id == citation_id,
            ChatCitation.owner_user_id == actor.id,
        )
    )
    if citation is None:
        raise HTTPException(status_code=404, detail="Citation not found")
    conversation = load_conversation(db, citation.conversation_id, actor)
    if not verify_citation_access(
        owner_user_id=actor.id,
        conversation=conversation,
        citation_type=citation.source_type,
        source_id=citation.source_id,
    ):
        raise HTTPException(status_code=404, detail="Citation source is no longer available")
    return {
        "id": citation.id,
        "source_type": citation.source_type,
        "source_id": citation.source_id,
        "title": citation.title,
        "source_url": citation.source_url,
        "created_at": citation.created_at,
    }


@router.get("/conversations/{conversation_id}/tool-executions")
def list_tool_executions(
    conversation_id: uuid.UUID,
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    require_chat_feature(db, actor, "read")
    conversation = load_conversation(db, conversation_id, actor)
    rows = db.scalars(
        select(ChatToolExecution)
        .where(
            ChatToolExecution.owner_user_id == actor.id,
            ChatToolExecution.conversation_id == conversation.id,
        )
        .order_by(ChatToolExecution.started_at, ChatToolExecution.id)
    ).all()
    return [
        {
            "id": row.id,
            "message_id": row.message_id,
            "tool_name": row.tool_name,
            "status": row.status,
            "error_code": row.error_code,
            "started_at": row.started_at,
            "finished_at": row.finished_at,
            "duration_ms": row.duration_ms,
        }
        for row in rows
    ]
