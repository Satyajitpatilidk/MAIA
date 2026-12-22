"""Explicit compatibility check for adopting an existing unversioned misa_ schema."""

from __future__ import annotations

from sqlalchemy import Column, ForeignKey, ForeignKeyConstraint, Index, MetaData, PrimaryKeyConstraint, String, Table, Text, UniqueConstraint, Uuid, inspect
from sqlalchemy.engine import Connection

from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext

import app.db.revision13.models  # noqa: F401
from app.db.revision13.base import (
    ALEMBIC_VERSION_TABLE,
    APPLICATION_TABLE_PREFIX,
    Revision13Base,
    UTCDateTime,
)

VERSION_TABLE = ALEMBIC_VERSION_TABLE
TABLE_PREFIX = APPLICATION_TABLE_PREFIX
BASELINE_TABLES = set(Revision13Base.metadata.tables) - {
    *(name for name in Revision13Base.metadata.tables if name.startswith(("misa_brand_", "misa_geo_"))),
    "misa_credential_selections", "misa_account_credentials", "misa_account_sessions",
    "misa_system_state",
    # r13_0001 is an immutable adoption boundary. Phase 2 and Phase 3 additions are
    # created by r13_0003/r13_0004 and must not become implicit requirements for old baselines.
    "misa_audience_segments",
    "misa_company_documents",
    "misa_company_offerings",
    "misa_company_reader_runs",
    "misa_company_source_checks",
    "misa_company_website_sources",
    "misa_operating_locations",
    "misa_reader_suggestions",
    "misa_target_markets",
    "misa_discovery_sessions",
    "misa_discovery_tier_runs",
    "misa_discovery_candidates",
    "misa_discovery_candidate_evidence",
    "misa_discovery_candidate_decisions",
    "misa_source_url_approvals",
    "misa_chat_messages",
    "misa_chat_tool_executions",
    "misa_chat_citations",
    "misa_research_iterations",
    "misa_research_tasks",
    "misa_research_agent_runs",
    "misa_research_events",
    "misa_research_checkpoints",
    "misa_research_findings",
    "misa_research_results",
    "misa_research_tool_executions",
    "misa_research_agent_availability",
    "misa_user_permission_overrides",
    "misa_user_profiles",
    "misa_provider_connections",
    "misa_integration_connections",
    "misa_integration_connection_tests",
    "misa_research_agent_config_versions",
    # Phase 6 records are additive and must not become requirements for r13_0001 adoption.
    "misa_research_evidence",
    "misa_research_finding_evidence",
    "misa_research_finding_reviews",
    "misa_research_finding_relations",
    "misa_research_conflicts",
    "misa_research_conflict_members",
    "misa_research_conflict_reviews",
    "misa_research_embeddings",
    "misa_reports",
    "misa_report_versions",
    "misa_report_version_findings",
    "misa_report_version_files",
    # LinkedIn screenshot analyses were added in r13_0013, after the r13_0001
    # adoption boundary, so legacy unversioned schemas must not require this table.
    "misa_competitor_linkedin_analyses",
    "misa_opportunity_workspaces",
    "misa_opportunity_leads",
    "misa_opportunity_campaigns",
    "misa_opportunity_runs",
}
_BASELINE_METADATA = MetaData(naming_convention=Revision13Base.metadata.naming_convention)
for _table in Revision13Base.metadata.sorted_tables:
    if _table.name not in BASELINE_TABLES:
        continue
    if _table.name == "misa_chat_conversations":
        Table(
            "misa_chat_conversations",
            _BASELINE_METADATA,
            Column("id", Uuid, primary_key=True, nullable=False),
            Column("owner_user_id", Uuid, ForeignKey("misa_user_accounts.id", ondelete="RESTRICT"), nullable=False),
            Column("company_context_id", Uuid, nullable=True),
            Column("title", String(240), nullable=False),
            Column("created_at", UTCDateTime(), nullable=False),
            Column("updated_at", UTCDateTime(), nullable=False),
            PrimaryKeyConstraint("id"),
            ForeignKeyConstraint(
                ["owner_user_id", "company_context_id"],
                ["misa_company_contexts.owner_user_id", "misa_company_contexts.id"],
                name="fk_misa_chat_context_owner",
                ondelete="RESTRICT",
            ),
            Index("ix_misa_chat_owner_updated", "owner_user_id", "updated_at"),
        )
    elif _table.name == "misa_competitors":
        # Preserve the exact r13_0001 shape of misa_competitors (Phase 3 columns are added by r13_0004).
        Table(
            "misa_competitors",
            _BASELINE_METADATA,
            Column("id", Uuid, primary_key=True, nullable=False),
            Column("owner_user_id", Uuid, ForeignKey("misa_user_accounts.id", ondelete="RESTRICT"), nullable=False),
            Column("company_context_id", Uuid, nullable=True),
            Column("name", String(240), nullable=False),
            Column("website", String(1000), nullable=True),
            Column("status", String(30), nullable=False),
            Column("created_at", UTCDateTime(), nullable=False),
            PrimaryKeyConstraint("id"),
            UniqueConstraint("owner_user_id", "id", name="uq_misa_competitor_owner_id"),
            ForeignKeyConstraint(
                ["owner_user_id", "company_context_id"],
                ["misa_company_contexts.owner_user_id", "misa_company_contexts.id"],
                name="fk_misa_competitor_context_owner",
                ondelete="RESTRICT",
            ),
            Index("ix_misa_competitors_owner_context", "owner_user_id", "company_context_id"),
        )
    elif _table.name == "misa_research_jobs":
        # Keep the original r13_0001 job shape immutable as Phase 5 adds controls and metadata.
        Table(
            "misa_research_jobs",
            _BASELINE_METADATA,
            Column("id", Uuid, primary_key=True, nullable=False),
            Column("owner_user_id", Uuid, ForeignKey("misa_user_accounts.id", ondelete="RESTRICT"), nullable=False),
            Column("company_context_id", Uuid, nullable=True),
            Column("context_snapshot", Revision13Base.metadata.tables["misa_research_jobs"].c.context_snapshot.type, nullable=True),
            Column("objective", Text(), nullable=False),
            Column("status", String(40), nullable=False),
            Column("created_at", UTCDateTime(), nullable=False),
            Column("updated_at", UTCDateTime(), nullable=False),
            PrimaryKeyConstraint("id"),
            UniqueConstraint("owner_user_id", "id", name="uq_misa_job_owner_id"),
            ForeignKeyConstraint(
                ["owner_user_id", "company_context_id"],
                ["misa_company_contexts.owner_user_id", "misa_company_contexts.id"],
                name="fk_misa_job_context_owner",
                ondelete="RESTRICT",
            ),
            Index("ix_misa_jobs_owner_created", "owner_user_id", "created_at"),
        )
    else:
        _table.to_metadata(_BASELINE_METADATA)

