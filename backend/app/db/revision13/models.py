"""Portable, owner-scoped Revision 13 domain and identity records."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    Unicode,
    Uuid,
    column,
    false,
    text,
    true,
)
from sqlalchemy.dialects.mssql import NVARCHAR
from sqlalchemy.orm import Mapped, mapped_column

from app.db.revision13.base import Revision13Base, UTCDateTime, utc_now


class UserAccount(Revision13Base):
    __tablename__ = "misa_user_accounts"
    __table_args__ = (
        CheckConstraint("user_role IN ('SUPER_ADMIN', 'ADMIN', 'USER')", name="ck_misa_user_role"),
        CheckConstraint("is_active IN (0, 1)", name="ck_misa_user_active"),
        UniqueConstraint("id", "user_role", name="uq_misa_user_id_role"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    username: Mapped[str] = mapped_column(Unicode(120), nullable=False)
    user_role: Mapped[str] = mapped_column(String(20), nullable=False)
    login_id: Mapped[str] = mapped_column(String(160), nullable=False, unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    is_active: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=1)
    datecreated: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)
    datedisabled: Mapped[datetime | None] = mapped_column(UTCDateTime())
    datetimepc: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)


class AccountStatusHistory(Revision13Base):
    __tablename__ = "misa_account_status_history"
    __table_args__ = (
        CheckConstraint("previous_is_active IN (0, 1)", name="ck_misa_status_previous"),
        CheckConstraint("new_is_active IN (0, 1)", name="ck_misa_status_new"),
        Index("ix_misa_status_user_changed", "user_id", "changed_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("misa_user_accounts.id", ondelete="RESTRICT"), nullable=False)
    previous_is_active: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    new_is_active: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    changed_by_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("misa_user_accounts.id", ondelete="RESTRICT"), nullable=False)
    changed_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)
    reason: Mapped[str | None] = mapped_column(String(500))


class FeaturePermission(Revision13Base):
    __tablename__ = "misa_feature_permissions"
    __table_args__ = (
        CheckConstraint("principal_role IN ('ADMIN', 'USER')", name="ck_misa_permission_role"),
        UniqueConstraint("principal_role", "feature", "action", name="uq_misa_permission_key"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    principal_role: Mapped[str] = mapped_column(String(20), nullable=False)
    feature: Mapped[str] = mapped_column(String(100), nullable=False)
    action: Mapped[str] = mapped_column(String(80), nullable=False)
    is_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    changed_by_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("misa_user_accounts.id", ondelete="RESTRICT"), nullable=False)
    changed_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)


class UserPermissionOverride(Revision13Base):
    __tablename__ = "misa_user_permission_overrides"
    __table_args__ = (
        UniqueConstraint("owner_user_id", "feature", "action", name="uq_misa_user_permission_key"),
        CheckConstraint(
            column("is_enabled", Boolean()).in_([false(), true()]),
            name="ck_misa_user_permission_enabled",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    owner_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("misa_user_accounts.id", ondelete="RESTRICT"), nullable=False)
    feature: Mapped[str] = mapped_column(String(100), nullable=False)
    action: Mapped[str] = mapped_column(String(80), nullable=False)
    is_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False)
    changed_by_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("misa_user_accounts.id", ondelete="RESTRICT"), nullable=False)
    changed_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)


class AdminAccessGrant(Revision13Base):
    """Explicit, scoped and expiring cross-user access, granted by Super Admin."""

    __tablename__ = "misa_admin_access_grants"
    __table_args__ = (
        ForeignKeyConstraint(
            ["grantee_user_id", "grantee_role"],
            ["misa_user_accounts.id", "misa_user_accounts.user_role"],
            name="fk_misa_grantee_role",
            ondelete="RESTRICT",
        ),
        CheckConstraint("grantee_role IN ('SUPER_ADMIN', 'ADMIN')", name="ck_misa_grantee_admin"),
        Index("ix_misa_access_grantee_target", "grantee_user_id", "target_user_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    grantee_user_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    grantee_role: Mapped[str] = mapped_column(String(20), nullable=False)
    target_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("misa_user_accounts.id", ondelete="RESTRICT"), nullable=False)
    granted_by_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("misa_user_accounts.id", ondelete="RESTRICT"), nullable=False)
    scopes: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)
    expires_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    revoked_at: Mapped[datetime | None] = mapped_column(UTCDateTime())


class AuditEvent(Revision13Base):
    __tablename__ = "misa_audit_events"
    __table_args__ = (Index("ix_misa_audit_subject_created", "subject_owner_id", "created_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("misa_user_accounts.id", ondelete="SET NULL"))
    subject_owner_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("misa_user_accounts.id", ondelete="SET NULL"))
    action: Mapped[str] = mapped_column(String(100), nullable=False)
    entity_type: Mapped[str | None] = mapped_column(String(80))
    entity_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    details: Mapped[dict | None] = mapped_column(JSON)
    request_id: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)


class CompanyContext(Revision13Base):
    __tablename__ = "misa_company_contexts"
    __table_args__ = (UniqueConstraint("owner_user_id", "id", name="uq_misa_context_owner_id"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    owner_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("misa_user_accounts.id", ondelete="RESTRICT"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(Unicode(200), nullable=False)
    website: Mapped[str | None] = mapped_column(String(1000))
    industry: Mapped[str | None] = mapped_column(Unicode(200))
    description: Mapped[str | None] = mapped_column(Text().with_variant(NVARCHAR(), "mssql"))
    profile: Mapped[dict | None] = mapped_column(JSON)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now, onupdate=utc_now)


class OpportunityWorkspace(Revision13Base):
    """Versioned watchlist and discovery preferences for one owned context."""
    __tablename__ = "misa_opportunity_workspaces"
    __table_args__ = (
        ForeignKeyConstraint(
            ["owner_user_id", "company_context_id"],
            ["misa_company_contexts.owner_user_id", "misa_company_contexts.id"],
            name="fk_oi_workspace_owner", ondelete="CASCADE",
        ),
    )
    company_context_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    owner_user_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    configuration: Mapped[dict] = mapped_column(JSON, nullable=False)
    __mapper_args__ = {"version_id_col": revision}


class OpportunityLead(Revision13Base):
    __tablename__ = "misa_opportunity_leads"
    __table_args__ = (
        ForeignKeyConstraint(
            ["owner_user_id", "company_context_id"],
            ["misa_company_contexts.owner_user_id", "misa_company_contexts.id"],
            name="fk_oi_lead_owner", ondelete="CASCADE",
        ),
        UniqueConstraint("company_context_id", "source_key", name="uq_oi_lead_source"),
    )
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    company_context_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    owner_user_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    source_key: Mapped[str] = mapped_column(String(160), nullable=False)
    assessment: Mapped[dict] = mapped_column(JSON, nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="New")
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    published_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)


    workflow: Mapped[dict | None] = mapped_column(JSON)
    lock_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    __mapper_args__ = {"version_id_col": lock_version}


class OpportunityCampaign(Revision13Base):
    __tablename__ = "misa_opportunity_campaigns"
    __table_args__ = (
        ForeignKeyConstraint(["owner_user_id", "company_context_id"],
            ["misa_company_contexts.owner_user_id", "misa_company_contexts.id"],
            name="fk_oi_campaign_owner", ondelete="CASCADE"),
        Index("ix_oi_campaign_due", "enabled", "next_at"),
    )
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    company_context_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    owner_user_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    name: Mapped[str] = mapped_column(Unicode(120), nullable=False)
    configuration: Mapped[dict] = mapped_column(JSON, nullable=False)
    interval_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    lookback_hours: Mapped[int] = mapped_column(Integer, nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False)
    next_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    __mapper_args__ = {"version_id_col": revision}


class OpportunityRun(Revision13Base):
    __tablename__ = "misa_opportunity_runs"
    __table_args__ = (
        ForeignKeyConstraint(["owner_user_id", "company_context_id"],
            ["misa_company_contexts.owner_user_id", "misa_company_contexts.id"],
            name="fk_oi_run_owner", ondelete="CASCADE"),
        Index("ix_oi_run_context", "company_context_id", "created_at"),
    )
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    company_context_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    owner_user_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    campaign_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, onupdate=utc_now, default=utc_now)
    details: Mapped[dict] = mapped_column(JSON, nullable=False)
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    __mapper_args__ = {"version_id_col": revision}


class CompanyProduct(Revision13Base):
    __tablename__ = "misa_company_products"
    __table_args__ = (
        ForeignKeyConstraint(
            ["owner_user_id", "company_context_id"],
            ["misa_company_contexts.owner_user_id", "misa_company_contexts.id"],
            name="fk_misa_product_context_owner",
            ondelete="CASCADE",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    owner_user_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False, index=True)
    company_context_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)


class CompanySource(Revision13Base):
    __tablename__ = "misa_company_sources"
    __table_args__ = (
        ForeignKeyConstraint(
            ["owner_user_id", "company_context_id"],
            ["misa_company_contexts.owner_user_id", "misa_company_contexts.id"],
            name="fk_misa_source_context_owner",
            ondelete="CASCADE",
        ),
        Index("ix_misa_sources_context", "company_context_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    owner_user_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    company_context_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    source_url: Mapped[str] = mapped_column(String(2000), nullable=False)
    source_type: Mapped[str] = mapped_column(String(40), nullable=False)
    collected_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)


class CompanyOffering(Revision13Base):
    """Product or service owned by one Company Context."""

    __tablename__ = "misa_company_offerings"
    __table_args__ = (
        CheckConstraint("offering_type IN ('PRODUCT', 'SERVICE')", name="ck_misa_offering_type"),
        ForeignKeyConstraint(
            ["owner_user_id", "company_context_id"],
            ["misa_company_contexts.owner_user_id", "misa_company_contexts.id"],
            name="fk_misa_offering_context_owner", ondelete="CASCADE",
        ),
        Index("ix_misa_offering_context_type", "company_context_id", "offering_type"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    owner_user_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    company_context_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    offering_type: Mapped[str] = mapped_column(String(12), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    attributes: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now, onupdate=utc_now)


class AudienceSegment(Revision13Base):
    __tablename__ = "misa_audience_segments"
    __table_args__ = (
        ForeignKeyConstraint(
            ["owner_user_id", "company_context_id"],
            ["misa_company_contexts.owner_user_id", "misa_company_contexts.id"],
            name="fk_misa_audience_context_owner", ondelete="CASCADE",
        ),
        Index("ix_misa_audience_context", "company_context_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    owner_user_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    company_context_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    customer_type: Mapped[str | None] = mapped_column(String(120))
    industry: Mapped[str | None] = mapped_column(String(200))
    country: Mapped[str | None] = mapped_column(String(100))
    state: Mapped[str | None] = mapped_column(String(100))
    city: Mapped[str | None] = mapped_column(String(100))
    needs: Mapped[str | None] = mapped_column(Text)
    buying_factors: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    target_roles: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now, onupdate=utc_now)


class OperatingLocation(Revision13Base):
    __tablename__ = "misa_operating_locations"
    __table_args__ = (
        ForeignKeyConstraint(
            ["owner_user_id", "company_context_id"],
            ["misa_company_contexts.owner_user_id", "misa_company_contexts.id"],
            name="fk_misa_location_context_owner", ondelete="CASCADE",
        ),
        CheckConstraint("latitude IS NULL OR (latitude >= -90 AND latitude <= 90)", name="ck_misa_location_lat"),
        CheckConstraint("longitude IS NULL OR (longitude >= -180 AND longitude <= 180)", name="ck_misa_location_lng"),
        Index("ix_misa_location_context", "company_context_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    owner_user_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    company_context_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    country: Mapped[str] = mapped_column(String(100), nullable=False)
    state: Mapped[str | None] = mapped_column(String(100))
    city: Mapped[str | None] = mapped_column(String(100))
    notes: Mapped[str | None] = mapped_column(Text)
    latitude: Mapped[float | None] = mapped_column(Float)
    longitude: Mapped[float | None] = mapped_column(Float)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now, onupdate=utc_now)


class TargetMarket(Revision13Base):
    __tablename__ = "misa_target_markets"
    __table_args__ = (
        ForeignKeyConstraint(
            ["owner_user_id", "company_context_id"],
            ["misa_company_contexts.owner_user_id", "misa_company_contexts.id"],
            name="fk_misa_market_context_owner", ondelete="CASCADE",
        ),
        CheckConstraint("latitude IS NULL OR (latitude >= -90 AND latitude <= 90)", name="ck_misa_market_lat"),
        CheckConstraint("longitude IS NULL OR (longitude >= -180 AND longitude <= 180)", name="ck_misa_market_lng"),
        Index("ix_misa_market_context", "company_context_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    owner_user_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    company_context_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    country: Mapped[str | None] = mapped_column(String(100))
    state: Mapped[str | None] = mapped_column(String(100))
    city: Mapped[str | None] = mapped_column(String(100))
    notes: Mapped[str | None] = mapped_column(Text)
    latitude: Mapped[float | None] = mapped_column(Float)
    longitude: Mapped[float | None] = mapped_column(Float)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now, onupdate=utc_now)


class CompanyDocument(Revision13Base):
    __tablename__ = "misa_company_documents"
    __table_args__ = (
        ForeignKeyConstraint(
            ["owner_user_id", "company_context_id"],
            ["misa_company_contexts.owner_user_id", "misa_company_contexts.id"],
            name="fk_misa_document_context_owner", ondelete="CASCADE",
        ),
        Index("ix_misa_document_context", "company_context_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    file_asset_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("misa_file_assets.id", ondelete="RESTRICT"), unique=True, nullable=False)
    owner_user_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    company_context_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    processing_status: Mapped[str] = mapped_column(String(30), nullable=False, default="READY")
    content_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    last_processed_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)


class CompanyWebsiteSource(Revision13Base):
    __tablename__ = "misa_company_website_sources"
    __table_args__ = (
        ForeignKeyConstraint(
            ["owner_user_id", "company_context_id"],
            ["misa_company_contexts.owner_user_id", "misa_company_contexts.id"],
            name="fk_misa_web_source_context_owner", ondelete="CASCADE",
        ),
        UniqueConstraint("company_context_id", "source_url_hash", name="uq_misa_web_source_hash"),
        UniqueConstraint("owner_user_id", "company_context_id", "id", name="uq_misa_web_source_owner"),
        Index("ix_misa_web_source_context", "company_context_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    owner_user_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    company_context_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    source_url: Mapped[str] = mapped_column(String(2000), nullable=False)
    source_url_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    approval_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("misa_user_accounts.id", ondelete="RESTRICT"), nullable=False)
    approved_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="NOT_CHECKED")
    last_checked_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now, onupdate=utc_now)


class CompanySourceCheck(Revision13Base):
    __tablename__ = "misa_company_source_checks"
    __table_args__ = (
        ForeignKeyConstraint(
            ["owner_user_id", "company_context_id", "website_source_id"],
            ["misa_company_website_sources.owner_user_id", "misa_company_website_sources.company_context_id", "misa_company_website_sources.id"],
            name="fk_misa_source_check_source", ondelete="RESTRICT",
        ),
        Index("ix_misa_source_check_latest", "website_source_id", "checked_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    owner_user_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    company_context_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    website_source_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False)
    adapter_mode: Mapped[str] = mapped_column(String(40), nullable=False)
    page_title: Mapped[str | None] = mapped_column(Unicode(500))
    content_text: Mapped[str | None] = mapped_column(Text().with_variant(NVARCHAR(), "mssql"))
    error_code: Mapped[str | None] = mapped_column(String(80))
    checked_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)


class CompanyReaderRun(Revision13Base):
    __tablename__ = "misa_company_reader_runs"
    __table_args__ = (
        ForeignKeyConstraint(
            ["owner_user_id", "company_context_id"],
            ["misa_company_contexts.owner_user_id", "misa_company_contexts.id"],
            name="fk_misa_reader_run_context_owner", ondelete="CASCADE",
        ),
        UniqueConstraint("owner_user_id", "company_context_id", "id", name="uq_misa_reader_run_owner"),
        Index("ix_misa_reader_run_context", "company_context_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    owner_user_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    company_context_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    source_kind: Mapped[str] = mapped_column(String(20), nullable=False)
    source_reference: Mapped[str] = mapped_column(String(300), nullable=False)
    provider_mode: Mapped[str] = mapped_column(String(40), nullable=False, default="DETERMINISTIC_FAKE")
    extraction_output: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    status: Mapped[str] = mapped_column(String(30), nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)


class ReaderSuggestion(Revision13Base):
    __tablename__ = "misa_reader_suggestions"
    __table_args__ = (
        ForeignKeyConstraint(
            ["owner_user_id", "company_context_id", "reader_run_id"],
            ["misa_company_reader_runs.owner_user_id", "misa_company_reader_runs.company_context_id", "misa_company_reader_runs.id"],
            name="fk_misa_suggestion_run", ondelete="CASCADE",
        ),
        Index("ix_misa_suggestion_review", "company_context_id", "status", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    owner_user_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    company_context_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    reader_run_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    source_reference: Mapped[str] = mapped_column(String(300), nullable=False)
    target_kind: Mapped[str] = mapped_column(String(30), nullable=False)
    target_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    field_path: Mapped[str] = mapped_column(String(160), nullable=False)
    proposed_value: Mapped[dict | list | str | int | float | bool | None] = mapped_column(JSON)
    current_value: Mapped[dict | list | str | int | float | bool | None] = mapped_column(JSON)
    evidence: Mapped[str | None] = mapped_column(Text)
    confidence: Mapped[float | None] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="PENDING")
    reviewer_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("misa_user_accounts.id", ondelete="RESTRICT"))
    reviewed_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)


class CompanyContextRevision(Revision13Base):
    __tablename__ = "misa_company_context_revisions"
    __table_args__ = (
        ForeignKeyConstraint(
            ["owner_user_id", "company_context_id"],
            ["misa_company_contexts.owner_user_id", "misa_company_contexts.id"],
            name="fk_misa_revision_context_owner",
            ondelete="RESTRICT",
        ),
        UniqueConstraint("company_context_id", "revision", name="uq_misa_context_revision"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    owner_user_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False, index=True)
    company_context_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    snapshot: Mapped[dict] = mapped_column(JSON, nullable=False)
    changed_by_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("misa_user_accounts.id", ondelete="RESTRICT"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)


class Competitor(Revision13Base):
    __tablename__ = "misa_competitors"
    __table_args__ = (
        UniqueConstraint("owner_user_id", "id", name="uq_misa_competitor_owner_id"),
        UniqueConstraint(
            "owner_user_id", "normalized_key", name="uq_misa_competitor_owner_key"
        ).ddl_if(dialect=("sqlite", "mysql", "postgresql")),
        Index(
            "ux_misa_competitor_owner_key", "owner_user_id", "normalized_key",
            unique=True, mssql_where=text("normalized_key IS NOT NULL"),
        ).ddl_if(dialect="mssql"),
        CheckConstraint(
            "approval_status IS NULL OR approval_status IN ('APPROVED', 'PENDING', 'REJECTED')",
            name="ck_misa_competitor_approval_status",
        ),
        CheckConstraint(
            "classification IS NULL OR classification IN ('DIRECT', 'INDIRECT', 'POTENTIAL')",
            name="ck_misa_competitor_classification",
        ),
        CheckConstraint(
            "geographic_tier IS NULL OR geographic_tier IN ('LOCAL', 'CITY', 'STATE', 'NATIONAL', 'GLOBAL')",
            name="ck_misa_competitor_geo_tier",
        ),
        ForeignKeyConstraint(
            ["owner_user_id", "company_context_id"],
            ["misa_company_contexts.owner_user_id", "misa_company_contexts.id"],
            name="fk_misa_competitor_context_owner",
            ondelete="RESTRICT",
        ),
        Index("ix_misa_competitors_owner_context", "owner_user_id", "company_context_id"),
        Index("ix_misa_competitors_owner_approval", "owner_user_id", "approval_status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    owner_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("misa_user_accounts.id", ondelete="RESTRICT"), nullable=False)
    company_context_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    name: Mapped[str] = mapped_column(Unicode(240), nullable=False)
    website: Mapped[str | None] = mapped_column(String(1000))
    description: Mapped[str | None] = mapped_column(Text().with_variant(NVARCHAR(), "mssql"))
    profile: Mapped[dict | None] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="candidate")
    approval_status: Mapped[str | None] = mapped_column(String(20), default="APPROVED")
    classification: Mapped[str | None] = mapped_column(String(20))
    geographic_tier: Mapped[str | None] = mapped_column(String(20))
    location: Mapped[dict | None] = mapped_column(JSON)
    industry: Mapped[str | None] = mapped_column(Unicode(200))
    product_service_overlap: Mapped[list | None] = mapped_column(JSON)
    products_services: Mapped[list | None] = mapped_column(JSON)
    classification_reason: Mapped[str | None] = mapped_column(Text)
    confidence: Mapped[float | None] = mapped_column(Float)
    uncertainty: Mapped[str | None] = mapped_column(Text)
    normalized_key: Mapped[str | None] = mapped_column(String(320))
    is_simulated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    approved_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    last_researched_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)
    updated_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True, default=utc_now, onupdate=utc_now)


class CompetitorEvidence(Revision13Base):
    __tablename__ = "misa_competitor_evidence"
    __table_args__ = (
        ForeignKeyConstraint(
            ["owner_user_id", "competitor_id"],
            ["misa_competitors.owner_user_id", "misa_competitors.id"],
            name="fk_misa_evidence_competitor_owner",
            ondelete="CASCADE",
        ),
        Index("ix_misa_evidence_competitor", "competitor_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    owner_user_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    competitor_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    source_url: Mapped[str] = mapped_column(String(2000), nullable=False)
    evidence: Mapped[dict | None] = mapped_column(JSON)
    captured_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)


class CompetitorLinkedInAnalysis(Revision13Base):
    """Private screenshot-based LinkedIn post analyses for a competitor."""

    __tablename__ = "misa_competitor_linkedin_analyses"
    __table_args__ = (
        CheckConstraint("status IN ('QUEUED', 'RUNNING', 'COMPLETED', 'FAILED')", name="ck_misa_linkedin_analysis_status"),
        ForeignKeyConstraint(
            ["owner_user_id", "competitor_id"],
            ["misa_competitors.owner_user_id", "misa_competitors.id"],
            name="fk_misa_linkedin_analysis_competitor_owner",
            ondelete="CASCADE",
        ),
        Index("ix_misa_linkedin_analysis_owner_competitor", "owner_user_id", "competitor_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    owner_user_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    competitor_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="QUEUED")
    model_provider: Mapped[str] = mapped_column(String(40), nullable=False)
    model_name: Mapped[str] = mapped_column(String(160), nullable=False)
    prompt: Mapped[str] = mapped_column(Text, nullable=False)
    images: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    result: Mapped[str | None] = mapped_column(Text)
    error_message: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime())


class DiscoverySession(Revision13Base):
    __tablename__ = "misa_discovery_sessions"
    __table_args__ = (
        UniqueConstraint("owner_user_id", "id", name="uq_misa_discovery_session_owner"),
        CheckConstraint(
            "status IN ('CONFIGURED', 'RUNNING', 'PARTIAL', 'COMPLETED', 'FAILED')",
            name="ck_misa_discovery_session_status",
        ),
        ForeignKeyConstraint(
            ["owner_user_id", "company_context_id"],
            ["misa_company_contexts.owner_user_id", "misa_company_contexts.id"],
            name="fk_misa_discovery_context_owner", ondelete="RESTRICT",
        ),
        Index("ix_misa_discovery_owner_created", "owner_user_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    owner_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("misa_user_accounts.id", ondelete="RESTRICT"), nullable=False)
    company_context_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    seed_company_name: Mapped[str] = mapped_column(String(240), nullable=False)
    seed_website: Mapped[str | None] = mapped_column(String(1000))
    seed_context: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    geography: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    geographic_tiers: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    permitted_sources: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    selected_research_focus: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    suggested_research_focus: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    selected_target_competitor_ids: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="CONFIGURED")
    provider_mode: Mapped[str] = mapped_column(String(20), nullable=False, default="MOCK")
    retry_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error_message: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now, onupdate=utc_now)


class DiscoveryTierRun(Revision13Base):
    __tablename__ = "misa_discovery_tier_runs"
    __table_args__ = (
        UniqueConstraint("owner_user_id", "id", name="uq_misa_discovery_tier_run_owner"),
        CheckConstraint(
            "tier IN ('LOCAL', 'CITY', 'STATE', 'NATIONAL', 'GLOBAL')",
            name="ck_misa_tier_run_tier",
        ),
        CheckConstraint(
            "status IN ('RUNNING', 'COMPLETED', 'FAILED', 'SKIPPED')",
            name="ck_misa_tier_run_status",
        ),
        ForeignKeyConstraint(
            ["owner_user_id", "session_id"],
            ["misa_discovery_sessions.owner_user_id", "misa_discovery_sessions.id"],
            name="fk_misa_tier_run_session_owner", ondelete="CASCADE",
        ),
        Index("ix_misa_discovery_tier_session", "session_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    owner_user_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    session_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    tier: Mapped[str] = mapped_column(String(20), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    provider_mode: Mapped[str] = mapped_column(String(20), nullable=False)
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    candidate_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    usage_metadata: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    error_message: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime())


class DiscoveryCandidate(Revision13Base):
    __tablename__ = "misa_discovery_candidates"
    __table_args__ = (
        UniqueConstraint("owner_user_id", "id", name="uq_misa_candidate_owner_id"),
        UniqueConstraint("owner_user_id", "session_id", "dedupe_key", name="uq_misa_candidate_session_key"),
        CheckConstraint(
            "review_status IN ('PENDING', 'APPROVED', 'REJECTED')",
            name="ck_misa_candidate_review_status",
        ),
        CheckConstraint(
            "classification IN ('DIRECT', 'INDIRECT', 'POTENTIAL')",
            name="ck_misa_candidate_classification",
        ),
        CheckConstraint(
            "geographic_tier IN ('LOCAL', 'CITY', 'STATE', 'NATIONAL', 'GLOBAL')",
            name="ck_misa_candidate_geo_tier",
        ),
        ForeignKeyConstraint(
            ["owner_user_id", "session_id"],
            ["misa_discovery_sessions.owner_user_id", "misa_discovery_sessions.id"],
            name="fk_misa_candidate_session_owner", ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["owner_user_id", "tier_run_id"],
            ["misa_discovery_tier_runs.owner_user_id", "misa_discovery_tier_runs.id"],
            name="fk_misa_candidate_tier_run_owner", ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["owner_user_id", "competitor_id"],
            ["misa_competitors.owner_user_id", "misa_competitors.id"],
            name="fk_misa_candidate_competitor_owner", ondelete="SET NULL",
        ),
        Index("ix_misa_candidates_session_status", "session_id", "review_status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    owner_user_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    session_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    tier_run_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    competitor_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    name: Mapped[str] = mapped_column(String(240), nullable=False)
    website: Mapped[str | None] = mapped_column(String(1000))
    location: Mapped[dict | None] = mapped_column(JSON)
    geographic_tier: Mapped[str] = mapped_column(String(20), nullable=False)
    industry: Mapped[str | None] = mapped_column(String(200))
    product_service_overlap: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    classification: Mapped[str] = mapped_column(String(20), nullable=False, default="POTENTIAL")
    classification_reason: Mapped[str | None] = mapped_column(Text)
    confidence: Mapped[float | None] = mapped_column(Float)
    uncertainty: Mapped[str | None] = mapped_column(Text)
    dedupe_key: Mapped[str] = mapped_column(String(320), nullable=False)
    review_status: Mapped[str] = mapped_column(String(20), nullable=False, default="PENDING")
    reviewed_by_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("misa_user_accounts.id", ondelete="RESTRICT"))
    reviewed_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    is_simulated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)


class DiscoveryCandidateEvidence(Revision13Base):
    __tablename__ = "misa_discovery_candidate_evidence"
    __table_args__ = (
        ForeignKeyConstraint(
            ["owner_user_id", "candidate_id"],
            ["misa_discovery_candidates.owner_user_id", "misa_discovery_candidates.id"],
            name="fk_misa_candidate_evidence_owner", ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["owner_user_id", "tier_run_id"],
            ["misa_discovery_tier_runs.owner_user_id", "misa_discovery_tier_runs.id"],
            name="fk_misa_candidate_evidence_tier_owner", ondelete="CASCADE",
        ),
        Index("ix_misa_candidate_evidence_candidate", "candidate_id", "captured_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    owner_user_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    candidate_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    tier_run_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    source_reference: Mapped[str] = mapped_column(String(2000), nullable=False)
    source_url: Mapped[str | None] = mapped_column(String(2000))
    title: Mapped[str | None] = mapped_column(String(500))
    excerpt: Mapped[str | None] = mapped_column(Text)
    provider_mode: Mapped[str] = mapped_column(String(20), nullable=False)
    captured_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)


class DiscoveryCandidateDecision(Revision13Base):
    __tablename__ = "misa_discovery_candidate_decisions"
    __table_args__ = (
        CheckConstraint("decision IN ('APPROVED', 'REJECTED')", name="ck_misa_candidate_decision_value"),
        ForeignKeyConstraint(
            ["owner_user_id", "candidate_id"],
            ["misa_discovery_candidates.owner_user_id", "misa_discovery_candidates.id"],
            name="fk_misa_candidate_decision_owner", ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["owner_user_id", "competitor_id"],
            ["misa_competitors.owner_user_id", "misa_competitors.id"],
            name="fk_misa_candidate_decision_competitor_owner", ondelete="SET NULL",
        ),
        Index("ix_misa_candidate_decisions_candidate", "candidate_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    owner_user_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    candidate_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    competitor_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    actor_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("misa_user_accounts.id", ondelete="RESTRICT"), nullable=False)
    decision: Mapped[str] = mapped_column(String(20), nullable=False)
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)


class SourceUrlApproval(Revision13Base):
    """Explicit crawl-URL approval separate from competitor directory approval."""

    __tablename__ = "misa_source_url_approvals"
    __table_args__ = (
        CheckConstraint("scope IN ('COMPETITOR_CRAWL', 'DISCOVERY_SOURCE')", name="ck_misa_url_approval_scope"),
        CheckConstraint("status IN ('APPROVED', 'REVOKED')", name="ck_misa_url_approval_status"),
        UniqueConstraint("owner_user_id", "competitor_id", "url_hash", name="uq_misa_url_approval_comp_hash"),
        ForeignKeyConstraint(
            ["owner_user_id", "competitor_id"],
            ["misa_competitors.owner_user_id", "misa_competitors.id"],
            name="fk_misa_url_approval_competitor_owner",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["owner_user_id", "discovery_candidate_id"],
            ["misa_discovery_candidates.owner_user_id", "misa_discovery_candidates.id"],
            name="fk_misa_url_approval_candidate_owner",
            ondelete="SET NULL",
        ),
        Index("ix_misa_url_approvals_owner_competitor", "owner_user_id", "competitor_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    owner_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("misa_user_accounts.id", ondelete="RESTRICT"), nullable=False)
    competitor_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    discovery_candidate_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    url: Mapped[str] = mapped_column(String(2000), nullable=False)
    url_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    scope: Mapped[str] = mapped_column(String(40), nullable=False, default="COMPETITOR_CRAWL")
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="APPROVED")
    approved_by_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("misa_user_accounts.id", ondelete="RESTRICT"), nullable=False)
    approved_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)
    revoked_at: Mapped[datetime | None] = mapped_column(UTCDateTime())


class ResearchJob(Revision13Base):
    __tablename__ = "misa_research_jobs"
    __table_args__ = (
        UniqueConstraint("owner_user_id", "id", name="uq_misa_job_owner_id"),
        ForeignKeyConstraint(
            ["owner_user_id", "company_context_id"],
            ["misa_company_contexts.owner_user_id", "misa_company_contexts.id"],
            name="fk_misa_job_context_owner",
            ondelete="RESTRICT",
        ),
        Index("ix_misa_jobs_owner_created", "owner_user_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    owner_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("misa_user_accounts.id", ondelete="RESTRICT"), nullable=False)
    company_context_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    context_snapshot: Mapped[dict | None] = mapped_column(JSON)
    objective: Mapped[str] = mapped_column(Text().with_variant(NVARCHAR(), "mssql"), nullable=False)
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="DRAFT")
    competitor_ids: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    source_ids: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    geographic_scope: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    research_focus: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    user_constraints: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    current_iteration: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    dispatch_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    dispatch_payload: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))
    current_agent: Mapped[str | None] = mapped_column(String(100))
    progress_percent: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    pause_requested: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    stop_requested: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    provider_name: Mapped[str | None] = mapped_column(String(100))
    model_name: Mapped[str | None] = mapped_column(String(160))
    provider_mode: Mapped[str | None] = mapped_column(String(40))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now, onupdate=utc_now)
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime())


class ResearchIteration(Revision13Base):
    __tablename__ = "misa_research_iterations"
    __table_args__ = (
        UniqueConstraint("owner_user_id", "id", name="uq_misa_research_iter_owner_id"),
        UniqueConstraint(
            "owner_user_id",
            "research_job_id",
            "id",
            name="uq_misa_research_iter_owner_job_id",
        ),
        UniqueConstraint("research_job_id", "iteration_number", name="uq_misa_research_iter_number"),
        ForeignKeyConstraint(
            ["owner_user_id", "research_job_id"],
            ["misa_research_jobs.owner_user_id", "misa_research_jobs.id"],
            name="fk_misa_research_iter_job_owner",
            ondelete="RESTRICT",
        ),
        Index("ix_misa_research_iter_job", "research_job_id", "iteration_number"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    owner_user_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    research_job_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    iteration_number: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="PLANNED")
    plan: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    provider_name: Mapped[str] = mapped_column(String(100), nullable=False)
    model_name: Mapped[str] = mapped_column(String(160), nullable=False)
    provider_mode: Mapped[str] = mapped_column(String(40), nullable=False)
    token_usage: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime())


class ResearchTask(Revision13Base):
    __tablename__ = "misa_research_tasks"
    __table_args__ = (
        UniqueConstraint("owner_user_id", "id", name="uq_misa_research_task_owner_id"),
        UniqueConstraint("iteration_id", "task_key", name="uq_misa_research_task_key"),
        ForeignKeyConstraint(
            ["owner_user_id", "iteration_id"],
            ["misa_research_iterations.owner_user_id", "misa_research_iterations.id"],
            name="fk_misa_research_task_iter_owner",
            ondelete="RESTRICT",
        ),
        Index("ix_misa_research_tasks_ready", "iteration_id", "status", "execution_priority"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    owner_user_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    iteration_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    task_key: Mapped[str] = mapped_column(String(100), nullable=False)
    objective: Mapped[str] = mapped_column(Text, nullable=False)
    agent_name: Mapped[str] = mapped_column(String(100), nullable=False)
    input_requirements: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    dependencies: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    focus_areas: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    permitted_sources: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    execution_priority: Mapped[int] = mapped_column(Integer, nullable=False, default=50)
    parallelizable: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    approval_required: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="PENDING")
    retry_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_retries: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    timeout_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=30, server_default="30")
    result: Mapped[dict | None] = mapped_column(JSON)
    error_message: Mapped[str | None] = mapped_column(Text)
    approved_by_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("misa_user_accounts.id", ondelete="RESTRICT"))
    approved_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now, onupdate=utc_now)
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime())


class ResearchAgentRun(Revision13Base):
    __tablename__ = "misa_research_agent_runs"
    __table_args__ = (
        UniqueConstraint("task_id", "attempt", name="uq_misa_research_run_attempt"),
        ForeignKeyConstraint(
            ["owner_user_id", "iteration_id"],
            ["misa_research_iterations.owner_user_id", "misa_research_iterations.id"],
            name="fk_misa_research_run_iter_owner",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["owner_user_id", "task_id"],
            ["misa_research_tasks.owner_user_id", "misa_research_tasks.id"],
            name="fk_misa_research_run_task_owner",
            ondelete="RESTRICT",
        ),
        Index("ix_misa_research_runs_task", "task_id", "attempt"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    owner_user_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    iteration_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    task_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    agent_name: Mapped[str] = mapped_column(String(100), nullable=False)
    attempt: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="RUNNING")
    input_metadata: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    output_metadata: Mapped[dict | None] = mapped_column(JSON)
    provider_name: Mapped[str | None] = mapped_column(String(100))
    model_name: Mapped[str | None] = mapped_column(String(160))
    provider_mode: Mapped[str | None] = mapped_column(String(40))
    token_usage: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    error_message: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime())


class ResearchEvent(Revision13Base):
    __tablename__ = "misa_research_events"
    __table_args__ = (
        ForeignKeyConstraint(
            ["owner_user_id", "research_job_id"],
            ["misa_research_jobs.owner_user_id", "misa_research_jobs.id"],
            name="fk_misa_research_event_job_owner",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["owner_user_id", "iteration_id"],
            ["misa_research_iterations.owner_user_id", "misa_research_iterations.id"],
            name="fk_misa_research_event_iter_owner",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["owner_user_id", "task_id"],
            ["misa_research_tasks.owner_user_id", "misa_research_tasks.id"],
            name="fk_misa_research_event_task_owner",
            ondelete="RESTRICT",
        ),
        Index("ix_misa_research_events_job", "research_job_id", "id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    owner_user_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    research_job_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    iteration_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    task_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    event_type: Mapped[str] = mapped_column(String(60), nullable=False)
    message: Mapped[str] = mapped_column(String(1000), nullable=False)
    data: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)


class ResearchCheckpoint(Revision13Base):
    __tablename__ = "misa_research_checkpoints"
    __table_args__ = (
        UniqueConstraint("iteration_id", "checkpoint_id", name="uq_misa_research_checkpoint_key"),
        ForeignKeyConstraint(
            ["owner_user_id", "research_job_id"],
            ["misa_research_jobs.owner_user_id", "misa_research_jobs.id"],
            name="fk_misa_research_checkpoint_job_owner",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["owner_user_id", "iteration_id"],
            ["misa_research_iterations.owner_user_id", "misa_research_iterations.id"],
            name="fk_misa_research_checkpoint_iter_owner",
            ondelete="RESTRICT",
        ),
        Index("ix_misa_research_checkpoints_job", "research_job_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    owner_user_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    research_job_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    iteration_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    checkpoint_id: Mapped[str] = mapped_column(String(255), nullable=False)
    checkpoint_node: Mapped[str | None] = mapped_column(String(100))
    next_nodes: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    state_summary: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)


class ResearchFinding(Revision13Base):
    __tablename__ = "misa_research_findings"
    __table_args__ = (
        UniqueConstraint("owner_user_id", "id", name="uq_misa_research_finding_owner_id"),
        UniqueConstraint(
            "owner_user_id",
            "research_job_id",
            "id",
            name="uq_misa_research_finding_owner_job_id",
        ),
        UniqueConstraint(
            "owner_user_id",
            "research_job_id",
            "iteration_id",
            "id",
            name="uq_misa_research_finding_owner_job_iter_id",
        ),
        ForeignKeyConstraint(
            ["owner_user_id", "research_job_id"],
            ["misa_research_jobs.owner_user_id", "misa_research_jobs.id"],
            name="fk_misa_research_finding_job_owner",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["owner_user_id", "iteration_id"],
            ["misa_research_iterations.owner_user_id", "misa_research_iterations.id"],
            name="fk_misa_research_finding_iter_owner",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["owner_user_id", "task_id"],
            ["misa_research_tasks.owner_user_id", "misa_research_tasks.id"],
            name="fk_misa_research_finding_task_owner",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["owner_user_id", "competitor_id"],
            ["misa_competitors.owner_user_id", "misa_competitors.id"],
            name="fk_misa_research_finding_competitor_owner",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "review_status IN ('PENDING', 'ACCEPTED', 'REJECTED', 'NEEDS_RESEARCH')",
            name="ck_misa_research_finding_review",
        ),
        CheckConstraint(
            "finding_type IN ('OBSERVED_FACT', 'ANALYSIS', 'INFERENCE', 'UNCERTAIN', 'CONFLICTING')",
            name="ck_misa_research_finding_type",
        ),
        CheckConstraint(
            "confidence_level IN ('HIGH', 'MEDIUM', 'LOW', 'UNKNOWN')",
            name="ck_misa_research_finding_confidence",
        ),
        CheckConstraint(
            "evidence_strength IN ('HIGH', 'MEDIUM', 'LOW', 'UNKNOWN')",
            name="ck_misa_research_finding_evidence_strength",
        ),
        Index("ix_misa_research_findings_job", "research_job_id", "iteration_id", "created_at"),
        Index("ix_misa_research_findings_category", "research_job_id", "iteration_id", "category"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    owner_user_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    research_job_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    iteration_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    task_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    title: Mapped[str] = mapped_column(Unicode(500), nullable=False)
    summary: Mapped[str] = mapped_column(Text().with_variant(NVARCHAR(), "mssql"), nullable=False)
    explanation: Mapped[str] = mapped_column(Text, nullable=False, default="")
    category: Mapped[str] = mapped_column(String(80), nullable=False, default="other")
    finding_type: Mapped[str] = mapped_column(String(30), nullable=False, default="UNCERTAIN")
    subject_ref: Mapped[str | None] = mapped_column(String(120))
    claim_key: Mapped[str | None] = mapped_column(String(420))
    normalized_statement: Mapped[str | None] = mapped_column(Text)
    dedupe_key: Mapped[str | None] = mapped_column(String(64), index=True)
    competitor_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    evidence: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    source_refs: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    confidence: Mapped[float | None] = mapped_column(Float)
    confidence_level: Mapped[str] = mapped_column(String(20), nullable=False, default="UNKNOWN")
    confidence_explanation: Mapped[str] = mapped_column(Text, nullable=False, default="")
    evidence_strength: Mapped[str] = mapped_column(String(20), nullable=False, default="UNKNOWN")
    independent_source_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_simulated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    review_status: Mapped[str] = mapped_column(String(20), nullable=False, default="PENDING")
    reviewer_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("misa_user_accounts.id", ondelete="RESTRICT"))
    reviewed_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    first_observed_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)
    last_observed_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)


class ResearchEvidence(Revision13Base):
    __tablename__ = "misa_research_evidence"
    __table_args__ = (
        UniqueConstraint("owner_user_id", "id", name="uq_misa_research_evidence_owner_id"),
        UniqueConstraint(
            "owner_user_id",
            "research_job_id",
            "iteration_id",
            "id",
            name="uq_misa_research_evidence_owner_job_iter_id",
        ),
        ForeignKeyConstraint(
            ["owner_user_id", "research_job_id"],
            ["misa_research_jobs.owner_user_id", "misa_research_jobs.id"],
            name="fk_misa_research_evidence_job_owner",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["owner_user_id", "research_job_id", "iteration_id"],
            [
                "misa_research_iterations.owner_user_id",
                "misa_research_iterations.research_job_id",
                "misa_research_iterations.id",
            ],
            name="fk_misa_research_evidence_iteration_job_owner",
            ondelete="RESTRICT",
        ),
        Index("ix_misa_research_evidence_job", "research_job_id", "iteration_id", "source_ref"),
        CheckConstraint(
            "access_status IN ('AVAILABLE', 'ACCESS_ISSUE', 'NOT_CHECKED', 'SIMULATED', 'UNAVAILABLE', 'UNKNOWN')",
            name="ck_misa_research_evidence_access",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    owner_user_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    research_job_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    iteration_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    source_ref: Mapped[str] = mapped_column(String(500), nullable=False)
    source_type: Mapped[str] = mapped_column(String(40), nullable=False)
    source_label: Mapped[str | None] = mapped_column(String(500))
    original_url: Mapped[str | None] = mapped_column(String(2000))
    original_post_permalink: Mapped[str | None] = mapped_column(String(2000))
    document_reference: Mapped[str | None] = mapped_column(String(500))
    content_location: Mapped[str | None] = mapped_column(String(500))
    relevant_excerpt: Mapped[str | None] = mapped_column(Text)
    collected_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)
    published_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    agent_name: Mapped[str] = mapped_column(String(100), nullable=False)
    content_hash: Mapped[str | None] = mapped_column(String(64))
    access_status: Mapped[str] = mapped_column(String(30), nullable=False, default="UNKNOWN")
    access_limitation: Mapped[str | None] = mapped_column(String(1000))
    source_authority: Mapped[str | None] = mapped_column(String(40))
    is_simulated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)


class ResearchFindingEvidence(Revision13Base):
    __tablename__ = "misa_research_finding_evidence"
    __table_args__ = (
        UniqueConstraint("finding_id", "evidence_id", name="uq_misa_research_finding_evidence"),
        ForeignKeyConstraint(
            ["owner_user_id", "research_job_id", "iteration_id", "finding_id"],
            [
                "misa_research_findings.owner_user_id",
                "misa_research_findings.research_job_id",
                "misa_research_findings.iteration_id",
                "misa_research_findings.id",
            ],
            name="fk_misa_research_finding_evidence_finding",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["owner_user_id", "research_job_id", "iteration_id", "evidence_id"],
            [
                "misa_research_evidence.owner_user_id",
                "misa_research_evidence.research_job_id",
                "misa_research_evidence.iteration_id",
                "misa_research_evidence.id",
            ],
            name="fk_misa_research_finding_evidence_evidence",
            ondelete="RESTRICT",
        ),
        Index("ix_misa_research_finding_evidence_finding", "finding_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    owner_user_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    research_job_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    iteration_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    finding_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    evidence_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)


class ResearchFindingReview(Revision13Base):
    __tablename__ = "misa_research_finding_reviews"
    __table_args__ = (
        ForeignKeyConstraint(
            ["owner_user_id", "research_job_id", "iteration_id", "finding_id"],
            [
                "misa_research_findings.owner_user_id",
                "misa_research_findings.research_job_id",
                "misa_research_findings.iteration_id",
                "misa_research_findings.id",
            ],
            name="fk_misa_research_finding_review_finding",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["reviewer_user_id"],
            ["misa_user_accounts.id"],
            name="fk_misa_research_finding_review_user",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "decision IN ('ACCEPTED', 'REJECTED', 'NEEDS_RESEARCH')",
            name="ck_misa_research_finding_review_decision",
        ),
        Index("ix_misa_research_finding_reviews", "finding_id", "reviewed_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    owner_user_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    research_job_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    iteration_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    finding_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    reviewer_user_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    previous_decision: Mapped[str] = mapped_column(String(20), nullable=False)
    decision: Mapped[str] = mapped_column(String(20), nullable=False)
    note: Mapped[str | None] = mapped_column(String(1000))
    reviewed_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)


class ResearchFindingRelation(Revision13Base):
    __tablename__ = "misa_research_finding_relations"
    __table_args__ = (
        UniqueConstraint(
            "owner_user_id",
            "research_job_id",
            "from_finding_id",
            "to_finding_id",
            "relation_type",
            name="uq_misa_research_finding_relation",
        ),
        ForeignKeyConstraint(
            ["owner_user_id", "research_job_id", "from_finding_id"],
            [
                "misa_research_findings.owner_user_id",
                "misa_research_findings.research_job_id",
                "misa_research_findings.id",
            ],
            name="fk_misa_research_relation_from",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["owner_user_id", "research_job_id", "to_finding_id"],
            [
                "misa_research_findings.owner_user_id",
                "misa_research_findings.research_job_id",
                "misa_research_findings.id",
            ],
            name="fk_misa_research_relation_to",
            ondelete="RESTRICT",
        ),
        CheckConstraint("from_finding_id != to_finding_id", name="ck_misa_research_relation_not_self"),
        CheckConstraint(
            "relation_type IN ('DUPLICATE_OF', 'REPEATS', 'UPDATED_FROM', 'RELATED_TO')",
            name="ck_misa_research_relation_type",
        ),
        Index("ix_misa_research_finding_relations_from", "research_job_id", "from_finding_id"),
        Index("ix_misa_research_finding_relations_to", "research_job_id", "to_finding_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    owner_user_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    research_job_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    from_finding_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    to_finding_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    relation_type: Mapped[str] = mapped_column(String(30), nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)


class ResearchConflict(Revision13Base):
    __tablename__ = "misa_research_conflicts"
    __table_args__ = (
        UniqueConstraint(
            "owner_user_id",
            "research_job_id",
            "conflict_key",
            name="uq_misa_research_conflict_key",
        ),
        UniqueConstraint(
            "owner_user_id",
            "research_job_id",
            "id",
            name="uq_misa_research_conflict_owner_job_id",
        ),
        ForeignKeyConstraint(
            ["owner_user_id", "research_job_id"],
            ["misa_research_jobs.owner_user_id", "misa_research_jobs.id"],
            name="fk_misa_research_conflict_job",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["owner_user_id", "research_job_id", "detected_iteration_id"],
            [
                "misa_research_iterations.owner_user_id",
                "misa_research_iterations.research_job_id",
                "misa_research_iterations.id",
            ],
            name="fk_misa_research_conflict_iteration",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "status IN ('UNRESOLVED', 'RESOLVED', 'NEEDS_RESEARCH')",
            name="ck_misa_research_conflict_status",
        ),
        Index("ix_misa_research_conflicts_job", "research_job_id", "status", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    owner_user_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    research_job_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    detected_iteration_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    claim_key: Mapped[str] = mapped_column(String(420), nullable=False)
    conflict_key: Mapped[str] = mapped_column(String(64), nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="UNRESOLVED")
    review_status: Mapped[str] = mapped_column(String(20), nullable=False, default="PENDING")
    reviewer_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("misa_user_accounts.id", ondelete="RESTRICT"))
    reviewed_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    resolution_note: Mapped[str | None] = mapped_column(String(1000))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)


class ResearchConflictMember(Revision13Base):
    __tablename__ = "misa_research_conflict_members"
    __table_args__ = (
        UniqueConstraint("conflict_id", "finding_id", name="uq_misa_research_conflict_member"),
        ForeignKeyConstraint(
            ["owner_user_id", "research_job_id", "conflict_id"],
            [
                "misa_research_conflicts.owner_user_id",
                "misa_research_conflicts.research_job_id",
                "misa_research_conflicts.id",
            ],
            name="fk_misa_research_conflict_member_conflict",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["owner_user_id", "research_job_id", "finding_id"],
            [
                "misa_research_findings.owner_user_id",
                "misa_research_findings.research_job_id",
                "misa_research_findings.id",
            ],
            name="fk_misa_research_conflict_member_finding",
            ondelete="RESTRICT",
        ),
        Index("ix_misa_research_conflict_members_conflict", "conflict_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    owner_user_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    research_job_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    conflict_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    finding_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)


class ResearchConflictReview(Revision13Base):
    __tablename__ = "misa_research_conflict_reviews"
    __table_args__ = (
        ForeignKeyConstraint(
            ["owner_user_id", "research_job_id", "conflict_id"],
            [
                "misa_research_conflicts.owner_user_id",
                "misa_research_conflicts.research_job_id",
                "misa_research_conflicts.id",
            ],
            name="fk_misa_research_conflict_review_conflict",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["reviewer_user_id"],
            ["misa_user_accounts.id"],
            name="fk_misa_research_conflict_review_user",
            ondelete="RESTRICT",
        ),
        Index("ix_misa_research_conflict_reviews", "conflict_id", "reviewed_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    owner_user_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    research_job_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    conflict_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    reviewer_user_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    previous_status: Mapped[str] = mapped_column(String(30), nullable=False)
    new_status: Mapped[str] = mapped_column(String(30), nullable=False)
    note: Mapped[str | None] = mapped_column(String(1000))
    reviewed_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)


class ResearchEmbedding(Revision13Base):
    __tablename__ = "misa_research_embeddings"
    __table_args__ = (
        ForeignKeyConstraint(
            ["owner_user_id", "research_job_id"],
            ["misa_research_jobs.owner_user_id", "misa_research_jobs.id"],
            name="fk_misa_research_embedding_job",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["owner_user_id", "research_job_id", "iteration_id"],
            [
                "misa_research_iterations.owner_user_id",
                "misa_research_iterations.research_job_id",
                "misa_research_iterations.id",
            ],
            name="fk_misa_research_embedding_iteration",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["owner_user_id", "research_job_id", "iteration_id", "evidence_id"],
            [
                "misa_research_evidence.owner_user_id",
                "misa_research_evidence.research_job_id",
                "misa_research_evidence.iteration_id",
                "misa_research_evidence.id",
            ],
            name="fk_misa_research_embedding_evidence",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "status IN ('PENDING', 'READY', 'FAILED', 'UNAVAILABLE')",
            name="ck_misa_research_embedding_status",
        ),
        CheckConstraint("vector_dimensions IS NULL OR vector_dimensions > 0", name="ck_misa_research_embedding_dimensions"),
        Index("ix_misa_research_embeddings_source", "owner_user_id", "source_ref"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    owner_user_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    research_job_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    iteration_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    evidence_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    source_ref: Mapped[str] = mapped_column(String(500), nullable=False)
    model_provider: Mapped[str | None] = mapped_column(String(100))
    model_name: Mapped[str | None] = mapped_column(String(160))
    model_version: Mapped[str | None] = mapped_column(String(160))
    vector_dimensions: Mapped[int | None] = mapped_column(Integer)
    vector: Mapped[list | None] = mapped_column(JSON)
    content_hash: Mapped[str | None] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="PENDING")
    error_message: Mapped[str | None] = mapped_column(String(1000))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)


class ResearchResult(Revision13Base):
    __tablename__ = "misa_research_results"
    __table_args__ = (
        UniqueConstraint("iteration_id", name="uq_misa_research_result_iteration"),
        ForeignKeyConstraint(
            ["owner_user_id", "research_job_id"],
            ["misa_research_jobs.owner_user_id", "misa_research_jobs.id"],
            name="fk_misa_research_result_job_owner",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["owner_user_id", "iteration_id"],
            ["misa_research_iterations.owner_user_id", "misa_research_iterations.id"],
            name="fk_misa_research_result_iter_owner",
            ondelete="RESTRICT",
        ),
        Index("ix_misa_research_results_job", "research_job_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    owner_user_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    research_job_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    iteration_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    finding_ids: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    source_refs: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    provider_name: Mapped[str] = mapped_column(String(100), nullable=False)
    model_name: Mapped[str] = mapped_column(String(160), nullable=False)
    provider_mode: Mapped[str] = mapped_column(String(40), nullable=False)
    is_simulated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    review_status: Mapped[str] = mapped_column(String(20), nullable=False, default="PENDING")
    reviewer_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("misa_user_accounts.id", ondelete="RESTRICT"))
    reviewed_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)


class ResearchToolExecution(Revision13Base):
    __tablename__ = "misa_research_tool_executions"
    __table_args__ = (
        ForeignKeyConstraint(
            ["owner_user_id", "research_job_id"],
            ["misa_research_jobs.owner_user_id", "misa_research_jobs.id"],
            name="fk_misa_research_tool_job_owner",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["owner_user_id", "iteration_id"],
            ["misa_research_iterations.owner_user_id", "misa_research_iterations.id"],
            name="fk_misa_research_tool_iter_owner",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["owner_user_id", "task_id"],
            ["misa_research_tasks.owner_user_id", "misa_research_tasks.id"],
            name="fk_misa_research_tool_task_owner",
            ondelete="RESTRICT",
        ),
        Index("ix_misa_research_tools_task", "task_id", "started_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    owner_user_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    research_job_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    iteration_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    task_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    tool_name: Mapped[str] = mapped_column(String(100), nullable=False)
    tool_input: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    tool_output: Mapped[dict | None] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(30), nullable=False)
    error_message: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    duration_ms: Mapped[int | None] = mapped_column(Integer)


class ResearchAgentAvailability(Revision13Base):
    __tablename__ = "misa_research_agent_availability"

    agent_name: Mapped[str] = mapped_column(String(100), primary_key=True)
    is_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False)
    changed_by_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("misa_user_accounts.id", ondelete="RESTRICT"), nullable=False)
    reason: Mapped[str | None] = mapped_column(String(500))
    changed_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)


class ChatConversation(Revision13Base):
    __tablename__ = "misa_chat_conversations"
    __table_args__ = (
        UniqueConstraint("owner_user_id", "id", name="uq_misa_chat_owner_id"),
        ForeignKeyConstraint(
            ["owner_user_id", "company_context_id"],
            ["misa_company_contexts.owner_user_id", "misa_company_contexts.id"],
            name="fk_misa_chat_context_owner",
            ondelete="RESTRICT",
        ),
        Index("ix_misa_chat_owner_updated", "owner_user_id", "updated_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    owner_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("misa_user_accounts.id", ondelete="RESTRICT"), nullable=False)
    company_context_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    title: Mapped[str] = mapped_column(Unicode(240), nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now, onupdate=utc_now)


class ChatMessage(Revision13Base):
    __tablename__ = "misa_chat_messages"
    __table_args__ = (
        UniqueConstraint("owner_user_id", "id", name="uq_misa_chat_message_owner_id"),
        UniqueConstraint("conversation_id", "sequence", name="uq_misa_chat_message_sequence"),
        UniqueConstraint(
            "owner_user_id", "conversation_id", "idempotency_key", name="uq_misa_chat_message_idempotency"
        ).ddl_if(dialect=("sqlite", "mysql", "postgresql")),
        Index(
            "ux_misa_chat_message_idempotency", "owner_user_id", "conversation_id", "idempotency_key",
            unique=True, mssql_where=text("idempotency_key IS NOT NULL"),
        ).ddl_if(dialect="mssql"),
        ForeignKeyConstraint(
            ["owner_user_id", "conversation_id"],
            ["misa_chat_conversations.owner_user_id", "misa_chat_conversations.id"],
            name="fk_misa_chat_message_conversation_owner",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["owner_user_id", "reply_to_message_id"],
            ["misa_chat_messages.owner_user_id", "misa_chat_messages.id"],
            name="fk_misa_chat_message_reply_owner",
            ondelete="RESTRICT",
        ),
        CheckConstraint("role IN ('USER', 'ASSISTANT', 'TOOL')", name="ck_misa_chat_message_role"),
        CheckConstraint(
            "status IN ('QUEUED', 'STREAMING', 'COMPLETED', 'FAILED', 'CANCELLED')",
            name="ck_misa_chat_message_status",
        ),
        Index("ix_misa_chat_messages_conversation_sequence", "conversation_id", "sequence"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    owner_user_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    conversation_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    role: Mapped[str] = mapped_column(String(20), nullable=False)
    content: Mapped[str] = mapped_column(Text().with_variant(NVARCHAR(), "mssql"), nullable=False, default="")
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="COMPLETED")
    idempotency_key: Mapped[str | None] = mapped_column(String(160))
    reply_to_message_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    provider_mode: Mapped[str | None] = mapped_column(String(40))
    provider_name: Mapped[str | None] = mapped_column(String(100))
    model_name: Mapped[str | None] = mapped_column(String(160))
    metadata_json: Mapped[dict] = mapped_column("metadata", JSON, nullable=False, default=dict)
    error_code: Mapped[str | None] = mapped_column(String(80))
    cancel_requested: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now, onupdate=utc_now)
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime())


class ChatToolExecution(Revision13Base):
    __tablename__ = "misa_chat_tool_executions"
    __table_args__ = (
        ForeignKeyConstraint(
            ["owner_user_id", "conversation_id"],
            ["misa_chat_conversations.owner_user_id", "misa_chat_conversations.id"],
            name="fk_misa_chat_tool_conversation_owner",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["owner_user_id", "message_id"],
            ["misa_chat_messages.owner_user_id", "misa_chat_messages.id"],
            name="fk_misa_chat_tool_message_owner",
            ondelete="CASCADE",
        ),
        CheckConstraint("status IN ('SUCCEEDED', 'FAILED', 'TIMED_OUT')", name="ck_misa_chat_tool_status"),
        Index("ix_misa_chat_tools_message", "message_id", "started_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    owner_user_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    conversation_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    message_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    tool_name: Mapped[str] = mapped_column(String(100), nullable=False)
    input_json: Mapped[dict] = mapped_column("input", JSON, nullable=False, default=dict)
    output_json: Mapped[dict | None] = mapped_column("output", JSON)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    error_code: Mapped[str | None] = mapped_column(String(80))
    started_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    duration_ms: Mapped[int | None] = mapped_column(Integer)


class ChatCitation(Revision13Base):
    __tablename__ = "misa_chat_citations"
    __table_args__ = (
        CheckConstraint(
            "source_type IN ('COMPANY_CONTEXT', 'COMPANY_WEBSITE', 'COMPANY_DOCUMENT')",
            name="ck_misa_chat_citation_source_type",
        ),
        ForeignKeyConstraint(
            ["owner_user_id", "conversation_id"],
            ["misa_chat_conversations.owner_user_id", "misa_chat_conversations.id"],
            name="fk_misa_chat_citation_conversation_owner",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["owner_user_id", "message_id"],
            ["misa_chat_messages.owner_user_id", "misa_chat_messages.id"],
            name="fk_misa_chat_citation_message_owner",
            ondelete="CASCADE",
        ),
        UniqueConstraint("message_id", "source_type", "source_id", name="uq_misa_chat_citation_source"),
        Index("ix_misa_chat_citations_message", "message_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    owner_user_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    conversation_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    message_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    source_type: Mapped[str] = mapped_column(String(40), nullable=False)
    source_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    source_url: Mapped[str | None] = mapped_column(String(2000))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)


class FileAsset(Revision13Base):
    __tablename__ = "misa_file_assets"
    __table_args__ = (
        ForeignKeyConstraint(
            ["owner_user_id", "company_context_id"],
            ["misa_company_contexts.owner_user_id", "misa_company_contexts.id"],
            name="fk_misa_file_context_owner",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["owner_user_id", "research_job_id"],
            ["misa_research_jobs.owner_user_id", "misa_research_jobs.id"],
            name="fk_misa_file_job_owner",
            ondelete="RESTRICT",
        ),
        Index("ix_misa_files_owner_created", "owner_user_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    owner_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("misa_user_accounts.id", ondelete="RESTRICT"), nullable=False)
    company_context_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    research_job_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    category: Mapped[str] = mapped_column(String(40), nullable=False)
    original_filename: Mapped[str] = mapped_column(Unicode(300), nullable=False)
    content_type: Mapped[str | None] = mapped_column(String(120))
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    storage_key: Mapped[str] = mapped_column(String(500), nullable=False, unique=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)


class Report(Revision13Base):
    __tablename__ = "misa_reports"
    __table_args__ = (
        UniqueConstraint("owner_user_id", "id", name="uq_misa_report_owner_id"),
        CheckConstraint(
            "report_type IN ('COMPETITOR_ANALYSIS', 'COMPANY_RESEARCH', "
            "'MARKETING_STRATEGY_ANALYSIS', 'SOCIAL_MEDIA_ANALYSIS', 'COMPARATIVE_ANALYSIS')",
            name="ck_misa_report_type",
        ),
        CheckConstraint(
            "status IN ('GENERATING', 'READY', 'FAILED')",
            name="ck_misa_report_status",
        ),
        ForeignKeyConstraint(
            ["owner_user_id", "company_context_id"],
            ["misa_company_contexts.owner_user_id", "misa_company_contexts.id"],
            name="fk_misa_report_context_owner",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["owner_user_id", "research_job_id"],
            ["misa_research_jobs.owner_user_id", "misa_research_jobs.id"],
            name="fk_misa_report_job_owner",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["owner_user_id", "research_job_id", "iteration_id"],
            [
                "misa_research_iterations.owner_user_id",
                "misa_research_iterations.research_job_id",
                "misa_research_iterations.id",
            ],
            name="fk_misa_report_iteration_owner",
            ondelete="RESTRICT",
        ),
        Index("ix_misa_reports_owner_updated", "owner_user_id", "updated_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    owner_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("misa_user_accounts.id", ondelete="RESTRICT"), nullable=False)
    company_context_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    research_job_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    iteration_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    title: Mapped[str] = mapped_column(Unicode(240), nullable=False)
    report_type: Mapped[str] = mapped_column(String(40), nullable=False)
    competitor_ids: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="READY")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now, onupdate=utc_now)


class ReportVersion(Revision13Base):
    __tablename__ = "misa_report_versions"
    __table_args__ = (
        UniqueConstraint(
            "owner_user_id", "report_id", "version_number",
            name="uq_misa_report_version_number",
        ),
        UniqueConstraint(
            "owner_user_id", "report_id", "research_job_id", "iteration_id", "id",
            name="uq_misa_report_version_scope",
        ),
        CheckConstraint(
            "status IN ('GENERATING', 'READY', 'FAILED')",
            name="ck_misa_report_version_status",
        ),
        ForeignKeyConstraint(
            ["owner_user_id", "report_id"],
            ["misa_reports.owner_user_id", "misa_reports.id"],
            name="fk_misa_report_version_report_owner",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["owner_user_id", "research_job_id", "iteration_id"],
            [
                "misa_research_iterations.owner_user_id",
                "misa_research_iterations.research_job_id",
                "misa_research_iterations.id",
            ],
            name="fk_misa_report_version_iteration_owner",
            ondelete="RESTRICT",
        ),
        Index("ix_misa_report_versions_report", "report_id", "version_number"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    owner_user_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    report_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    research_job_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    iteration_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    selected_sections: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    content: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="GENERATING")
    error_message: Mapped[str | None] = mapped_column(String(1000))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime())


class ReportVersionFinding(Revision13Base):
    __tablename__ = "misa_report_version_findings"
    __table_args__ = (
        UniqueConstraint("report_version_id", "finding_id", name="uq_misa_report_version_finding"),
        ForeignKeyConstraint(
            ["owner_user_id", "report_id", "research_job_id", "iteration_id", "report_version_id"],
            [
                "misa_report_versions.owner_user_id",
                "misa_report_versions.report_id",
                "misa_report_versions.research_job_id",
                "misa_report_versions.iteration_id",
                "misa_report_versions.id",
            ],
            name="fk_misa_report_finding_version",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["owner_user_id", "research_job_id", "iteration_id", "finding_id"],
            [
                "misa_research_findings.owner_user_id",
                "misa_research_findings.research_job_id",
                "misa_research_findings.iteration_id",
                "misa_research_findings.id",
            ],
            name="fk_misa_report_finding_source",
            ondelete="RESTRICT",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    owner_user_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    report_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    report_version_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    research_job_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    iteration_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    finding_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)


class ReportVersionFile(Revision13Base):
    __tablename__ = "misa_report_version_files"
    __table_args__ = (
        UniqueConstraint("report_version_id", "format", name="uq_misa_report_version_format"),
        UniqueConstraint("file_asset_id", name="uq_misa_report_file_asset"),
        CheckConstraint("format IN ('PDF', 'DOCX', 'XLSX', 'CSV')", name="ck_misa_report_file_format"),
        ForeignKeyConstraint(
            ["owner_user_id", "report_id", "research_job_id", "iteration_id", "report_version_id"],
            [
                "misa_report_versions.owner_user_id",
                "misa_report_versions.report_id",
                "misa_report_versions.research_job_id",
                "misa_report_versions.iteration_id",
                "misa_report_versions.id",
            ],
            name="fk_misa_report_file_version",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["file_asset_id"],
            ["misa_file_assets.id"],
            name="fk_misa_report_file_asset",
            ondelete="RESTRICT",
        ),
        Index("ix_misa_report_files_owner", "owner_user_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    owner_user_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    report_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    report_version_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    research_job_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    iteration_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    file_asset_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    format: Mapped[str] = mapped_column(String(10), nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)


class UserPreference(Revision13Base):
    __tablename__ = "misa_user_preferences"

    owner_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("misa_user_accounts.id", ondelete="RESTRICT"), primary_key=True)
    preferences: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now, onupdate=utc_now)


class UserProfile(Revision13Base):
    __tablename__ = "misa_user_profiles"

    owner_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("misa_user_accounts.id", ondelete="RESTRICT"), primary_key=True)
    contact_email: Mapped[str | None] = mapped_column(String(320))
    contact_phone: Mapped[str | None] = mapped_column(String(40))
    profile_picture_file_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("misa_file_assets.id", ondelete="SET NULL"))
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now, onupdate=utc_now)


class ProviderConnection(Revision13Base):
    __tablename__ = "misa_provider_connections"
    __table_args__ = (
        CheckConstraint("status IN ('UNVERIFIED', 'VERIFIED', 'DISABLED')", name="ck_misa_provider_status"),
        Index("ix_misa_provider_connections_default", "is_default", "is_enabled"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    provider_name: Mapped[str] = mapped_column(String(100), nullable=False)
    display_name: Mapped[str] = mapped_column(String(160), nullable=False)
    model_name: Mapped[str] = mapped_column(String(160), nullable=False)
    base_url: Mapped[str | None] = mapped_column(String(1000))
    credential_ciphertext: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="UNVERIFIED")
    is_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_default: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_by_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("misa_user_accounts.id", ondelete="RESTRICT"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now, onupdate=utc_now)


class IntegrationConnection(Revision13Base):
    __tablename__ = "misa_integration_connections"
    __table_args__ = (
        CheckConstraint("status IN ('UNVERIFIED', 'VERIFIED', 'DISABLED')", name="ck_misa_integration_status"),
        Index("ix_misa_integration_type_default", "integration_type", "is_default", "is_enabled"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    integration_type: Mapped[str] = mapped_column(String(100), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    config: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    credential_ciphertext: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="UNVERIFIED")
    is_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_default: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    automatic_fallback: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_by_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("misa_user_accounts.id", ondelete="RESTRICT"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now, onupdate=utc_now)


class IntegrationConnectionTest(Revision13Base):
    __tablename__ = "misa_integration_connection_tests"
    __table_args__ = (
        CheckConstraint("connection_kind IN ('PROVIDER', 'INTEGRATION')", name="ck_misa_connection_test_kind"),
        CheckConstraint("outcome IN ('SIMULATED', 'UNAVAILABLE', 'SUCCEEDED', 'FAILED')", name="ck_misa_connection_test_outcome"),
        Index("ix_misa_connection_tests_target_time", "connection_kind", "connection_id", "tested_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    connection_kind: Mapped[str] = mapped_column(String(20), nullable=False)
    connection_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    outcome: Mapped[str] = mapped_column(String(20), nullable=False)
    is_simulated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    summary: Mapped[str] = mapped_column(String(500), nullable=False)
    tested_by_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("misa_user_accounts.id", ondelete="RESTRICT"), nullable=False)
    tested_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)


class ResearchAgentConfigurationVersion(Revision13Base):
    __tablename__ = "misa_research_agent_config_versions"
    __table_args__ = (
        UniqueConstraint("agent_name", "version", name="uq_misa_agent_config_version"),
        CheckConstraint("timeout_seconds BETWEEN 1 AND 300", name="ck_misa_agent_config_timeout"),
        CheckConstraint("max_retries BETWEEN 0 AND 5", name="ck_misa_agent_config_retries"),
        Index("ix_misa_agent_config_latest", "agent_name", "version"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    agent_name: Mapped[str] = mapped_column(String(100), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    timeout_seconds: Mapped[int] = mapped_column(Integer, nullable=False)
    max_retries: Mapped[int] = mapped_column(Integer, nullable=False)
    changed_by_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("misa_user_accounts.id", ondelete="RESTRICT"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)


class SystemState(Revision13Base):
    """Small unique-key registry for one-time bootstrap operations."""

    __tablename__ = "misa_system_state"

    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    value: Mapped[str] = mapped_column(String(500), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now, onupdate=utc_now)


class Notification(Revision13Base):
    __tablename__ = "misa_notifications"
    __table_args__ = (Index("ix_misa_notifications_owner_created", "owner_user_id", "created_at"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    owner_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("misa_user_accounts.id", ondelete="RESTRICT"), nullable=False)
    category: Mapped[str] = mapped_column(String(60), nullable=False)
    title: Mapped[str] = mapped_column(String(240), nullable=False)
    body: Mapped[str | None] = mapped_column(Text)
    related_entity_type: Mapped[str | None] = mapped_column(String(80))
    related_entity_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)
    read_at: Mapped[datetime | None] = mapped_column(UTCDateTime())


# Owner-scoped brand intelligence records.
from .brand_v16 import define as define_brand_tables
_brand_tables = define_brand_tables(Revision13Base.metadata)


class BrandProfile(Revision13Base):
    __table__ = _brand_tables[0]


class BrandJob(Revision13Base):
    __table__ = _brand_tables[1]


class BrandSource(Revision13Base):
    __table__ = _brand_tables[2]


class BrandEvidence(Revision13Base):
    __table__ = _brand_tables[3]


class BrandVersion(Revision13Base):
    __table__ = _brand_tables[4]


class BrandSet(Revision13Base):
    __table__ = _brand_tables[5]


class BrandIdea(Revision13Base):
    __table__ = _brand_tables[6]


from .geo_v17 import define as define_geo_tables
from .traffic_v18 import define as define_traffic_table
geo_runs, geo_results, geo_visits, geo_overrides, geo_predictions = define_geo_tables(Revision13Base.metadata)
geo_traffic = define_traffic_table(Revision13Base.metadata)

from .publications_v19 import define as define_publications
_publications=define_publications(Revision13Base.metadata)
class Publication(Revision13Base):
    __table__=_publications[0]
class PostObservation(Revision13Base):
    __table__=_publications[1]
class PostMedia(Revision13Base):
    __table__=_publications[2]
class PostRecord(Revision13Base):
    __table__=_publications[3]


from .security_v20 import define as define_security
_credentials, _sessions = define_security(Revision13Base.metadata)


class AccountCredential(Revision13Base):
    __table__ = _credentials


class AccountSession(Revision13Base):
    __table__ = _sessions


from .keys_v21 import define as define_keys


class CredentialSelection(Revision13Base):
    __table__ = define_keys(Revision13Base.metadata)
