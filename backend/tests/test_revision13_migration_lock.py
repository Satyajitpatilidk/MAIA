"""Unit-level lock protocol coverage; live exclusion is tested in the DB suite."""

from __future__ import annotations

from contextlib import contextmanager
import threading

import pytest

from app.db.revision13.migration_lock import MigrationLockError, migration_lock


class _Result:
    def __init__(self, value):
        self.value = value

    def scalar(self):
        return self.value


class _LockState:
    def __init__(self):
        self.owner = None
        self.lock = threading.Lock()


class _FakeConnection:
    def __init__(self, dialect: str, state: _LockState):
        self.dialect = type("Dialect", (), {"name": dialect})()
        self.engine = type("Engine", (), {"url": type("URL", (), {"database": "marketing_intelligence_test"})()})()
        self.state = state
        self.identity = object()
        self.invalidated = False
        self.fail_next_rollback = False

    def execute(self, statement, parameters=None):
        if self.invalidated:
            raise RuntimeError("connection is gone")
        sql = str(statement)
        if "GET_LOCK" in sql or "sp_getapplock" in sql:
            with self.state.lock:
                if self.state.owner is None:
                    self.state.owner = self.identity
                    return _Result(0 if self.dialect.name == "mssql" else 1)
                return _Result(-1 if self.dialect.name == "mssql" else 0)
        if "RELEASE_LOCK" in sql or "sp_releaseapplock" in sql:
            with self.state.lock:
                released = self.state.owner is self.identity
                if released:
                    self.state.owner = None
                if self.dialect.name == "mssql":
                    return _Result(0 if released else -999)
                return _Result(int(released))
        raise AssertionError(f"Unexpected lock statement for {self.dialect.name}")

    def rollback(self):
        if self.fail_next_rollback:
            self.fail_next_rollback = False
            raise RuntimeError("rollback failed")

    def invalidate(self):
        self.invalidated = True
        with self.state.lock:
            if self.state.owner is self.identity:
                self.state.owner = None


@pytest.mark.parametrize("dialect", ["mysql", "mssql"])
def test_lock_acquire_exclusion_release_and_failure_cleanup(dialect):
    state = _LockState()
    holder, contender = _FakeConnection(dialect, state), _FakeConnection(dialect, state)
    with migration_lock(holder, timeout_seconds=0):
        with pytest.raises(MigrationLockError):
            with migration_lock(contender, timeout_seconds=0):
                pass
    assert state.owner is None
    with pytest.raises(RuntimeError, match="migration operation failed"):
        with migration_lock(holder, timeout_seconds=0):
            raise RuntimeError("migration operation failed")
    with migration_lock(contender, timeout_seconds=0):
        assert state.owner is contender.identity
    assert state.owner is None


@pytest.mark.parametrize("dialect", ["mysql", "mssql"])
def test_connection_loss_releases_stale_database_lock(dialect):
    state = _LockState()
    stale, recovered = _FakeConnection(dialect, state), _FakeConnection(dialect, state)
    with pytest.raises(MigrationLockError):
        with migration_lock(stale, timeout_seconds=0):
            stale.invalidate()
    assert state.owner is None
    with migration_lock(recovered, timeout_seconds=0):
        assert state.owner is recovered.identity


@pytest.mark.parametrize("dialect", ["mysql", "mssql"])
def test_acquisition_cleanup_releases_lock_when_transaction_cleanup_fails(dialect):
    state = _LockState()
    connection, contender = _FakeConnection(dialect, state), _FakeConnection(dialect, state)
    connection.fail_next_rollback = True
    with pytest.raises(RuntimeError, match="rollback failed"):
        with migration_lock(connection, timeout_seconds=0):
            pass
    assert state.owner is None
    with migration_lock(contender, timeout_seconds=0):
        assert state.owner is contender.identity
