"""Optional local host resource guard loaded from gitignored host-guard.local.toml.

When host-guard.local.toml is absent and no explicit config path is supplied, all host-specific
schedule, memory-floor, and pause-signal checks are disabled.
"""

from __future__ import annotations

import datetime as dt
import re
import tomllib
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

DEFAULT_LOCAL_CONFIG_NAME = "host-guard.local.toml"
_HHMM_RE = re.compile(r"^(\d{2}):(\d{2})\Z")


def _parse_hhmm(raw: str, *, field_name: str) -> dt.time:
    match = _HHMM_RE.fullmatch(raw.strip())
    if match is None:
        raise ValueError(
            f"invalid {field_name}={raw!r} (expected 24-hour HH:MM). "
            f"Fix: set {field_name} to a valid 24-hour time in host-guard.local.toml."
        )
    hour, minute = int(match.group(1)), int(match.group(2))
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        raise ValueError(
            f"out-of-range {field_name}={raw!r}. "
            f"Fix: use hour 00..23 and minute 00..59 in host-guard.local.toml."
        )
    return dt.time(hour, minute)


def read_linux_mem_available_bytes(meminfo_path: Path = Path("/proc/meminfo")) -> int | None:
    """Read MemAvailable from /proc/meminfo in bytes, or None on non-Linux hosts."""
    if not meminfo_path.is_file():
        return None
    for line in meminfo_path.read_text(encoding="utf-8").splitlines():
        if line.startswith("MemAvailable:"):
            parts = line.split()
            if len(parts) >= 2 and parts[1].isdigit():
                return int(parts[1]) * 1024
    return None


def _next_window_start_utc(
    local_dt: dt.datetime,
    *,
    tz: ZoneInfo,
    start: dt.time,
) -> dt.datetime:
    """Compute the exact UTC instant when the next local maintenance window begins (DST-safe)."""
    current_time = local_dt.timetz().replace(tzinfo=None)
    target_date = (
        local_dt.date() if current_time < start else local_dt.date() + dt.timedelta(days=1)
    )
    candidate = dt.datetime.combine(target_date, start, tzinfo=tz).replace(fold=0)
    candidate_utc = candidate.astimezone(dt.UTC)
    roundtrip_local = candidate_utc.astimezone(tz)
    if (
        roundtrip_local.date() == target_date
        and roundtrip_local.timetz().replace(tzinfo=None) == start
    ):
        return candidate_utc

    # Spring-forward transition where `start` falls inside a skipped local hour:
    # binary-search [candidate_utc - 3h, candidate_utc] for the transition instant.
    low = candidate_utc - dt.timedelta(hours=3)
    high = candidate_utc
    for _ in range(32):
        midpoint = low + (high - low) / 2
        mid_local = midpoint.astimezone(tz)
        mid_key = (mid_local.date(), mid_local.timetz().replace(tzinfo=None))
        if mid_key >= (target_date, start):
            high = midpoint
        else:
            low = midpoint
    return high


def is_in_maintenance_window(
    when: dt.datetime,
    *,
    tz: ZoneInfo,
    start: dt.time,
    end: dt.time,
    pre_window_margin_seconds: float = 0.0,
) -> bool:
    """Return True if `when` falls inside [start, end) in `tz` or within the pre-window margin."""
    if pre_window_margin_seconds < 0:
        raise ValueError("pre_window_margin_seconds must be non-negative")
    local_dt = when.astimezone(tz) if when.tzinfo is not None else when.replace(tzinfo=tz)
    current_time = local_dt.timetz().replace(tzinfo=None)
    if start < end:
        in_window = start <= current_time < end
    elif start > end:
        in_window = current_time >= start or current_time < end
    else:
        raise ValueError("maintenance_window start and end must differ when enabled")
    if in_window:
        return True
    if pre_window_margin_seconds > 0:
        when_utc = local_dt.astimezone(dt.UTC)
        next_start_utc = _next_window_start_utc(local_dt, tz=tz, start=start)
        remaining_s = (next_start_utc - when_utc).total_seconds()
        if remaining_s <= pre_window_margin_seconds:
            return True
    return False


