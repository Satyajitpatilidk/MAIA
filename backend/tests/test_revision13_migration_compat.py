import re

from app.db.revision13.migration_compat import adapt_migration_statement
from sqlalchemy.dialects import mssql
from sqlalchemy.schema import CreateTable
from app.db.revision13.models import (
    AuditEvent,
    DiscoveryCandidate,
    DiscoveryCandidateEvidence,
    DiscoveryCandidateDecision,
    SourceUrlApproval,
    ChatCitation,
    ChatToolExecution,
)


LEGACY_RESEARCH_JOB_UPDATE = (
    "UPDATE misa_research_jobs SET "
    "pause_requested = COALESCE(pause_requested, false), "
    "stop_requested = COALESCE(stop_requested, false)"
)


def test_legacy_research_boolean_sql_is_adapted_only_for_sql_server() -> None:
    assert "COALESCE(pause_requested, 0)" in adapt_migration_statement(
        LEGACY_RESEARCH_JOB_UPDATE, "mssql"
    )
    assert adapt_migration_statement(LEGACY_RESEARCH_JOB_UPDATE, "sqlite") == LEGACY_RESEARCH_JOB_UPDATE


def test_unrelated_sql_server_migration_statements_are_unchanged() -> None:
    statement = "UPDATE misa_research_jobs SET status = 'READY' WHERE id = :job_id"
    assert adapt_migration_statement(statement, "mssql") == statement


def test_sql_server_restrict_delete_action_uses_equivalent_no_action() -> None:
    statement = (
        "CREATE TABLE misa_child (parent_id UNIQUEIDENTIFIER, "
        "FOREIGN KEY(parent_id) REFERENCES misa_parent (id) ON DELETE RESTRICT)"
    )
    assert "ON DELETE NO ACTION" in adapt_migration_statement(statement, "mssql")
    assert adapt_migration_statement(statement, "sqlite") == statement
    assert adapt_migration_statement(statement, "mysql") == statement


def test_sql_server_audit_foreign_keys_avoid_multiple_set_null_paths() -> None:
    statement = str(CreateTable(AuditEvent.__table__).compile(dialect=mssql.dialect()))
    adapted = adapt_migration_statement(statement, "mssql")

    assert "FOREIGN KEY(actor_user_id) REFERENCES misa_user_accounts (id) ON DELETE SET NULL" in adapted
    assert (
        "FOREIGN KEY(subject_owner_id) REFERENCES misa_user_accounts (id) ON DELETE NO ACTION"
        in adapted
    )
    assert "subject_owner_id" in adapted


def test_sql_server_discovery_candidate_keeps_single_session_cascade_path() -> None:
    statement = str(CreateTable(DiscoveryCandidate.__table__).compile(dialect=mssql.dialect()))
    adapted = adapt_migration_statement(statement, "mssql")

    session_constraint = re.search(
        r"CONSTRAINT fk_misa_candidate_session_owner\b[\s\S]*?ON DELETE (NO ACTION|CASCADE)",
        adapted,
        re.IGNORECASE,
    )
    tier_constraint = re.search(
        r"CONSTRAINT fk_misa_candidate_tier_run_owner\b[\s\S]*?ON DELETE (NO ACTION|CASCADE)",
        adapted,
        re.IGNORECASE,
    )
    assert session_constraint is not None and session_constraint.group(1).upper() == "NO ACTION"
    assert tier_constraint is not None and tier_constraint.group(1).upper() == "CASCADE"
    assert (
        "FOREIGN KEY(owner_user_id, competitor_id) REFERENCES misa_competitors (owner_user_id, id) "
        "ON DELETE NO ACTION"
    ) in adapted


def test_sql_server_composite_set_null_actions_become_safe_no_action() -> None:
    decision_ddl = str(
        CreateTable(DiscoveryCandidateDecision.__table__).compile(dialect=mssql.dialect())
    )
    approval_ddl = str(CreateTable(SourceUrlApproval.__table__).compile(dialect=mssql.dialect()))

    adapted_decision = adapt_migration_statement(decision_ddl, "mssql")
    adapted_approval = adapt_migration_statement(approval_ddl, "mssql")

    assert "fk_misa_candidate_decision_competitor_owner" in adapted_decision
    assert "ON DELETE NO ACTION" in adapted_decision
    assert "fk_misa_url_approval_candidate_owner" in adapted_approval
    assert "ON DELETE NO ACTION" in adapted_approval


def test_sql_server_candidate_evidence_keeps_single_tier_run_cascade_path() -> None:
    statement = str(
        CreateTable(DiscoveryCandidateEvidence.__table__).compile(dialect=mssql.dialect())
    )
    adapted = adapt_migration_statement(statement, "mssql")

    tier_constraint = re.search(
        r"CONSTRAINT fk_misa_candidate_evidence_tier_owner\b[\s\S]*?ON DELETE (NO ACTION|CASCADE)",
        adapted,
        re.IGNORECASE,
    )
    candidate_constraint = re.search(
        r"CONSTRAINT fk_misa_candidate_evidence_owner\b[\s\S]*?ON DELETE (NO ACTION|CASCADE)",
        adapted,
        re.IGNORECASE,
    )
    assert tier_constraint is not None and tier_constraint.group(1).upper() == "NO ACTION"
    assert candidate_constraint is not None and candidate_constraint.group(1).upper() == "CASCADE"


def test_sql_server_chat_children_keep_single_message_cascade_path() -> None:
    for model, direct_constraint, message_constraint in (
        (ChatToolExecution, "fk_misa_chat_tool_conversation_owner", "fk_misa_chat_tool_message_owner"),
        (ChatCitation, "fk_misa_chat_citation_conversation_owner", "fk_misa_chat_citation_message_owner"),
    ):
        statement = str(CreateTable(model.__table__).compile(dialect=mssql.dialect()))
        adapted = adapt_migration_statement(statement, "mssql")
        direct = re.search(
            rf"CONSTRAINT {direct_constraint}\b[\s\S]*?ON DELETE (NO ACTION|CASCADE)",
            adapted,
            re.IGNORECASE,
        )
        through_message = re.search(
            rf"CONSTRAINT {message_constraint}\b[\s\S]*?ON DELETE (NO ACTION|CASCADE)",
            adapted,
            re.IGNORECASE,
        )
        assert direct is not None and direct.group(1).upper() == "NO ACTION"
        assert through_message is not None and through_message.group(1).upper() == "CASCADE"


def test_sql_server_source_url_index_uses_a_temporary_safe_width() -> None:
    statement = (
        "CREATE TABLE [misa_company_website_sources] (\n"
        "    [source_url] VARCHAR(2000) NOT NULL,\n"
        "    CONSTRAINT [uq_misa_web_source_url] UNIQUE ([company_context_id], [source_url])\n"
        ")"
    )
    adapted = adapt_migration_statement(statement, "mssql")
    assert "[source_url] VARCHAR(400) NOT NULL" in adapted
    assert adapt_migration_statement(statement, "sqlite") == statement