# These columns become Unicode in r13_0012. Adoption must still match r13_0001.
_BASELINE_METADATA.tables["misa_user_accounts"].c.username.type = String(120)
_BASELINE_METADATA.tables["misa_company_contexts"].c.name.type = String(200)
_BASELINE_METADATA.tables["misa_company_contexts"].c.industry.type = String(200)
_BASELINE_METADATA.tables["misa_company_contexts"].c.description.type = Text()
_BASELINE_METADATA.tables["misa_file_assets"].c.original_filename.type = String(300)


class SchemaAdoptionError(RuntimeError):
    """Raised when an existing schema is not an exact compatible baseline."""


def _baseline_for_dialect(dialect_name: str) -> MetaData:
    if dialect_name != "mssql":
        return _BASELINE_METADATA

    # The historical migration adapter renders RESTRICT and the second audit
    # cascade path as NO ACTION. SQL Server reflects NO ACTION as no option.
    metadata = MetaData(naming_convention=_BASELINE_METADATA.naming_convention)
    for table in _BASELINE_METADATA.sorted_tables:
        copy = table.to_metadata(metadata)
        for constraint in copy.foreign_key_constraints:
            if constraint.ondelete == "RESTRICT" or (
                copy.name == "misa_audit_events"
                and tuple(constraint.column_keys) == ("subject_owner_id",)
            ):
                constraint.ondelete = None
    return metadata


def validate_schema_for_adoption(connection: Connection) -> list[str]:
    """Require the complete expected schema and no unexpected misa_ tables."""
    inspector = inspect(connection)
    tables = set(inspector.get_table_names())
    if VERSION_TABLE in tables:
        raise SchemaAdoptionError("Revision 13 migration history already exists; adoption is not applicable")

    existing = {name for name in tables if name.startswith(TABLE_PREFIX)}
    expected = BASELINE_TABLES
    missing = sorted(expected - existing)
    unexpected = sorted(existing - expected)
    if missing or unexpected:
        details = []
        if missing:
            details.append("missing expected application tables: " + ", ".join(missing))
        if unexpected:
            details.append("unexpected prefixed tables: " + ", ".join(unexpected))
        raise SchemaAdoptionError("; ".join(details))

    def include_name(name: str | None, type_: str, parent_names: dict[str, str]) -> bool:
        if type_ == "table":
            return bool(name and name.startswith(TABLE_PREFIX))
        return True

    migration_context = MigrationContext.configure(
        connection,
        opts={
            "compare_type": True,
            "compare_server_default": True,
            "include_name": include_name,
        },
    )
    differences = compare_metadata(migration_context, _baseline_for_dialect(connection.dialect.name))
    if differences:
        summary = sorted({_describe_difference(item) for item in differences})
        raise SchemaAdoptionError("schema is not compatible with r13_0001: " + "; ".join(summary))
    return sorted(existing)


def _describe_difference(item: tuple) -> str:
    """Describe schema drift without values or connection details."""
    operation = str(item[0]) if item else "unknown"
    for part in item[1:]:
        name = getattr(part, "name", None)
        if name:
            return f"{operation} {name}"
    return operation