@dataclass(frozen=True)
class HostGuardConfig:
    """Parsed host-guard configuration; disabled by default when host-guard.local.toml is absent."""

    enabled: bool = False
    disabled_reason: str | None = (
        f"{DEFAULT_LOCAL_CONFIG_NAME} not found; local host guards are disabled"
    )
    pause_signal_path: Path | None = None
    min_mem_available_bytes: int = 0
    require_meminfo: bool = False
    window_enabled: bool = False
    window_tz: ZoneInfo | None = None
    window_start: dt.time | None = None
    window_end: dt.time | None = None


def load_host_guard_config(
    path: Path | None = None,
    *,
    root: Path | None = None,
) -> HostGuardConfig:
    """Load host-guard.local.toml if present, or return a disabled HostGuardConfig when absent.

    If `path` is explicitly provided and missing, raises ValueError fail-closed.
    """
    base_dir = (root or Path.cwd()).resolve()
    if path is not None:
        target = path if path.is_absolute() else base_dir / path
        if not target.is_file():
            raise ValueError(
                f"host guard config not found: {target}. "
                "Fix: copy host-guard.example.toml to that path or omit --guard-config."
            )
    else:
        target = base_dir / DEFAULT_LOCAL_CONFIG_NAME
        if not target.is_file():
            return HostGuardConfig(
                enabled=False,
                disabled_reason=(
                    f"{DEFAULT_LOCAL_CONFIG_NAME} not found; "
                    "local host schedule and floor guards are disabled"
                ),
            )

    raw = tomllib.loads(target.read_text(encoding="utf-8"))
    allowed_top = {"guard", "maintenance_window"}
    unknown_top = set(raw) - allowed_top
    if unknown_top:
        raise ValueError(
            f"unknown section(s) in {target}: {sorted(unknown_top)}. "
            "Fix: keep only [guard] and [maintenance_window] per host-guard.example.toml."
        )

    guard_tbl = raw.get("guard", {})
    win_tbl = raw.get("maintenance_window", {})
    if not isinstance(guard_tbl, dict) or not isinstance(win_tbl, dict):
        raise ValueError(f"invalid table structure in {target}")

    unknown_guard = set(guard_tbl) - {
        "enabled",
        "pause_signal_file",
        "min_mem_available_mib",
        "require_meminfo",
    }
    if unknown_guard:
        raise ValueError(f"unknown [guard] key(s) in {target}: {sorted(unknown_guard)}")

    unknown_win = set(win_tbl) - {"enabled", "timezone", "start", "end"}
    if unknown_win:
        raise ValueError(f"unknown [maintenance_window] key(s) in {target}: {sorted(unknown_win)}")

    enabled = bool(guard_tbl.get("enabled", False))
    raw_pause = guard_tbl.get("pause_signal_file", "")
    if not isinstance(raw_pause, str):
        raise ValueError("guard.pause_signal_file must be a string")
    pause_path: Path | None = None
    if raw_pause.strip():
        candidate = Path(raw_pause.strip())
        pause_path = candidate if candidate.is_absolute() else (target.parent / candidate)

    raw_mem = guard_tbl.get("min_mem_available_mib", 0)
    if isinstance(raw_mem, bool) or not isinstance(raw_mem, int) or raw_mem < 0:
        raise ValueError("guard.min_mem_available_mib must be a non-negative integer")
    require_meminfo = bool(guard_tbl.get("require_meminfo", False))

    win_enabled = bool(win_tbl.get("enabled", False))
    win_tz: ZoneInfo | None = None
    win_start: dt.time | None = None
    win_end: dt.time | None = None
    if enabled and win_enabled:
        tz_raw = win_tbl.get("timezone", "")
        start_raw = win_tbl.get("start", "")
        end_raw = win_tbl.get("end", "")
        if (
            not isinstance(tz_raw, str)
            or not tz_raw.strip()
            or not isinstance(start_raw, str)
            or not isinstance(end_raw, str)
        ):
            raise ValueError(
                "maintenance_window requires non-empty timezone, start, and end when enabled. "
                "Fix: populate [maintenance_window] in host-guard.local.toml."
            )
        try:
            win_tz = ZoneInfo(tz_raw.strip())
        except ZoneInfoNotFoundError as exc:
            raise ValueError(
                f"unknown IANA timezone {tz_raw!r} in {target}. "
                "Fix: use a valid Area/Location timezone name."
            ) from exc
        win_start = _parse_hhmm(start_raw, field_name="maintenance_window.start")
        win_end = _parse_hhmm(end_raw, field_name="maintenance_window.end")
        if win_start == win_end:
            raise ValueError("maintenance_window.start and end must differ when enabled")

    return HostGuardConfig(
        enabled=enabled,
        disabled_reason=(
            None
            if enabled
            else f"{target.name} has guard.enabled = false; local host guards are disabled"
        ),
        pause_signal_path=pause_path if enabled else None,
        min_mem_available_bytes=raw_mem * 1024 * 1024 if enabled else 0,
        require_meminfo=require_meminfo if enabled else False,
        window_enabled=bool(enabled and win_enabled),
        window_tz=win_tz,
        window_start=win_start,
        window_end=win_end,
    )


