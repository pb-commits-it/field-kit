"""session/v1: minting, validation, budgets and the cookie contract. Every refusal allocates nothing."""

import sqlite3
import threading
from pathlib import Path

import pytest
from fieldkit.session import (
    COOKIE,
    Budget,
    Refused,
    RegistryBusy,
    SessionAuthority,
    network_identity,
    token_hash,
)

ORIGIN = "https://field.example"
T = 1_800_000_000_000


@pytest.fixture
def auth(tmp_path: Path) -> SessionAuthority:
    a = SessionAuthority(
        tmp_path / "session" / "v1" / "registry.db",
        origin=ORIGIN,
        lifetime_s=600,
        budget=Budget(per_address=3, per_prefix=5, aggregate=8, window_s=60),
    )
    a.open()
    return a


def sessions(a: SessionAuthority) -> int:
    return a.active(0)


def test_mint_issues_a_hashed_session_and_a_strict_cookie(auth: SessionAuthority) -> None:
    m = auth.mint(origin=ORIGIN, address="203.0.113.7", presented=None, now_ms=T)
    assert m.created and m.token is not None and m.session_hash == token_hash(m.token)
    stored = auth.conn.execute("SELECT session_hash FROM session").fetchall()
    assert stored == [(m.session_hash,)]  # the token itself is never stored
    cookie = auth.cookie(m.token)
    assert cookie.startswith(f"{COOKIE}={m.token}; ")
    for part in ("Path=/", "Secure", "HttpOnly", "SameSite=Strict", "Max-Age=600"):
        assert part in cookie.split("; ")
    assert "Domain" not in cookie


def test_validation_never_creates_or_extends(auth: SessionAuthority) -> None:
    m = auth.mint(origin=ORIGIN, address="203.0.113.7", presented=None, now_ms=T)
    assert auth.validate(m.token, T + 1) == m.session_hash
    for bad in (None, "", "x" * 200, "not-a-token", "tök"):
        assert auth.validate(bad, T) is None
    assert auth.validate(m.token, m.expires_ms) is None  # expired exactly at the deadline
    assert sessions(auth) == 1
    expires = auth.conn.execute("SELECT expires_ms FROM session").fetchone()[0]
    assert expires == m.expires_ms  # no sliding renewal


def test_a_valid_cookie_is_reused_and_spends_no_budget(auth: SessionAuthority) -> None:
    m = auth.mint(origin=ORIGIN, address="203.0.113.7", presented=None, now_ms=T)
    for _ in range(10):
        again = auth.mint(origin=ORIGIN, address="203.0.113.7", presented=m.token, now_ms=T + 5)
        assert not again.created and again.session_hash == m.session_hash
    count = auth.conn.execute("SELECT count FROM issuance WHERE scope = 'address'").fetchone()[0]
    assert count == 1


@pytest.mark.parametrize(
    "origin", [None, "", "https://field.example/", "http://field.example", "https://evil.example"]
)
def test_wrong_origin_is_refused_before_anything_is_allocated(
    auth: SessionAuthority, origin: str | None
) -> None:
    with pytest.raises(Refused) as exc:
        auth.mint(origin=origin, address="203.0.113.7", presented=None, now_ms=T)
    assert exc.value.status == 403
    assert sessions(auth) == 0
    assert auth.conn.execute("SELECT COUNT(*) FROM issuance").fetchone()[0] == 0


def test_dropping_the_cookie_does_not_reset_the_address_budget(auth: SessionAuthority) -> None:
    for _ in range(3):
        auth.mint(origin=ORIGIN, address="203.0.113.7", presented=None, now_ms=T)
    with pytest.raises(Refused) as exc:
        auth.mint(origin=ORIGIN, address="203.0.113.7", presented=None, now_ms=T + 1)
    assert exc.value.status == 429 and exc.value.reason == "address_budget_spent"
    assert sessions(auth) == 3


def test_prefix_and_aggregate_budgets(auth: SessionAuthority) -> None:
    for i in range(5):
        auth.mint(origin=ORIGIN, address=f"198.51.100.{i}", presented=None, now_ms=T)
    with pytest.raises(Refused, match="prefix_budget_spent"):
        auth.mint(origin=ORIGIN, address="198.51.100.200", presented=None, now_ms=T)
    for i in range(3):
        auth.mint(origin=ORIGIN, address=f"192.0.2.{i}", presented=None, now_ms=T)
    with pytest.raises(Refused, match="aggregate_budget_spent"):
        auth.mint(origin=ORIGIN, address="2001:db8::1", presented=None, now_ms=T)
    # A new window starts the counts again.
    assert auth.mint(
        origin=ORIGIN, address="198.51.100.9", presented=None, now_ms=T + 60_000
    ).created


