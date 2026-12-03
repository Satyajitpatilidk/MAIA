"""The database doctor reports structure without changing it."""

from sqlalchemy import create_engine, inspect, text

from app.db.doctor import inspect_database


def test_doctor_reports_legacy_unrelated_and_prefixed_schema_without_mutation(tmp_path) -> None:
    path = tmp_path / "doctor.sqlite3"
    engine = create_engine(f"sqlite:///{path}")
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE misa_accounts (id INTEGER PRIMARY KEY, login_id TEXT NOT NULL UNIQUE)"))
        connection.execute(text("CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL)"))
        connection.execute(text("INSERT INTO alembic_version VALUES ('legacy_0003')"))
        connection.execute(text("CREATE TABLE organizations (id INTEGER PRIMARY KEY, name TEXT NOT NULL)"))
        connection.execute(text("CREATE TABLE customer_notes (id INTEGER PRIMARY KEY, note TEXT)"))

    report = inspect_database(
        engine,
        table_prefix="misa_",
        version_table="alembic_version",
        expected_tables={"misa_accounts", "misa_user_accounts"},
    )

    assert report["connected"] is True
    assert report["migration_revisions"] == ["legacy_0003"]
    assert report["application_tables"] == ["misa_accounts"]
    assert report["legacy_schema_conflicts"] == ["organizations"]
    assert report["unrelated_tables"] == ["customer_notes", "organizations"]
    assert report["missing_expected_tables"] == ["misa_user_accounts"]
    assert report["tables"]["misa_accounts"]["columns"][1]["name"] == "login_id"
    assert report["tables"]["misa_accounts"]["unique_constraints"]
    assert report["mutated_database"] is False

    inspector = inspect(engine)
    assert set(inspector.get_table_names()) == {
        "misa_accounts",
        "alembic_version",
        "organizations",
        "customer_notes",
    }
    engine.dispose()
