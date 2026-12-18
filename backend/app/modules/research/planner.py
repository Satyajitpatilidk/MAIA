"""Provider-neutral structured planner with strict scope and graph validation."""

from __future__ import annotations

import json
import re
from typing import Any

from pydantic import ValidationError

from app.core.config import Settings
from app.modules.chat.providers import (
    ChatProvider,
    ChatProviderEvent,
    ChatProviderRequest,
    chat_provider_configuration,
)
from app.modules.integrations.instagram import SOURCE_REF
from app.modules.research.registry import AgentRegistry
from app.modules.research.schemas import CreateResearchRequest, PlanTask, ResearchPlan
from app.modules.research.social_posts import POST_ANALYST


class PlannerError(RuntimeError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def plan_research(
    *,
    request: CreateResearchRequest,
    provider: ChatProvider,
    settings: Settings,
    registry: AgentRegistry,
    agent_status: list[dict[str, Any]],
    company_context: dict[str, Any] | None = None,
) -> ResearchPlan:
    """Build and validate a dynamic plan without widening approved scope."""
    status_by_name = {item["name"]: item for item in agent_status}
    allowed_refs = _allowed_source_refs(request)
    if _requests_instagram(request) and _agent_available("instagram", status_by_name):
        allowed_refs.add(SOURCE_REF)
    if provider.is_simulated:
        raw_plan = _mock_plan(request, status_by_name, allowed_refs)
    else:
        raw_plan = _provider_plan(
            request=request,
            provider=provider,
            settings=settings,
            agents=[item for item in agent_status if item["name"] != "reddit"],
            allowed_source_refs=allowed_refs,
            company_context=company_context,
        )
    try:
        plan = ResearchPlan.model_validate(raw_plan)
        if SOURCE_REF in allowed_refs and _agent_available(POST_ANALYST, status_by_name):
            plan = _with_post_analysis(plan, request, status_by_name)
    except ValidationError as exc:
        raise PlannerError("INVALID_PLAN", "The Planner returned a plan that failed strict schema validation.") from exc

    _validate_scope(plan, request, allowed_refs, registry, status_by_name)
    return plan


def _allowed_source_refs(request: CreateResearchRequest) -> set[str]:
    references = {
        *(f"website:{source_id}" for source_id in request.source_ids),
        *(f"competitor:{competitor_id}" for competitor_id in request.competitor_ids),
    }
    if request.company_context_id:
        references.add(f"context:{request.company_context_id}")
    return references


def _agent_available(name: str, agent_status: dict[str, dict[str, Any]]) -> bool:
    agent = agent_status.get(name)
    return bool(agent and agent["available"])


def _requests_instagram(request: CreateResearchRequest) -> bool:
    social_focus = {"Social media strategy", "Content patterns"}
    return bool(request.instagram_username) or "instagram" in request.objective.casefold() or bool(
        social_focus.intersection(request.research_focus)
    )


def _with_post_analysis(
    plan: ResearchPlan, request: CreateResearchRequest, status: dict[str, dict[str, Any]],
) -> ResearchPlan:
    if any(task.selected_agent == POST_ANALYST for task in plan.tasks):
        return plan
    tasks = list(plan.tasks)
    source_task = next((
        task for task in tasks
        if task.selected_agent == "instagram" and task.availability_status == "AVAILABLE"
        and task.permitted_source_refs == [SOURCE_REF]
    ), None)
    if source_task is None:
        source_task = _make_task(
            task_id="instagram-post-collection",
            objective="Collect recent posts from the selected Instagram account.",
            agent="instagram", refs=[SOURCE_REF], focus=request.research_focus,
            request=request, status=status, priority=30,
            explanation="Collect post evidence before analyzing it.",
        )
        tasks.append(source_task)
    analyst = _make_task(
        task_id="instagram-post-analysis",
        objective="Analyze the collected Instagram posts for the approved objective and focus.",
        agent=POST_ANALYST, refs=[SOURCE_REF], focus=request.research_focus,
        request=request, status=status, dependencies=[source_task.task_id], priority=45,
        explanation="Cite collected posts and propose content tests grounded in the sample.",
    )
    tasks.append(analyst)
    tasks = [
        task.model_copy(update={
            "dependencies": list(dict.fromkeys([*task.dependencies, source_task.task_id, analyst.task_id])),
        }) if task.selected_agent == "synthesizer" else task
        for task in tasks
    ]
    return ResearchPlan.model_validate({**plan.model_dump(), "tasks": [task.model_dump() for task in tasks]})


def _make_task(
    *,
    task_id: str,
    objective: str,
    agent: str,
    refs: list[str],
    focus: list[str],
    request: CreateResearchRequest,
    status: dict[str, dict[str, Any]],
    dependencies: list[str] | None = None,
    priority: int = 50,
    parallel: bool = True,
    approval: bool | None = None,
    explanation: str,
) -> PlanTask:
    definition = status.get(agent)
    available = _agent_available(agent, status)
    reason = None if available else (
        (definition or {}).get("reason") or f"The registered {agent} adapter is unavailable."
    )
    return PlanTask(
        task_id=task_id,
        objective=objective,
        selected_agent=agent,
        input_requirements=refs,
        dependencies=dependencies or [],
        permitted_source_refs=refs,
        focus_areas=focus,
        availability_status="AVAILABLE" if available else "SKIPPED",
        availability_reason=reason,
        execution_priority=priority,
        parallel_execution_possible=parallel,
        user_approval_required=request.require_approval if approval is None else approval,
        explanation=explanation,
    )


def _mock_plan(
    request: CreateResearchRequest,
    agent_status: dict[str, dict[str, Any]],
    allowed_refs: set[str],
) -> dict[str, Any]:
    """Deterministic mock planner selects only work supported by the request."""
    tasks: list[PlanTask] = []
    limitations: list[str] = []
    all_refs = sorted(allowed_refs)
    focus = request.research_focus

    for ref in all_refs:
        source_type, _, _ = ref.partition(":")
        if source_type == "context":
            task_id = "reader-context"
            explanation = "Read the explicitly selected Company Context."
        elif source_type == "website":
            task_id = f"reader-source-{len([task for task in tasks if task.task_id.startswith('reader-source-')]) + 1}"
            explanation = "Read cached content from an explicitly approved website source."
        elif source_type == "instagram":
            continue
        else:
            task_id = f"reader-competitor-{len([task for task in tasks if task.task_id.startswith('reader-competitor-')]) + 1}"
            explanation = "Read the explicitly selected approved competitor profile."
        tasks.append(
            _make_task(
                task_id=task_id,
                objective=f"Extract evidence relevant to {', '.join(focus)} from the selected record.",
                agent="reader",
                refs=[ref],
                focus=focus,
                request=request,
                status=agent_status,
                priority=10,
                explanation=explanation,
            )
        )

    intent = request.objective.casefold()
    asks_discovery = any(
        phrase in intent
        for phrase in ("discover competitor", "find competitor", "identify competitor", "market map")
    )
    if asks_discovery:
        if request.company_context_id and request.geographic_scope.tier:
            ref = f"context:{request.company_context_id}"
            tasks.append(
                _make_task(
                    task_id="discover-competitors",
                    objective=f"Explore competitor candidates within the approved {request.geographic_scope.tier} scope.",
                    agent="discover",
                    refs=[ref, *[r for r in all_refs if r.startswith("website:")]],
                    focus=focus,
                    request=request,
                    status=agent_status,
                    priority=20,
                    explanation="Use the registered Phase 3 Discover provider within the selected geography.",
                )
            )
        else:
            limitations.append(
                "Competitor discovery was not planned because a Company Context and geographic tier were not both selected."
            )

    asks_crawl = bool(re.search(r"\b(crawl|fetch|refresh|browse)\b", intent))
    if asks_crawl and request.source_ids:
        for index, source_id in enumerate(request.source_ids, start=1):
            tasks.append(
                _make_task(
                    task_id=f"crawler-source-{index}",
                    objective="Fetch only this explicitly approved source URL.",
                    agent="crawler",
                    refs=[f"website:{source_id}"],
                    focus=focus,
                    request=request,
                    status=agent_status,
                    priority=20,
                    explanation="The request asks to fetch a selected approved source.",
                )
            )

    social_focus = {"Social media strategy", "Content patterns"}
    asks_instagram = _requests_instagram(request)
    if asks_instagram:
        instagram_refs = [ref for ref in all_refs if ref.startswith("instagram:")]
        instagram_task = _make_task(
            task_id="instagram-review",
            objective="Review only explicitly authorized Instagram data for the approved focus.",
            agent="instagram",
            refs=instagram_refs,
            focus=[item for item in focus if item in social_focus] or focus,
            request=request,
            status=agent_status,
            priority=30,
            explanation="The objective or selected focus requests Instagram analysis.",
        )
        tasks.append(instagram_task)

    if not tasks:
        raise PlannerError("NO_AVAILABLE_TASKS", "The selected scope does not provide any plannable research tasks.")

    pre_synthesis_ids = [task.task_id for task in tasks]
    synthesizer = _make_task(
        task_id="synthesize-results",
        objective="Synthesize only persisted findings and cite their selected or simulated evidence.",
        agent="synthesizer",
        refs=all_refs,
        focus=focus,
        request=request,
        status=agent_status,
        dependencies=pre_synthesis_ids,
        priority=90,
        parallel=False,
        approval=False,
        explanation="Synthesis runs after all selected research tasks reach a terminal state.",
    )
    tasks.append(synthesizer)

    for task in tasks:
        if task.availability_status == "SKIPPED" and task.availability_reason:
            limitations.append(f"{task.selected_agent}: {task.availability_reason}")
    return {
        "tasks": [task.model_dump(mode="json") for task in tasks],
        "limitations": list(dict.fromkeys(limitations)),
        "explanation": (
            "The deterministic Planner selected agents from the approved objective, source IDs, "
            "focus areas, geography, and current agent availability."
        ),
    }


def _provider_plan(
    *,
    request: CreateResearchRequest,
    provider: ChatProvider,
    settings: Settings,
    agents: list[dict[str, Any]],
    allowed_source_refs: set[str],
    company_context: dict[str, Any] | None,
) -> dict[str, Any]:
    payload = {
        "objective": request.objective,
        "company_context_id": str(request.company_context_id) if request.company_context_id else None,
        "company_context": company_context,
        "instagram_username": request.instagram_username,
        "competitor_ids": [str(item) for item in request.competitor_ids],
        "source_ids": [str(item) for item in request.source_ids],
        "approved_geographic_scope": request.geographic_scope.model_dump(mode="json"),
        "approved_research_focus": request.research_focus,
        "user_constraints": request.user_constraints,
        "require_approval": request.require_approval,
        "available_agents": agents,
        "allowed_source_refs": sorted(allowed_source_refs),
    }
    prompt = (
        "Create a structured research execution plan. Select only registered agents. "
        "Use only the supplied approved sources and focus areas; do not broaden geography, "
        "sources, or research focus. Mark unavailable optional agents SKIPPED. "
        "The application adds the Post Analyst and its Instagram collection dependency for approved Instagram research. "
        "Return a single JSON object matching this schema, without private reasoning: "
        + json.dumps(ResearchPlan.model_json_schema())
    )
    response = provider.stream_chat(
        ChatProviderRequest(
            messages=[
                {"role": "system", "content": prompt},
                {"role": "user", "content": json.dumps(payload)},
            ],
            available_tools=(),
            model=chat_provider_configuration(settings)[1],
            timeout_seconds=settings.CHAT_REQUEST_TIMEOUT_SECONDS,
            max_output_tokens=settings.CHAT_MAX_OUTPUT_TOKENS,
            response_mime_type="application/json",
        )
    )
    output = "".join(
        event.text or ""
        for event in response
        if event.event_type == "delta"
    )
    try:
        return json.loads(output)
    except json.JSONDecodeError as exc:
        raise PlannerError("INVALID_PLAN_JSON", "The configured Planner provider did not return valid plan JSON.") from exc


def _validate_scope(
    plan: ResearchPlan,
    request: CreateResearchRequest,
    allowed_refs: set[str],
    registry: AgentRegistry,
    status_by_name: dict[str, dict[str, Any]],
) -> None:
    by_id = {task.task_id: task for task in plan.tasks}
    for task in plan.tasks:
        # Only the server can append a Reddit task after validating explicit consent.
        if task.selected_agent == "reddit" or task.task_id == "reddit-preview":
            raise PlannerError("RESEARCH_SCOPE_VIOLATION", "Reddit requires explicit source selection.")
        definition = registry.get(task.selected_agent)
        if definition is None:
            raise PlannerError("UNREGISTERED_AGENT", "The Planner selected an agent that is not registered.")
        if not set(task.permitted_source_refs).issubset(allowed_refs):
            raise PlannerError("RESEARCH_SCOPE_VIOLATION", "The Planner introduced a source outside the approved research scope.")
        if (
            SOURCE_REF in task.permitted_source_refs
            and task.selected_agent not in {"instagram", POST_ANALYST, "synthesizer"}
        ):
            raise PlannerError("RESEARCH_SCOPE_VIOLATION", "Only the registered Instagram agent may use the shared Instagram source.")
        if not set(task.focus_areas).issubset(set(request.research_focus)):
            raise PlannerError("RESEARCH_SCOPE_VIOLATION", "The Planner expanded the approved research focus.")
        availability = status_by_name.get(task.selected_agent, {})
        if not availability.get("available", False):
            if not definition.optional:
                raise PlannerError(
                    "ESSENTIAL_AGENT_UNAVAILABLE",
                    f"The essential {task.selected_agent} agent is unavailable. Adjust the request or ask a Super Admin to enable it.",
                )
            task.availability_status = "SKIPPED"
            task.availability_reason = availability.get("reason") or "Optional agent is unavailable."
        if task.selected_agent == POST_ANALYST and task.availability_status == "AVAILABLE":
            if task.permitted_source_refs != [SOURCE_REF] or not any(
                (parent := by_id.get(key)) is not None
                and parent.selected_agent == "instagram"
                and parent.permitted_source_refs == [SOURCE_REF]
                for key in task.dependencies
            ):
                raise PlannerError(
                    "RESEARCH_SCOPE_VIOLATION",
                    "Post Analyst must depend on a collector for the authorized Instagram source.",
                )
    synthesizers = [task for task in plan.tasks if task.selected_agent == "synthesizer"]
    if len(synthesizers) != 1:
        raise PlannerError("INVALID_PLAN", "A plan must contain exactly one Synthesizer task.")
    synthesis = synthesizers[0]
    required_dependencies = {task.task_id for task in plan.tasks if task.task_id != synthesis.task_id}
    if not required_dependencies.issubset(set(synthesis.dependencies)):
        raise PlannerError("INVALID_PLAN", "The Synthesizer must depend on every planned research task.")
    for task in plan.tasks:
        if any(dependency not in by_id for dependency in task.dependencies):
            raise PlannerError("INVALID_PLAN", "The Planner returned an unknown task dependency.")
    skipped = [task for task in plan.tasks if task.availability_status == "SKIPPED"]
    for task in skipped:
        reason = task.availability_reason or "Optional agent is unavailable."
        limitation = f"{task.selected_agent}: {reason}"
        if limitation not in plan.limitations:
            plan.limitations.append(limitation)