def test_ipv6_addresses_group_by_prefix_and_mapped_ipv4_counts_as_ipv4() -> None:
    a1, p1 = network_identity("2001:db8:0:1::5", ipv4_prefix=24, ipv6_prefix=56)
    a2, p2 = network_identity("2001:db8:0:2::9", ipv4_prefix=24, ipv6_prefix=56)
    assert p1 == p2 == "2001:db8::/56" and a1 != a2
    assert network_identity("::ffff:203.0.113.9", ipv4_prefix=24, ipv6_prefix=56) == (
        "203.0.113.9",
        "203.0.113.0/24",
    )
    with pytest.raises(Refused) as exc:
        network_identity("not an address", ipv4_prefix=24, ipv6_prefix=56)
    assert exc.value.status == 400


def test_no_raw_address_is_stored(auth: SessionAuthority) -> None:
    auth.mint(origin=ORIGIN, address="203.0.113.77", presented=None, now_ms=T)
    raw = auth.path.read_bytes()
    wal = Path(str(auth.path) + "-wal")
    if wal.exists():
        raw += wal.read_bytes()
    assert b"203.0.113.77" not in raw and b"203.0.113.0" not in raw


def test_sweep_removes_expired_sessions_and_old_windows(auth: SessionAuthority) -> None:
    m = auth.mint(origin=ORIGIN, address="203.0.113.7", presented=None, now_ms=T)
    assert auth.sweep(m.expires_ms) == 1
    assert sessions(auth) == 0
    assert auth.conn.execute("SELECT COUNT(*) FROM issuance").fetchone()[0] == 0


def test_registry_is_strict_wal_and_survives_reopen(auth: SessionAuthority, tmp_path: Path) -> None:
    m = auth.mint(origin=ORIGIN, address="203.0.113.7", presented=None, now_ms=T)
    auth.close()
    again = SessionAuthority(auth.path, origin=ORIGIN, lifetime_s=600, budget=auth.budget)
    again.open()
    assert again.validate(m.token, T + 1) == m.session_hash
    assert again.conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    tables = again.conn.execute("SELECT sql FROM sqlite_master WHERE type = 'table'").fetchall()
    assert tables and all(sql.rstrip().endswith("STRICT") for (sql,) in tables)
    with pytest.raises(sqlite3.IntegrityError):
        again.conn.execute("INSERT INTO session VALUES ('short', 1, 2)")


def test_bad_configuration_is_refused(tmp_path: Path) -> None:
    budget = Budget(per_address=1, per_prefix=1, aggregate=1, window_s=60)
    with pytest.raises(ValueError):
        SessionAuthority(
            tmp_path / "r.db", origin="https://x.example/", lifetime_s=60, budget=budget
        )
    with pytest.raises(ValueError):
        SessionAuthority(tmp_path / "r.db", origin="https://x.example", lifetime_s=0, budget=budget)
    with pytest.raises(ValueError):
        Budget(per_address=-1, per_prefix=1, aggregate=1, window_s=60)


def test_network_keys_are_stable_keyed_and_group_by_prefix(auth: SessionAuthority) -> None:
    a1, p1 = auth.network_keys("198.51.100.4")
    a2, p2 = auth.network_keys("198.51.100.200")
    assert a1 != a2 and p1 == p2 and len(a1) == 64
    assert auth.network_keys("198.51.100.4") == (a1, p1)
    assert "198.51.100" not in a1 + p1


def test_expiry_lookup_for_forwarded_metadata(auth: SessionAuthority) -> None:
    m = auth.mint(origin=ORIGIN, address="203.0.113.7", presented=None, now_ms=T)
    assert auth.expires_ms(m.session_hash) == m.expires_ms
    assert auth.expires_ms("0" * 64) is None


def test_session_lookup_returns_hash_and_expiry_together(auth: SessionAuthority) -> None:
    m = auth.mint(origin=ORIGIN, address="203.0.113.7", presented=None, now_ms=T)
    assert auth.session(m.token, T + 1) == (m.session_hash, m.expires_ms)
    assert auth.session(m.token, m.expires_ms) is None and auth.session(None, T) is None


def test_registry_paths_with_uri_characters(tmp_path: Path) -> None:
    a = SessionAuthority(
        tmp_path / "a?b#c%d" / "registry.db",
        origin=ORIGIN,
        lifetime_s=60,
        budget=Budget(per_address=1, per_prefix=1, aggregate=1, window_s=60),
    )
    a.open()
    assert (tmp_path / "a?b#c%d" / "registry.db").exists()
    a.close()


