"""row-level security on organization-owned tables

Revision ID: 0003
Revises: 0002
Defense in depth: even if application code forgets an organization check, PostgreSQL itself
hides other organizations' rows. The API sets `app.current_org` at the start of every transaction.
FORCE makes the policy apply to the table owner too. NOTE: PostgreSQL superusers and roles with
BYPASSRLS always bypass policies, so run the API with a normal role (see db/create_app_role.sql).
"""
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

# Tables that carry organization_id and are only read after login.
# (organizations, users, organization_members and invitations are needed BEFORE login and are protected in code.)
TABLES = [
    "workspaces", "workspace_members", "companies", "company_products", "competitors", "competitor_profiles",
    "social_accounts", "social_posts", "post_analyses", "research_jobs", "agent_runs", "job_events",
    "workflow_checkpoints", "research_results", "workspace_events", "collaborative_documents",
    "document_updates", "document_snapshots", "entity_versions", "audit_logs", "uploaded_files",
    "company_documents", "media_assets", "generated_files",
]

# Visible/writable only when the row's organization equals the session's tenant. No tenant set = no rows.
CONDITION = "organization_id = NULLIF(current_setting('app.current_org', true), '')::uuid"


def upgrade() -> None:
    for table in TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY tenant_isolation ON {table} USING ({CONDITION}) WITH CHECK ({CONDITION})")


def downgrade() -> None:
    for table in reversed(TABLES):
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation ON {table}")
        op.execute(f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")
