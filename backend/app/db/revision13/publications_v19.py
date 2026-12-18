"""Additive owner-scoped publishing records."""
import uuid
import sqlalchemy as sa
from .base import UTCDateTime, utc_now


def define(metadata):
    def col(name, t, **kwargs): return sa.Column(name, t, nullable=False, **kwargs)

    def table(name, *columns):
        return sa.Table("misa_brand_"+name, metadata,
                        col("id", sa.Uuid, primary_key=True, default=uuid.uuid4),
                        col("owner_user_id", sa.Uuid), col("company_context_id", sa.Uuid),
                        col("created_at", UTCDateTime, default=utc_now),
                        sa.ForeignKeyConstraint(["owner_user_id", "company_context_id"], [
                            "misa_company_contexts.owner_user_id", "misa_company_contexts.id"]),
                        sa.UniqueConstraint("owner_user_id", "company_context_id", "id"),
                        *columns)

    def link():
        return [col("post_id", sa.Uuid), sa.ForeignKeyConstraint(["owner_user_id", "company_context_id", "post_id"], ["misa_brand_publications."+x for x in ("owner_user_id", "company_context_id", "id")])]

    def distinct(*keys): return sa.UniqueConstraint("owner_user_id",
                                                    "company_context_id", *keys, name="misa_uq_pub_"+"_".join(keys))
    posts = table("publications", col("identity_hash", sa.String(64)), sa.Column("url_hash", sa.String(64)),
                  col("platform", sa.String(16)), col("account",
                                                      sa.Unicode(150)), col("format", sa.String(32)),
                  col("published_at", UTCDateTime), col("details",
                                                        sa.JSON), col("history", sa.JSON, default=list),
                  col("revision", sa.Integer, default=1), col(
                      "archived", sa.Boolean, default=False),
                  sa.Column("batch", sa.Uuid), distinct("identity_hash"),
                  sa.Index("ix_publication_date", "owner_user_id",
                           "company_context_id", "published_at", "id"),
                  sa.Index("ix_publication_url", "owner_user_id", "company_context_id", "url_hash", unique=True,
                           postgresql_where=sa.text("url_hash IS NOT NULL"), sqlite_where=sa.text("url_hash IS NOT NULL"), mssql_where=sa.text("url_hash IS NOT NULL")))
    metrics = table("observations", *link(), col("observed_at", UTCDateTime), col("values_json", sa.JSON),
                    col("scope", sa.String(12)), col(
                        "source", sa.Unicode(120)), sa.Column("batch", sa.Uuid),
                    col("reversed", sa.Boolean, default=False), sa.Index("ix_publication_age", "post_id", "observed_at"))
    media = table("post_media", *link(), col("file_asset_id", sa.Uuid), col("content_sha256", sa.String(64)), col("kind", sa.String(15)),
                  col("position", sa.Integer), col("metadata_json", sa.JSON), distinct("post_id", "position"), distinct("post_id", "content_sha256"))
    records = table("post_records", col("kind", sa.String(32)), col(
        "key", sa.String(80)), col("data", sa.JSON), distinct("kind", "key"))
    return [posts, metrics, media, records]
