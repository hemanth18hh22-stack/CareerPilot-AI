import hashlib
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import (
    CHAR,
    Boolean,
    DateTime,
    String,
    Uuid,
    create_engine,
    event,
    select,
)
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, configure_mappers
from sqlalchemy.pool import StaticPool
from sqlalchemy.schema import CreateIndex, CreateTable

import app.models  # noqa: F401
from app.database import Base
from app.models import AuthIdentity, AuthProvider, AuthSession, User


def _create_sqlite_session() -> tuple:
    """Create an isolated in-memory SQLite engine with foreign keys enabled."""
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def _enable_sqlite_fk(dbapi_conn, _connection_record) -> None:
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    return engine, Session(engine)


def _sha256_hex(raw_token: str) -> str:
    """Compute a 64-character lowercase SHA-256 hex digest for a raw token."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def test_auth_models_metadata_and_relationships() -> None:
    """Verify mapper registration, columns, types, FKs, defaults, and relationships."""
    configure_mappers()
    assert {"auth_identities", "auth_sessions"}.issubset(Base.metadata.tables.keys())

    id_tbl = AuthIdentity.__table__
    assert list(id_tbl.columns.keys()) == [
        "id",
        "user_id",
        "provider",
        "provider_subject",
        "password_hash",
        "is_primary",
        "last_login_at",
        "password_updated_at",
        "created_at",
        "updated_at",
    ]
    assert id_tbl.primary_key.name == "pk_auth_identities"
    assert isinstance(id_tbl.c.id.type, Uuid)
    assert isinstance(id_tbl.c.provider.type, String) and id_tbl.c.provider.type.length == 30
    assert isinstance(id_tbl.c.provider_subject.type, String) and id_tbl.c.provider_subject.type.length == 255
    assert isinstance(id_tbl.c.password_hash.type, String) and id_tbl.c.password_hash.type.length == 255
    assert id_tbl.c.password_hash.nullable is True
    assert isinstance(id_tbl.c.is_primary.type, Boolean) and id_tbl.c.is_primary.default.arg is True
    assert isinstance(id_tbl.c.created_at.type, DateTime) and id_tbl.c.created_at.type.timezone is True
    assert id_tbl.c.updated_at.onupdate is not None

    id_fks = {fk.parent.name: fk for fk in id_tbl.foreign_keys}
    assert id_fks["user_id"].target_fullname == "users.id"
    assert id_fks["user_id"].ondelete == "CASCADE"

    sess_tbl = AuthSession.__table__
    assert list(sess_tbl.columns.keys()) == [
        "id",
        "user_id",
        "identity_id",
        "token_hash",
        "user_agent",
        "ip_address",
        "expires_at",
        "last_seen_at",
        "revoked_at",
        "created_at",
    ]
    assert sess_tbl.primary_key.name == "pk_auth_sessions"
    assert isinstance(sess_tbl.c.token_hash.type, CHAR) and sess_tbl.c.token_hash.type.length == 64
    assert sess_tbl.c.user_agent.nullable is True and sess_tbl.c.user_agent.default is None
    assert sess_tbl.c.ip_address.nullable is True and sess_tbl.c.ip_address.default is None
    assert isinstance(sess_tbl.c.expires_at.type, DateTime) and sess_tbl.c.expires_at.type.timezone is True
    assert isinstance(sess_tbl.c.revoked_at.type, DateTime) and sess_tbl.c.revoked_at.type.timezone is True

    sess_fks = {fk.parent.name: fk for fk in sess_tbl.foreign_keys}
    assert sess_fks["user_id"].target_fullname == "users.id"
    assert sess_fks["user_id"].ondelete == "CASCADE"
    assert sess_fks["identity_id"].target_fullname == "auth_identities.id"
    assert sess_fks["identity_id"].ondelete == "SET NULL"

    # Bidirectional relationships
    assert User.auth_identities.property.back_populates == "user"
    assert "delete-orphan" in User.auth_identities.property.cascade
    assert User.auth_sessions.property.back_populates == "user"
    assert "delete-orphan" in User.auth_sessions.property.cascade
    assert AuthIdentity.sessions.property.back_populates == "identity"
    assert "delete" not in AuthIdentity.sessions.property.cascade


def test_auth_postgresql_ddl_and_alembic_discovery() -> None:
    """Verify PostgreSQL DDL compilation, constraints, partial index, and Alembic discovery."""
    pg_dialect = postgresql.dialect()
    id_ddl = str(CreateTable(AuthIdentity.__table__).compile(dialect=pg_dialect))
    sess_ddl = str(CreateTable(AuthSession.__table__).compile(dialect=pg_dialect))

    assert "id UUID DEFAULT gen_random_uuid() NOT NULL" in id_ddl
    assert "is_primary BOOLEAN DEFAULT true NOT NULL" in id_ddl
    assert "ON DELETE CASCADE" in id_ddl
    assert "uq_auth_identities_provider_subject" in id_ddl
    assert "uq_auth_identities_user_provider" in id_ddl
    for ck_name in (
        "ck_auth_identities_provider_valid",
        "ck_auth_identities_provider_subject_non_empty",
        "ck_auth_identities_password_hash_consistency",
    ):
        assert ck_name in id_ddl

    assert "token_hash CHAR(64) NOT NULL" in sess_ddl
    assert "uq_auth_sessions_token_hash" in sess_ddl
    assert "ON DELETE CASCADE" in sess_ddl
    assert "ON DELETE SET NULL" in sess_ddl
    for ck_name in (
        "ck_auth_sessions_token_hash_length",
        "ck_auth_sessions_expiry_after_creation",
        "ck_auth_sessions_revoked_order",
    ):
        assert ck_name in sess_ddl

    id_indexes = {
        ix.name: str(CreateIndex(ix).compile(dialect=pg_dialect))
        for ix in AuthIdentity.__table__.indexes
    }
    assert "ix_auth_identities_user_id" in id_indexes

    sess_indexes = {
        ix.name: str(CreateIndex(ix).compile(dialect=pg_dialect))
        for ix in AuthSession.__table__.indexes
    }
    assert "ix_auth_sessions_user_id_expires_at" in sess_indexes
    assert "ix_auth_sessions_identity_id" in sess_indexes
    assert (
        "CREATE INDEX ix_auth_sessions_active_user "
        "ON auth_sessions (user_id, expires_at) "
        "WHERE revoked_at IS NULL"
        == sess_indexes["ix_auth_sessions_active_user"]
    )

    env_py = (
        Path(__file__).resolve().parents[1] / "backend" / "migrations" / "env.py"
    ).read_text(encoding="utf-8")
    assert "import app.models" in env_py
    assert "target_metadata = Base.metadata" in env_py

    engine = create_engine("sqlite:///:memory:")
    try:
        with engine.connect() as conn:
            diff = compare_metadata(MigrationContext.configure(conn), Base.metadata)
        added_tables = {entry[1].name for entry in diff if entry[0] == "add_table"}
        assert {"auth_identities", "auth_sessions"}.issubset(added_tables)
    finally:
        engine.dispose()


def test_auth_session_identity_ownership_validation() -> None:
    """Verify AuthSession cannot link to an AuthIdentity belonging to another user."""
    engine, session = _create_sqlite_session()
    try:
        user_a = User(email="alice@example.com", full_name="Alice")
        user_b = User(email="bob@example.com", full_name="Bob")
        session.add_all([user_a, user_b])
        session.commit()

        id_alice = AuthIdentity(
            user=user_a,
            provider=AuthProvider.EMAIL_PASSWORD.value,
            provider_subject="alice@example.com",
            password_hash="$argon2id$v=19$m=65536,t=3,p=4$salt$hashA",
        )
        id_bob = AuthIdentity(
            user=user_b,
            provider=AuthProvider.EMAIL_PASSWORD.value,
            provider_subject="bob@example.com",
            password_hash="$argon2id$v=19$m=65536,t=3,p=4$salt$hashB",
        )
        session.add_all([id_alice, id_bob])
        session.commit()

        # Cross-user relationship link rejected before flush
        session.add(
            AuthSession(
                user=user_a,
                identity=id_bob,
                token_hash=_sha256_hex("raw-token-1"),
            )
        )
        with pytest.raises(ValueError, match="same user"):
            session.commit()
        session.rollback()

        # Cross-user FK link rejected before flush
        session.add(
            AuthSession(
                user_id=user_a.id,
                identity_id=id_bob.id,
                token_hash=_sha256_hex("raw-token-2"),
            )
        )
        with pytest.raises(ValueError, match="same user"):
            session.commit()
        session.rollback()

        # Matching user + identity succeeds
        valid_session = AuthSession(
            user=user_a,
            identity=id_alice,
            token_hash=_sha256_hex("raw-token-3"),
        )
        session.add(valid_session)
        session.commit()

        # Reassigning AuthIdentity to another user while session links to it fails
        id_alice.user = user_b
        with pytest.raises(ValueError, match="same user"):
            session.commit()
        session.rollback()
    finally:
        session.close()
        engine.dispose()


def test_auth_identity_uniqueness_and_password_consistency() -> None:
    """Verify duplicate provider constraints and provider/password_hash consistency."""
    engine, session = _create_sqlite_session()
    try:
        user_a = User(email="alice@example.com", full_name="Alice")
        user_b = User(email="bob@example.com", full_name="Bob")
        session.add_all([user_a, user_b])
        session.commit()

        # email_password without password_hash fails
        session.add(
            AuthIdentity(
                user=user_a,
                provider=AuthProvider.EMAIL_PASSWORD.value,
                provider_subject="alice@example.com",
                password_hash=None,
            )
        )
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()

        # google provider with password_hash fails
        session.add(
            AuthIdentity(
                user=user_a,
                provider=AuthProvider.GOOGLE.value,
                provider_subject="google-sub-123",
                password_hash="$argon2id$should-not-exist",
            )
        )
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()

        # Blank provider_subject fails
        session.add(
            AuthIdentity(
                user=user_a,
                provider=AuthProvider.GOOGLE.value,
                provider_subject="   ",
            )
        )
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()

        # Valid local + federated identity for same user succeeds
        local_id = AuthIdentity(
            user=user_a,
            provider=AuthProvider.EMAIL_PASSWORD.value,
            provider_subject="alice@example.com",
            password_hash="$argon2id$v=19$m=65536,t=3,p=4$salt$hash",
        )
        google_id = AuthIdentity(
            user=user_a,
            provider=AuthProvider.GOOGLE.value,
            provider_subject="google-sub-123",
            is_primary=False,
        )
        session.add_all([local_id, google_id])
        session.commit()

        # Duplicate (user_id, provider) fails
        session.add(
            AuthIdentity(
                user=user_a,
                provider=AuthProvider.GOOGLE.value,
                provider_subject="google-sub-999",
            )
        )
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()

        # Duplicate (provider, provider_subject) across users fails
        session.add(
            AuthIdentity(
                user=user_b,
                provider=AuthProvider.GOOGLE.value,
                provider_subject="google-sub-123",
            )
        )
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()
    finally:
        session.close()
        engine.dispose()


def test_auth_session_tokens_expiration_revocation_privacy_and_cascades() -> None:
    """Verify token hash checks, 7-day defaults, revocation, concurrency, privacy, and cascades."""
    engine, session = _create_sqlite_session()
    try:
        user = User(email="session.user@example.com", full_name="Session User")
        session.add(user)
        session.commit()

        identity = AuthIdentity(
            user=user,
            provider=AuthProvider.EMAIL_PASSWORD.value,
            provider_subject="session.user@example.com",
            password_hash="$argon2id$v=19$m=65536,t=3,p=4$salt$hash",
        )
        session.add(identity)
        session.commit()

        # Non-64 char token_hash rejected by DB CHECK constraint
        session.add(
            AuthSession(
                user=user,
                identity=identity,
                token_hash="raw-short-token",
            )
        )
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()

        # Non-hex 64-char token_hash rejected by ORM before_flush guard
        session.add(
            AuthSession(
                user=user,
                identity=identity,
                token_hash="z" * 64,
            )
        )
        with pytest.raises(ValueError, match="lowercase SHA-256 hex digest"):
            session.commit()
        session.rollback()

        # Expired session on creation fails CHECK constraint
        now = datetime.now(timezone.utc)
        session.add(
            AuthSession(
                user=user,
                identity=identity,
                token_hash=_sha256_hex("expired-token"),
                created_at=now,
                expires_at=now - timedelta(minutes=1),
            )
        )
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()

        # revoked_at earlier than created_at fails CHECK constraint
        session.add(
            AuthSession(
                user=user,
                identity=identity,
                token_hash=_sha256_hex("bad-revoked"),
                created_at=now,
                expires_at=now + timedelta(days=7),
                revoked_at=now - timedelta(seconds=10),
            )
        )
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()

        # Multiple concurrent sessions allowed; privacy fields stay NULL by default; 7-day expiry
        sess_laptop = AuthSession(
            user=user,
            identity=identity,
            token_hash=_sha256_hex("device-laptop"),
        )
        sess_mobile = AuthSession(
            user=user,
            identity=identity,
            token_hash=_sha256_hex("device-mobile"),
        )
        session.add_all([sess_laptop, sess_mobile])
        session.commit()

        assert sess_laptop.ip_address is None
        assert sess_laptop.user_agent is None
        assert sess_laptop.revoked_at is None
        delta = sess_laptop.expires_at - sess_laptop.created_at
        assert timedelta(days=6, hours=23, minutes=59) <= delta <= timedelta(days=7, minutes=1)

        # Duplicate token_hash rejected
        session.add(
            AuthSession(
                user=user,
                identity=identity,
                token_hash=_sha256_hex("device-laptop"),
            )
        )
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()

        # Single-session revocation succeeds while sibling session stays active
        sess_laptop.revoked_at = sess_laptop.created_at + timedelta(minutes=5)
        session.commit()
        assert sess_laptop.revoked_at is not None
        assert sess_mobile.revoked_at is None

        # Deleting AuthIdentity sets auth_sessions.identity_id = NULL without deleting sessions
        session.delete(identity)
        session.commit()
        session.expire_all()
        reloaded_mobile = session.get(AuthSession, sess_mobile.id)
        assert reloaded_mobile is not None
        assert reloaded_mobile.identity_id is None

        # Deleting User cascades to remaining auth_sessions and auth_identities
        session.delete(user)
        session.commit()
        assert session.scalars(select(AuthSession)).all() == []
        assert session.scalars(select(AuthIdentity)).all() == []
    finally:
        session.close()
        engine.dispose()
