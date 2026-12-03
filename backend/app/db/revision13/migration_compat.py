"""Narrow SQL Server compatibility for immutable legacy migration statements."""

from __future__ import annotations

import re


def adapt_migration_statement(statement: str, dialect_name: str) -> str:
    """Translate narrowly scoped migration syntax for SQL Server only."""
    if dialect_name != "mssql":
        return statement
    statement = re.sub(
        r"\bON\s+DELETE\s+RESTRICT\b",
        "ON DELETE NO ACTION",
        statement,
        flags=re.IGNORECASE,
    )
    if re.search(
        r"\bCREATE\s+TABLE\s+(?:\[dbo\]\.)?\[?misa_audit_events\]?\b",
        statement,
        re.IGNORECASE,
    ):
        statement = re.sub(
            r"(CONSTRAINT\s+\[?fk_misa_audit_events_subject_owner_id_misa_user_accounts\]?\s+"
            r"FOREIGN\s+KEY\s*\(\s*\[?subject_owner_id\]?\s*\)\s+"
            r"REFERENCES\s+\[?misa_user_accounts\]?\s*\(\s*\[?id\]?\s*\)\s+"
            r"ON\s+DELETE)\s+SET\s+NULL\b",
            r"\1 NO ACTION",
            statement,
            count=1,
            flags=re.IGNORECASE,
        )
    if re.search(
        r"\bCREATE\s+TABLE\s+(?:\[dbo\]\.)?\[?misa_discovery_candidates\]?\b",
        statement,
        re.IGNORECASE,
    ):
        statement = re.sub(
            r"(CONSTRAINT\s+\[?fk_misa_candidate_session_owner\]?[\s\S]*?"
            r"\bON\s+DELETE)\s+CASCADE\b",
            r"\1 NO ACTION",
            statement,
            count=1,
            flags=re.IGNORECASE | re.DOTALL,
        )
    if re.search(
        r"\bCREATE\s+TABLE\s+(?:\[dbo\]\.)?\[?misa_discovery_candidate_evidence\]?\b",
        statement,
        re.IGNORECASE,
    ):
        statement = re.sub(
            r"(CONSTRAINT\s+\[?fk_misa_candidate_evidence_tier_owner\]?"
            r"[\s\S]*?\bON\s+DELETE)\s+CASCADE\b",
            r"\1 NO ACTION",
            statement,
            count=1,
            flags=re.IGNORECASE | re.DOTALL,
        )
    chat_cascade_constraints = {
        "misa_chat_tool_executions": "fk_misa_chat_tool_conversation_owner",
        "misa_chat_citations": "fk_misa_chat_citation_conversation_owner",
    }
    for table_name, constraint_name in chat_cascade_constraints.items():
        if not re.search(
            rf"\bCREATE\s+TABLE\s+(?:\[dbo\]\.)?\[?{table_name}\]?\b",
            statement,
            re.IGNORECASE,
        ):
            continue
        statement = re.sub(
            rf"(CONSTRAINT\s+\[?{constraint_name}\]?[\s\S]*?"
            r"\bON\s+DELETE)\s+CASCADE\b",
            r"\1 NO ACTION",
            statement,
            count=1,
            flags=re.IGNORECASE | re.DOTALL,
        )
    composite_set_null_constraints = {
        "misa_discovery_candidates": ("fk_misa_candidate_competitor_owner",),
        "misa_discovery_candidate_decisions": (
            "fk_misa_candidate_decision_competitor_owner",
        ),
        "misa_source_url_approvals": ("fk_misa_url_approval_candidate_owner",),
    }
    for table_name, constraint_names in composite_set_null_constraints.items():
        if not re.search(
            rf"\bCREATE\s+TABLE\s+(?:\[dbo\]\.)?\[?{table_name}\]?\b",
            statement,
            re.IGNORECASE,
        ):
            continue
        for constraint_name in constraint_names:
            statement = re.sub(
                rf"(CONSTRAINT\s+\[?{constraint_name}\]?[\s\S]*?"
                r"\bON\s+DELETE)\s+SET\s+NULL\b",
                r"\1 NO ACTION",
                statement,
                count=1,
                flags=re.IGNORECASE | re.DOTALL,
            )
    if (
        re.search(r"\bCREATE\s+TABLE\s+(?:\[dbo\]\.)?\[?misa_company_website_sources\]?\b", statement, re.IGNORECASE)
        and "uq_misa_web_source_url" in statement.casefold()
    ):
        statement = re.sub(
            r"(\[?source_url\]?\s+)VARCHAR\(\s*2000\s*\)",
            r"\g<1>VARCHAR(400)",
            statement,
            count=1,
            flags=re.IGNORECASE,
        )
    normalized = statement.lstrip().casefold()
    if (
        normalized.startswith("update misa_research_jobs set")
        and "pause_requested" in normalized
        and "stop_requested" in normalized
    ):
        return re.sub(r"\bfalse\b", "0", statement, flags=re.IGNORECASE)
    return statement
