"""Add owner-scoped research orchestration persistence.

Revision ID: r13_0006
Revises: r13_0005
"""

from alembic import op
import sqlalchemy as sa
import app.db.revision13.base


revision: str = "r13_0006"
down_revision: str | None = "r13_0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("misa_research_jobs") as batch_op:
        batch_op.add_column(sa.Column("competitor_ids", sa.JSON(), nullable=True))
        batch_op.add_column(sa.Column("source_ids", sa.JSON(), nullable=True))
        batch_op.add_column(sa.Column("geographic_scope", sa.JSON(), nullable=True))
        batch_op.add_column(sa.Column("research_focus", sa.JSON(), nullable=True))
        batch_op.add_column(sa.Column("user_constraints", sa.JSON(), nullable=True))
        batch_op.add_column(sa.Column("current_iteration", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("current_agent", sa.String(length=100), nullable=True))
        batch_op.add_column(sa.Column("progress_percent", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("pause_requested", sa.Boolean(), nullable=True))
        batch_op.add_column(sa.Column("stop_requested", sa.Boolean(), nullable=True))
        batch_op.add_column(sa.Column("provider_name", sa.String(length=100), nullable=True))
        batch_op.add_column(sa.Column("model_name", sa.String(length=160), nullable=True))
        batch_op.add_column(sa.Column("provider_mode", sa.String(length=40), nullable=True))
        batch_op.add_column(sa.Column("completed_at", app.db.revision13.base.UTCDateTime(), nullable=True))

    connection = op.get_bind()
    connection.execute(
        sa.text(
            "UPDATE misa_research_jobs SET "
            "competitor_ids = COALESCE(competitor_ids, '[]'), "
            "source_ids = COALESCE(source_ids, '[]'), "
            "geographic_scope = COALESCE(geographic_scope, '{}'), "
            "research_focus = COALESCE(research_focus, '[]'), "
            "user_constraints = COALESCE(user_constraints, '[]'), "
            "current_iteration = COALESCE(current_iteration, 0), "
            "progress_percent = COALESCE(progress_percent, 0), "
            "pause_requested = COALESCE(pause_requested, false), "
            "stop_requested = COALESCE(stop_requested, false)"
        )
    )
    with op.batch_alter_table("misa_research_jobs") as batch_op:
        column_types = {
            "competitor_ids": sa.JSON(),
            "source_ids": sa.JSON(),
            "geographic_scope": sa.JSON(),
            "research_focus": sa.JSON(),
            "user_constraints": sa.JSON(),
            "current_iteration": sa.Integer(),
            "progress_percent": sa.Integer(),
            "pause_requested": sa.Boolean(),
            "stop_requested": sa.Boolean(),
        }
        for column_name, column_type in column_types.items():
            batch_op.alter_column(column_name, existing_type=column_type, nullable=False)

    op.create_table(
        "misa_research_iterations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_user_id", sa.Uuid(), nullable=False),
        sa.Column("research_job_id", sa.Uuid(), nullable=False),
        sa.Column("iteration_number", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=40), nullable=False),
        sa.Column("plan", sa.JSON(), nullable=False),
        sa.Column("provider_name", sa.String(length=100), nullable=False),
        sa.Column("model_name", sa.String(length=160), nullable=False),
        sa.Column("provider_mode", sa.String(length=40), nullable=False),
        sa.Column("token_usage", sa.JSON(), nullable=False),
        sa.Column("created_at", app.db.revision13.base.UTCDateTime(), nullable=False),
        sa.Column("started_at", app.db.revision13.base.UTCDateTime(), nullable=True),
        sa.Column("completed_at", app.db.revision13.base.UTCDateTime(), nullable=True),
        sa.CheckConstraint(
            "status IN ('PLANNED', 'RUNNING', 'PAUSED', 'WAITING_APPROVAL', 'COMPLETED', 'FAILED', 'STOPPED')",
            name="ck_misa_research_iter_status",
        ),
        sa.ForeignKeyConstraint(
            ["owner_user_id", "research_job_id"],
            ["misa_research_jobs.owner_user_id", "misa_research_jobs.id"],
            name="fk_misa_research_iter_job_owner",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("owner_user_id", "id", name="uq_misa_research_iter_owner_id"),
        sa.UniqueConstraint("research_job_id", "iteration_number", name="uq_misa_research_iter_number"),
    )
    op.create_index(
        "ix_misa_research_iter_job",
        "misa_research_iterations",
        ["research_job_id", "iteration_number"],
    )

    op.create_table(
        "misa_research_tasks",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_user_id", sa.Uuid(), nullable=False),
        sa.Column("iteration_id", sa.Uuid(), nullable=False),
        sa.Column("task_key", sa.String(length=100), nullable=False),
        sa.Column("objective", sa.Text(), nullable=False),
        sa.Column("agent_name", sa.String(length=100), nullable=False),
        sa.Column("input_requirements", sa.JSON(), nullable=False),
        sa.Column("dependencies", sa.JSON(), nullable=False),
        sa.Column("focus_areas", sa.JSON(), nullable=False),
        sa.Column("permitted_sources", sa.JSON(), nullable=False),
        sa.Column("execution_priority", sa.Integer(), nullable=False),
        sa.Column("parallelizable", sa.Boolean(), nullable=False),
        sa.Column("approval_required", sa.Boolean(), nullable=False),
        sa.Column("status", sa.String(length=40), nullable=False),
        sa.Column("retry_count", sa.Integer(), nullable=False),
        sa.Column("max_retries", sa.Integer(), nullable=False),
        sa.Column("result", sa.JSON(), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("approved_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("approved_at", app.db.revision13.base.UTCDateTime(), nullable=True),
        sa.Column("created_at", app.db.revision13.base.UTCDateTime(), nullable=False),
        sa.Column("updated_at", app.db.revision13.base.UTCDateTime(), nullable=False),
        sa.Column("started_at", app.db.revision13.base.UTCDateTime(), nullable=True),
        sa.Column("completed_at", app.db.revision13.base.UTCDateTime(), nullable=True),
        sa.CheckConstraint(
            "status IN ('PENDING', 'READY', 'RUNNING', 'WAITING_APPROVAL', 'COMPLETED', "
            "'FAILED', 'SKIPPED', 'REJECTED', 'RETRYING', 'STOPPED')",
            name="ck_misa_research_task_status",
        ),
        sa.ForeignKeyConstraint(
            ["owner_user_id", "iteration_id"],
            ["misa_research_iterations.owner_user_id", "misa_research_iterations.id"],
            name="fk_misa_research_task_iter_owner",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(["approved_by_user_id"], ["misa_user_accounts.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("owner_user_id", "id", name="uq_misa_research_task_owner_id"),
        sa.UniqueConstraint("iteration_id", "task_key", name="uq_misa_research_task_key"),
    )
    op.create_index(
        "ix_misa_research_tasks_ready",
        "misa_research_tasks",
        ["iteration_id", "status", "execution_priority"],
    )

    op.create_table(
        "misa_research_agent_runs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_user_id", sa.Uuid(), nullable=False),
        sa.Column("iteration_id", sa.Uuid(), nullable=False),
        sa.Column("task_id", sa.Uuid(), nullable=False),
        sa.Column("agent_name", sa.String(length=100), nullable=False),
        sa.Column("attempt", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=40), nullable=False),
        sa.Column("input_metadata", sa.JSON(), nullable=False),
        sa.Column("output_metadata", sa.JSON(), nullable=True),
        sa.Column("provider_name", sa.String(length=100), nullable=True),
        sa.Column("model_name", sa.String(length=160), nullable=True),
        sa.Column("provider_mode", sa.String(length=40), nullable=True),
        sa.Column("token_usage", sa.JSON(), nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("started_at", app.db.revision13.base.UTCDateTime(), nullable=False),
        sa.Column("completed_at", app.db.revision13.base.UTCDateTime(), nullable=True),
        sa.CheckConstraint("attempt > 0", name="ck_misa_research_run_attempt"),
        sa.CheckConstraint(
            "status IN ('RUNNING', 'COMPLETED', 'FAILED', 'RETRYING', 'STOPPED')",
            name="ck_misa_research_run_status",
        ),
        sa.ForeignKeyConstraint(
            ["owner_user_id", "iteration_id"],
            ["misa_research_iterations.owner_user_id", "misa_research_iterations.id"],
            name="fk_misa_research_run_iter_owner",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["owner_user_id", "task_id"],
            ["misa_research_tasks.owner_user_id", "misa_research_tasks.id"],
            name="fk_misa_research_run_task_owner",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("task_id", "attempt", name="uq_misa_research_run_attempt"),
    )
    op.create_index(
        "ix_misa_research_runs_task",
        "misa_research_agent_runs",
        ["task_id", "attempt"],
    )

    op.create_table(
        "misa_research_events",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("owner_user_id", sa.Uuid(), nullable=False),
        sa.Column("research_job_id", sa.Uuid(), nullable=False),
        sa.Column("iteration_id", sa.Uuid(), nullable=True),
        sa.Column("task_id", sa.Uuid(), nullable=True),
        sa.Column("event_type", sa.String(length=60), nullable=False),
        sa.Column("message", sa.String(length=1000), nullable=False),
        sa.Column("data", sa.JSON(), nullable=False),
        sa.Column("created_at", app.db.revision13.base.UTCDateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["owner_user_id", "research_job_id"],
            ["misa_research_jobs.owner_user_id", "misa_research_jobs.id"],
            name="fk_misa_research_event_job_owner",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["owner_user_id", "iteration_id"],
            ["misa_research_iterations.owner_user_id", "misa_research_iterations.id"],
            name="fk_misa_research_event_iter_owner",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["owner_user_id", "task_id"],
            ["misa_research_tasks.owner_user_id", "misa_research_tasks.id"],
            name="fk_misa_research_event_task_owner",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_misa_research_events_job",
        "misa_research_events",
        ["research_job_id", "id"],
    )

    op.create_table(
        "misa_research_checkpoints",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_user_id", sa.Uuid(), nullable=False),
        sa.Column("research_job_id", sa.Uuid(), nullable=False),
        sa.Column("iteration_id", sa.Uuid(), nullable=False),
        sa.Column("checkpoint_id", sa.String(length=255), nullable=False),
        sa.Column("checkpoint_node", sa.String(length=100), nullable=True),
        sa.Column("next_nodes", sa.JSON(), nullable=False),
        sa.Column("state_summary", sa.JSON(), nullable=False),
        sa.Column("created_at", app.db.revision13.base.UTCDateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["owner_user_id", "research_job_id"],
            ["misa_research_jobs.owner_user_id", "misa_research_jobs.id"],
            name="fk_misa_research_checkpoint_job_owner",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["owner_user_id", "iteration_id"],
            ["misa_research_iterations.owner_user_id", "misa_research_iterations.id"],
            name="fk_misa_research_checkpoint_iter_owner",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("iteration_id", "checkpoint_id", name="uq_misa_research_checkpoint_key"),
    )
    op.create_index(
        "ix_misa_research_checkpoints_job",
        "misa_research_checkpoints",
        ["research_job_id", "created_at"],
    )

    op.create_table(
        "misa_research_findings",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_user_id", sa.Uuid(), nullable=False),
        sa.Column("research_job_id", sa.Uuid(), nullable=False),
        sa.Column("iteration_id", sa.Uuid(), nullable=False),
        sa.Column("task_id", sa.Uuid(), nullable=True),
        sa.Column("title", sa.String(length=500), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("evidence", sa.JSON(), nullable=False),
        sa.Column("source_refs", sa.JSON(), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=True),
        sa.Column("is_simulated", sa.Boolean(), nullable=False),
        sa.Column("review_status", sa.String(length=20), nullable=False),
        sa.Column("reviewer_user_id", sa.Uuid(), nullable=True),
        sa.Column("reviewed_at", app.db.revision13.base.UTCDateTime(), nullable=True),
        sa.Column("created_at", app.db.revision13.base.UTCDateTime(), nullable=False),
        sa.CheckConstraint(
            "review_status IN ('PENDING', 'ACCEPTED', 'REJECTED')",
            name="ck_misa_research_finding_review",
        ),
        sa.ForeignKeyConstraint(
            ["owner_user_id", "research_job_id"],
            ["misa_research_jobs.owner_user_id", "misa_research_jobs.id"],
            name="fk_misa_research_finding_job_owner",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["owner_user_id", "iteration_id"],
            ["misa_research_iterations.owner_user_id", "misa_research_iterations.id"],
            name="fk_misa_research_finding_iter_owner",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["owner_user_id", "task_id"],
            ["misa_research_tasks.owner_user_id", "misa_research_tasks.id"],
            name="fk_misa_research_finding_task_owner",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(["reviewer_user_id"], ["misa_user_accounts.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("owner_user_id", "id", name="uq_misa_research_finding_owner_id"),
    )
    op.create_index(
        "ix_misa_research_findings_job",
        "misa_research_findings",
        ["research_job_id", "iteration_id", "created_at"],
    )

    op.create_table(
        "misa_research_results",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_user_id", sa.Uuid(), nullable=False),
        sa.Column("research_job_id", sa.Uuid(), nullable=False),
        sa.Column("iteration_id", sa.Uuid(), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("finding_ids", sa.JSON(), nullable=False),
        sa.Column("source_refs", sa.JSON(), nullable=False),
        sa.Column("provider_name", sa.String(length=100), nullable=False),
        sa.Column("model_name", sa.String(length=160), nullable=False),
        sa.Column("provider_mode", sa.String(length=40), nullable=False),
        sa.Column("is_simulated", sa.Boolean(), nullable=False),
        sa.Column("review_status", sa.String(length=20), nullable=False),
        sa.Column("reviewer_user_id", sa.Uuid(), nullable=True),
        sa.Column("reviewed_at", app.db.revision13.base.UTCDateTime(), nullable=True),
        sa.Column("created_at", app.db.revision13.base.UTCDateTime(), nullable=False),
        sa.CheckConstraint(
            "review_status IN ('PENDING', 'ACCEPTED', 'REJECTED')",
            name="ck_misa_research_result_review",
        ),
        sa.ForeignKeyConstraint(
            ["owner_user_id", "research_job_id"],
            ["misa_research_jobs.owner_user_id", "misa_research_jobs.id"],
            name="fk_misa_research_result_job_owner",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["owner_user_id", "iteration_id"],
            ["misa_research_iterations.owner_user_id", "misa_research_iterations.id"],
            name="fk_misa_research_result_iter_owner",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(["reviewer_user_id"], ["misa_user_accounts.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("iteration_id", name="uq_misa_research_result_iteration"),
    )
    op.create_index(
        "ix_misa_research_results_job",
        "misa_research_results",
        ["research_job_id", "created_at"],
    )

    op.create_table(
        "misa_research_tool_executions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_user_id", sa.Uuid(), nullable=False),
        sa.Column("research_job_id", sa.Uuid(), nullable=False),
        sa.Column("iteration_id", sa.Uuid(), nullable=False),
        sa.Column("task_id", sa.Uuid(), nullable=False),
        sa.Column("tool_name", sa.String(length=100), nullable=False),
        sa.Column("tool_input", sa.JSON(), nullable=False),
        sa.Column("tool_output", sa.JSON(), nullable=True),
        sa.Column("status", sa.String(length=30), nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("started_at", app.db.revision13.base.UTCDateTime(), nullable=False),
        sa.Column("completed_at", app.db.revision13.base.UTCDateTime(), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.CheckConstraint(
            "status IN ('SUCCEEDED', 'FAILED', 'TIMED_OUT')",
            name="ck_misa_research_tool_status",
        ),
        sa.ForeignKeyConstraint(
            ["owner_user_id", "research_job_id"],
            ["misa_research_jobs.owner_user_id", "misa_research_jobs.id"],
            name="fk_misa_research_tool_job_owner",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["owner_user_id", "iteration_id"],
            ["misa_research_iterations.owner_user_id", "misa_research_iterations.id"],
            name="fk_misa_research_tool_iter_owner",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["owner_user_id", "task_id"],
            ["misa_research_tasks.owner_user_id", "misa_research_tasks.id"],
            name="fk_misa_research_tool_task_owner",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_misa_research_tools_task",
        "misa_research_tool_executions",
        ["task_id", "started_at"],
    )

    op.create_table(
        "misa_research_agent_availability",
        sa.Column("agent_name", sa.String(length=100), nullable=False),
        sa.Column("is_enabled", sa.Boolean(), nullable=False),
        sa.Column("changed_by_user_id", sa.Uuid(), nullable=False),
        sa.Column("reason", sa.String(length=500), nullable=True),
        sa.Column("changed_at", app.db.revision13.base.UTCDateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["changed_by_user_id"],
            ["misa_user_accounts.id"],
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("agent_name"),
    )


def downgrade() -> None:
    raise RuntimeError(
        "Revision 13 downgrades are disabled to preserve research execution history; "
        "restore a verified backup instead."
    )
