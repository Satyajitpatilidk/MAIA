"""Registered research agents and their runtime availability."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.competitors.discovery_provider import DiscoverySettings
from app.db.revision13.models import ResearchAgentAvailability, ResearchAgentConfigurationVersion
from app.modules.integrations.instagram import get_default_instagram_connection


class AgentInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    job_id: str
    iteration_id: str
    task_id: str
    objective: str
    source_refs: list[str]
    focus_areas: list[str]


class AgentOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    findings: list[dict[str, Any]]
    limitations: list[str]
    is_simulated: bool


class ReaderInput(AgentInput):
    pass


class CrawlerInput(AgentInput):
    pass


class DiscoverInput(AgentInput):
    pass


class InstagramInput(AgentInput):
    pass


class SocialPostAnalystInput(AgentInput):
    pass


class SynthesizerInput(AgentInput):
    pass


class ReaderOutput(AgentOutput):
    pass


class CrawlerOutput(AgentOutput):
    pass


class DiscoverOutput(AgentOutput):
    pass


class InstagramOutput(AgentOutput):
    pass


class SocialPostAnalystOutput(AgentOutput):
    pass


class SynthesizerOutput(AgentOutput):
    pass


@dataclass(frozen=True)
class AgentDefinition:
    name: str
    responsibility: str
    input_schema: type[AgentInput]
    output_schema: type[AgentOutput]
    default_available: bool
    optional: bool
    dependencies: tuple[str, ...]
    timeout_seconds: int
    max_retries: int
    unavailable_reason: str | None = None


class AgentRegistry:
    """Allows only application-registered agents and honors Super Admin toggles."""

    def __init__(
        self,
        *,
        timeout_seconds: int = 30,
        max_retries: int = 1,
        db: Session | None = None,
    ) -> None:
        discovery_settings = DiscoverySettings()
        firecrawl_configured = bool(
            discovery_settings.FIRECRAWL_API_KEY.get_secret_value().strip()
            and discovery_settings.WEBSITE_FETCH_PROVIDER != "safe_http"
        )
        exa_configured = bool(discovery_settings.EXA_API_KEY.get_secret_value().strip())
        discover_configured = (
            discovery_settings.DISCOVERY_PROVIDER != "exa" or exa_configured
        )
        self._definitions = {
            definition.name: definition
            for definition in (
                AgentDefinition(
                    "reader",
                    "Read only the selected Company Context, competitor profile, and approved cached source content.",
                    ReaderInput,
                    ReaderOutput,
                    True,
                    False,
                    (),
                    timeout_seconds,
                    max_retries,
                ),
                AgentDefinition(
                    "crawler",
                    "Fetch pages from explicitly approved website sources.",
                    CrawlerInput,
                    CrawlerOutput,
                    firecrawl_configured,
                    True,
                    (),
                    timeout_seconds,
                    max_retries,
                    (
                        None
                        if firecrawl_configured
                        else "Configure Firecrawl and select auto or firecrawl website fetching to crawl approved sources."
                    ),
                ),
                AgentDefinition(
                    "discover",
                    "Find potential competing companies by comparing company products and websites within the selected geography.",
                    DiscoverInput,
                    DiscoverOutput,
                    discover_configured,
                    True,
                    (),
                    timeout_seconds,
                    max_retries,
                    (
                        None
                        if discover_configured
                        else "Configure EXA_API_KEY to use live competitor discovery."
                    ),
                ),
                AgentDefinition(
                    "instagram",
                    "Read explicitly authorized Instagram account data.",
                    InstagramInput,
                    InstagramOutput,
                    False,
                    True,
                    (),
                    timeout_seconds,
                    max_retries,
                    "No Instagram provider or account authorization is configured.",
                ),
                AgentDefinition(
                    "social_post_analyst",
                    "Analyze approved social posts for the selected research focus.",
                    SocialPostAnalystInput,
                    SocialPostAnalystOutput,
                    False,
                    True,
                    ("instagram",),
                    timeout_seconds,
                    max_retries,
                    "No social post source adapter is configured.",
                ),
                AgentDefinition(
                    "synthesizer",
                    "Synthesize persisted findings and evidence without expanding the approved scope.",
                    SynthesizerInput,
                    SynthesizerOutput,
                    True,
                    False,
                    (),
                    timeout_seconds,
                    max_retries,
                ),
            )
        }
        if db is not None:
            versions = db.scalars(
                select(ResearchAgentConfigurationVersion).order_by(
                    ResearchAgentConfigurationVersion.agent_name,
                    ResearchAgentConfigurationVersion.version,
                )
            ).all()
            latest = {item.agent_name: item for item in versions}
            self._definitions = {
                name: replace(
                    definition,
                    timeout_seconds=latest[name].timeout_seconds,
                    max_retries=latest[name].max_retries,
                )
                if name in latest
                else definition
                for name, definition in self._definitions.items()
            }
            instagram = self._definitions["instagram"]
            connected = get_default_instagram_connection(db) is not None
            self._definitions["instagram"] = replace(
                instagram,
                default_available=connected,
                unavailable_reason=(
                    None
                    if connected
                    else "No enabled, tested Instagram connection is selected as the shared default."
                ),
            )

    def get(self, name: str) -> AgentDefinition | None:
        return self._definitions.get(name)

    def all(self) -> tuple[AgentDefinition, ...]:
        return tuple(self._definitions.values())

    def is_available(self, db: Session, definition: AgentDefinition) -> bool:
        if not definition.default_available:
            return False
        if definition.name == "instagram" and get_default_instagram_connection(db) is None:
            return False
        override = db.get(ResearchAgentAvailability, definition.name)
        if override is not None and not override.is_enabled:
            return False
        return all(
            dependency in self._definitions
            and self.is_available(db, self._definitions[dependency])
            for dependency in definition.dependencies
        )

    def status(self, db: Session) -> list[dict[str, Any]]:
        overrides = {
            item.agent_name: item
            for item in db.scalars(select(ResearchAgentAvailability)).all()
        }
        result = []
        for definition in self._definitions.values():
            override = overrides.get(definition.name)
            available = definition.default_available and (
                override is None or override.is_enabled
            )
            reason = None
            if not definition.default_available:
                reason = definition.unavailable_reason
            elif override is not None and not override.is_enabled:
                reason = override.reason or "Disabled by Super Admin."
            else:
                unavailable_dependency = next(
                    (
                        dependency
                        for dependency in definition.dependencies
                        if dependency not in self._definitions
                        or not self._definitions[dependency].default_available
                        or (
                            dependency in overrides
                            and not overrides[dependency].is_enabled
                        )
                    ),
                    None,
                )
                if unavailable_dependency:
                    available = False
                    reason = f"Required agent '{unavailable_dependency}' is unavailable."
            result.append(
                {
                    "name": definition.name,
                    "responsibility": definition.responsibility,
                    "available": available,
                    "optional": definition.optional,
                    "dependencies": list(definition.dependencies),
                    "timeout_seconds": definition.timeout_seconds,
                    "max_retries": definition.max_retries,
                    "reason": reason,
                }
            )
        return result