@pytest.mark.parametrize(
    "bad",
    [
        {"ipv4_prefix": -1},
        {"ipv4_prefix": 33},
        {"ipv6_prefix": -1},
        {"ipv6_prefix": 129},
        {"busy_timeout_ms": -1},
    ],
)
def test_prefix_lengths_and_busy_timeout_are_checked_when_built(
    tmp_path: Path, bad: dict[str, int]
) -> None:
    budget = Budget(per_address=1, per_prefix=1, aggregate=1, window_s=60)
    with pytest.raises(ValueError):
        SessionAuthority(tmp_path / "r.db", origin=ORIGIN, lifetime_s=60, budget=budget, **bad)
    edges = {"ipv4_prefix": 0, "ipv6_prefix": 128, "busy_timeout_ms": 0}
    SessionAuthority(tmp_path / "r.db", origin=ORIGIN, lifetime_s=60, budget=budget, **edges)


def test_an_authority_that_is_not_open_keys_nothing(auth: SessionAuthority, tmp_path: Path) -> None:
    fresh = SessionAuthority(
        tmp_path / "other.db", origin=ORIGIN, lifetime_s=60, budget=auth.budget
    )
    with pytest.raises(RuntimeError, match="not open"):
        fresh.network_keys("198.51.100.4")  # no key loaded: never an unkeyed hash
    auth.network_keys("198.51.100.4")
    auth.close()
    with pytest.raises(RuntimeError, match="not open"):
        auth.network_keys("198.51.100.4")


def test_a_failed_open_leaves_the_authority_closed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "registry.db"
    with sqlite3.connect(path) as other:  # a registry from some other schema version
        other.execute("CREATE TABLE meta (id INTEGER PRIMARY KEY, schema_version, network_key)")
        other.execute("INSERT INTO meta VALUES (1, 999, randomblob(32))")
    other.close()
    connections: list[sqlite3.Connection] = []
    connect = sqlite3.connect

    def kept(*args: object, **kwargs: object) -> sqlite3.Connection:
        connections.append(connect(*args, **kwargs))  # type: ignore[arg-type]
        return connections[-1]

    monkeypatch.setattr(sqlite3, "connect", kept)
    a = SessionAuthority(path, origin=ORIGIN, lifetime_s=60, budget=Budget(1, 1, 1, 60))
    with pytest.raises(RuntimeError, match="unexpected schema version"):
        a.open()
    with pytest.raises(RuntimeError, match="not open"):
        a.conn  # noqa: B018
    with pytest.raises(RuntimeError, match="not open"):
        a.network_keys("198.51.100.4")
    with pytest.raises(sqlite3.ProgrammingError):  # its connection was closed, not left open
        connections[0].execute("SELECT 1")


def test_close_waits_for_a_call_in_progress(auth: SessionAuthority) -> None:
    closed = threading.Event()
    closer = threading.Thread(target=lambda: (auth.close(), closed.set()))
    with auth._lock:  # what a call in progress on another thread holds
        closer.start()
        assert not closed.wait(0.2)
        assert auth.conn.execute("SELECT 1").fetchone() == (1,)
    closer.join(5)
    assert closed.is_set()


def test_a_locked_registry_is_busy_and_nothing_is_issued(tmp_path: Path) -> None:
    a = SessionAuthority(
        tmp_path / "registry.db",
        origin=ORIGIN,
        lifetime_s=60,
        budget=Budget(1, 1, 1, 60),
        busy_timeout_ms=50,
    )
    a.open()
    writer = sqlite3.connect(a.path, isolation_level=None)
    writer.execute("BEGIN IMMEDIATE")  # another connection holds the write lock
    with pytest.raises(RegistryBusy):
        a.mint(origin=ORIGIN, address="203.0.113.7", presented=None, now_ms=T)
    with pytest.raises(RegistryBusy):
        a.sweep(T)
    writer.execute("ROLLBACK")
    writer.close()
    assert sessions(a) == 0
    assert a.mint(origin=ORIGIN, address="203.0.113.7", presented=None, now_ms=T).created


def test_an_error_other_than_a_lock_is_not_reported_as_busy(auth: SessionAuthority) -> None:
    auth.conn.execute("PRAGMA query_only = ON")  # BEGIN IMMEDIATE now fails: SQLITE_READONLY
    with pytest.raises(sqlite3.OperationalError, match="readonly"):
        auth.mint(origin=ORIGIN, address="203.0.113.7", presented=None, now_ms=T)
    auth.conn.execute("PRAGMA query_only = OFF")
    assert sessions(auth) == 0
