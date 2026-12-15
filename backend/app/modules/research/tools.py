"""Read-only, owner- and scope-authorized research tools."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeoutError
from dataclasses import dataclass
from time import monotonic
from typing import Any, Callable
import uuid

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.db.revision13.models import (
    CompanyContext,
    CompanyProduct,
    CompanySourceCheck,
    CompanyWebsiteSource,
    Competitor,
    ResearchToolExecution,
    SourceUrlApproval,
)
from app.db.session import session_scope
from app.modules.companies.evidence import storage_key


class StrictToolModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ContextInput(StrictToolModel):
    pass


class SourceInput(StrictToolModel):
    source_id: uuid.UUID


class CompetitorInput(StrictToolModel):
    competitor_id: uuid.UUID


class CompetitorUrlsInput(StrictToolModel):
    competitor_id: uuid.UUID


class ResearchToolOutput(StrictToolModel):
    data: dict[str, Any]


class ToolFailure(RuntimeError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class ResearchScope:
    owner_user_id: uuid.UUID
    job_id: uuid.UUID
    iteration_id: uuid.UUID
    task_id: uuid.UUID
    company_context_id: uuid.UUID | None
    competitor_ids: tuple[uuid.UUID, ...]
    source_ids: tuple[uuid.UUID, ...]


@dataclass(frozen=True)
class ToolDefinition:
    name: str
    description: str
    input_schema: type[BaseModel]
    output_schema: type[BaseModel]
    timeout_seconds: int
    handler: Callable[[dict[str, Any], ResearchScope], dict[str, Any]]


def _read_context(args: dict[str, Any], scope: ResearchScope) -> dict[str, Any]:
    del args
    if scope.company_context_id is None:
        raise ToolFailure("TOOL_SCOPE_DENIED", "The research job has no selected Company Context.")
    with session_scope() as db:
        context = db.scalar(
            select(CompanyContext).where(
                CompanyContext.id == scope.company_context_id,
                CompanyContext.owner_user_id == scope.owner_user_id,
            )
        )
        if context is None:
            raise ToolFailure("TOOL_SCOPE_DENIED", "The selected Company Context is unavailable.")
        products = db.scalars(
            select(CompanyProduct)
            .where(
                CompanyProduct.owner_user_id == scope.owner_user_id,
                CompanyProduct.company_context_id == context.id,
            )
            .order_by(CompanyProduct.created_at)
            .limit(50)
        ).all()
        return {
            "data": {
                "id": str(context.id),
                "name": context.name,
                "website": context.website,
                "industry": context.industry,
                "description": context.description,
                "profile": context.profile or {},
                "products": [
                    {"name": product.name, "description": product.description}
                    for product in products
                ],
            }
        }


def _read_source(args: dict[str, Any], scope: ResearchScope) -> dict[str, Any]:
    source_id = args["source_id"]
    if source_id not in scope.source_ids:
        raise ToolFailure("TOOL_SCOPE_DENIED", "The source was not approved for this research job.")
    with session_scope() as db:
        source = db.scalar(
            select(CompanyWebsiteSource).where(
                CompanyWebsiteSource.id == source_id,
                CompanyWebsiteSource.owner_user_id == scope.owner_user_id,
                CompanyWebsiteSource.company_context_id == scope.company_context_id,
                CompanyWebsiteSource.approval_user_id == scope.owner_user_id,
                CompanyWebsiteSource.status != "REVOKED",
            )
        )
        company = db.get(CompanyContext, scope.company_context_id) if scope.company_context_id else None
        if source is None or company is None or company.owner_user_id != scope.owner_user_id:
            raise ToolFailure("TOOL_SCOPE_DENIED", "The approved source is unavailable.")
        check = db.scalar(
            select(CompanySourceCheck)
            .where(
                CompanySourceCheck.owner_user_id == scope.owner_user_id,
                CompanySourceCheck.company_context_id == source.company_context_id,
                CompanySourceCheck.website_source_id == source.id,
            )
            .order_by(CompanySourceCheck.checked_at.desc())
            .limit(1)
        )
        return {
            "data": {
                "id": str(source.id),
                "url": source.source_url,
                "workspace": storage_key(company),
                "approved_at": source.approved_at.timestamp(),
                "status": check.status if check else "NOT_READ",
                "provider_mode": check.adapter_mode if check else None,
                "title": check.page_title if check else None,
                "content_text": check.content_text if check else None,
            }
        }


def _read_competitor(args: dict[str, Any], scope: ResearchScope) -> dict[str, Any]:
    competitor_id = args["competitor_id"]
    if competitor_id not in scope.competitor_ids:
        raise ToolFailure("TOOL_SCOPE_DENIED", "The competitor was not selected for this research job.")
    with session_scope() as db:
        competitor = db.scalar(
            select(Competitor).where(
                Competitor.id == competitor_id,
                Competitor.owner_user_id == scope.owner_user_id,
                Competitor.approval_status == "APPROVED",
            )
        )
        if competitor is None:
            raise ToolFailure("TOOL_SCOPE_DENIED", "The approved competitor is unavailable.")
        return {
            "data": {
                "id": str(competitor.id),
                "name": competitor.name,
                "website": competitor.website,
                "industry": competitor.industry,
                "description": competitor.description,
                "profile": competitor.profile or {},
                "classification": competitor.classification,
            }
        }


def _list_approved_competitor_urls(args: dict[str, Any], scope: ResearchScope) -> dict[str, Any]:
    competitor_id = args["competitor_id"]
    if competitor_id not in scope.competitor_ids:
        raise ToolFailure("TOOL_SCOPE_DENIED", "The competitor was not selected for this research job.")
    with session_scope() as db:
        competitor = db.scalar(
            select(Competitor).where(
                Competitor.id == competitor_id,
                Competitor.owner_user_id == scope.owner_user_id,
                Competitor.approval_status == "APPROVED",
            )
        )
        if competitor is None:
            raise ToolFailure("TOOL_SCOPE_DENIED", "The approved competitor is unavailable.")
        approvals = db.scalars(
            select(SourceUrlApproval).where(
                SourceUrlApproval.owner_user_id == scope.owner_user_id,
                SourceUrlApproval.competitor_id == competitor_id,
                SourceUrlApproval.scope == "COMPETITOR_CRAWL",
                SourceUrlApproval.status == "APPROVED",
            ).order_by(SourceUrlApproval.approved_at)
        ).all()
        return {"data": {"urls": [
            {"id": str(item.id), "url": item.url, "workspace": storage_key(competitor),
             "approved_at": item.approved_at.timestamp()} for item in approvals
        ]}}


class ResearchToolRegistry:
    """Runs only registered, read-only tools over IDs selected by the owner."""

    def __init__(self, *, timeout_seconds: int = 5) -> None:
        self._tools = {
            "read_selected_context": ToolDefinition(
                "read_selected_context",
                "Read the Company Context selected for this research job.",
                ContextInput,
                ResearchToolOutput,
                timeout_seconds,
                _read_context,
            ),
            "read_approved_source": ToolDefinition(
                "read_approved_source",
                "Read only previously checked content from a selected approved website source.",
                SourceInput,
                ResearchToolOutput,
                timeout_seconds,
                _read_source,
            ),
            "read_selected_competitor": ToolDefinition(
                "read_selected_competitor",
                "Read a selected approved competitor profile.",
                CompetitorInput,
                ResearchToolOutput,
                timeout_seconds,
                _read_competitor,
            ),
            "list_approved_competitor_urls": ToolDefinition(
                "list_approved_competitor_urls",
                "List only explicitly approved crawl URLs for a selected approved competitor.",
                CompetitorUrlsInput,
                ResearchToolOutput,
                timeout_seconds,
                _list_approved_competitor_urls,
            ),
        }

    def available(self) -> list[dict[str, Any]]:
        return [
            {
                "name": tool.name,
                "description": tool.description,
                "input_schema": tool.input_schema.model_json_schema(),
                "output_schema": tool.output_schema.model_json_schema(),
                "timeout_seconds": tool.timeout_seconds,
            }
            for tool in self._tools.values()
        ]

    def execute(
        self,
        *,
        name: str,
        arguments: dict[str, Any],
        scope: ResearchScope,
    ) -> dict[str, Any]:
        definition = self._tools.get(name)
        if definition is None:
            raise ToolFailure("TOOL_NOT_ALLOWED", "This research tool is not registered.")
        started = monotonic()
        started_at = _now()
        status = "FAILED"
        output: dict[str, Any] | None = None
        error_message: str | None = None
        executor = ThreadPoolExecutor(max_workers=1)
        try:
            validated_input = definition.input_schema.model_validate(arguments).model_dump()
            future = executor.submit(definition.handler, validated_input, scope)
            raw_output = future.result(timeout=definition.timeout_seconds)
            output = definition.output_schema.model_validate(raw_output).model_dump(mode="json")
            status = "SUCCEEDED"
            return output
        except ValidationError as exc:
            error_message = "Tool input did not match its registered schema."
            raise ToolFailure("TOOL_INVALID_INPUT", error_message) from exc
        except FutureTimeoutError as exc:
            error_message = "The research tool exceeded its execution timeout."
            status = "TIMED_OUT"
            raise ToolFailure("TOOL_TIMEOUT", error_message) from exc
        except ToolFailure as exc:
            error_message = str(exc)
            raise
        except SQLAlchemyError as exc:
            error_message = "The research tool could not complete its authorized read."
            raise ToolFailure("TOOL_FAILED", error_message) from exc
        finally:
            executor.shutdown(wait=False, cancel_futures=True)
            self._persist_execution(
                scope=scope,
                name=name,
                arguments=arguments,
                output=output,
                status=status,
                error_message=error_message,
                started_at=started_at,
                duration_ms=int((monotonic() - started) * 1000),
            )

    @staticmethod
    def _persist_execution(
        *,
        scope: ResearchScope,
        name: str,
        arguments: dict[str, Any],
        output: dict[str, Any] | None,
        status: str,
        error_message: str | None,
        started_at,
        duration_ms: int,
    ) -> None:
        with session_scope() as db:
            db.add(
                ResearchToolExecution(
                    owner_user_id=scope.owner_user_id,
                    research_job_id=scope.job_id,
                    iteration_id=scope.iteration_id,
                    task_id=scope.task_id,
                    tool_name=name,
                    tool_input=arguments,
                    tool_output=output,
                    status=status,
                    error_message=error_message,
                    started_at=started_at,
                    completed_at=_now(),
                    duration_ms=duration_ms,
                )
            )
            db.commit()


def _now():
    from app.db.revision13.base import utc_now

    return utc_now()