@dataclass(frozen=True)
class HostGuard:
    """Boundary and mid-item host resource guard; no-op when disabled."""

    config: HostGuardConfig = HostGuardConfig()
    now_fn: Callable[[], dt.datetime] = lambda: dt.datetime.now(tz=dt.UTC)
    mem_available_fn: Callable[[], int | None] = lambda: read_linux_mem_available_bytes()
    pre_window_margin_seconds: float = 0.0

    @classmethod
    def from_config(
        cls,
        config: HostGuardConfig,
        *,
        now_fn: Callable[[], dt.datetime] | None = None,
        mem_available_fn: Callable[[], int | None] | None = None,
        pre_window_margin_seconds: float = 0.0,
    ) -> HostGuard:
        default_tz = config.window_tz or dt.UTC
        return cls(
            config=config,
            now_fn=now_fn or (lambda: dt.datetime.now(tz=default_tz)),
            mem_available_fn=mem_available_fn or (lambda: read_linux_mem_available_bytes()),
            pre_window_margin_seconds=pre_window_margin_seconds,
        )

    def _check(self, *, margin_seconds: float) -> str | None:
        if not self.config.enabled:
            return None

        if self.config.pause_signal_path is not None and self.config.pause_signal_path.exists():
            return "pause_signal"

        if (
            self.config.window_enabled
            and self.config.window_tz is not None
            and self.config.window_start is not None
            and self.config.window_end is not None
            and is_in_maintenance_window(
                self.now_fn(),
                tz=self.config.window_tz,
                start=self.config.window_start,
                end=self.config.window_end,
                pre_window_margin_seconds=margin_seconds,
            )
        ):
            return "maintenance_window"

        if self.config.min_mem_available_bytes > 0:
            available = self.mem_available_fn()
            if available is None:
                if self.config.require_meminfo:
                    return "meminfo_unavailable"
            elif available < self.config.min_mem_available_bytes:
                return "low_memory"

        return None

    def status_message(self) -> str:
        """Human-readable guard state; explains clearly when disabled."""
        if not self.config.enabled:
            return (
                self.config.disabled_reason
                or f"{DEFAULT_LOCAL_CONFIG_NAME} not active; local host guards are disabled"
            )
        return "local host guards enabled"

    def check_boundary(self) -> str | None:
        """Check before starting a new work item (includes pre-window margin)."""
        return self._check(margin_seconds=self.pre_window_margin_seconds)

    def check_mid_item(self) -> str | None:
        """Check between steps of an in-progress item (margin=0)."""
        return self._check(margin_seconds=0.0)
