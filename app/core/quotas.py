"""Centralized Per-User Spend (USD) & Token Quota Engine for VoiceRag.

Evaluates recurring UTC calendar budgets ('daily', 'weekly', 'monthly') and
one-time prepaid credit balances ('lifetime') against real-time telemetry in
app.db (api_usage_records) and policy configuration in voicerag_auth.db (user_quotas).
"""

import asyncio
import logging
import time
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple
from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.auth.audit import record_audit_event
from app.auth.database import auth_db_session
from app.auth.models import User, UserQuota
from app.config import settings
from app.core.database import get_db_connection

logger = logging.getLogger("quotas")

QUOTA_CACHE_TTL_SECONDS = 2.0
_quota_cache: Dict[str, Tuple[float, Dict[str, Any]]] = {}
_audit_debounce: Dict[Tuple[str, str], float] = {}
_AUDIT_DEBOUNCE_SECONDS = 60.0

# Per-user in-flight text/offline stream counter (in-process guard)
_active_text_streams: Dict[str, int] = {}
_active_text_lock = asyncio.Lock()


def ensure_utc(dt: Optional[Any]) -> Optional[datetime]:
    """Normalize datetime or ISO/SQLite timestamp string to timezone-aware UTC datetime."""
    if dt is None:
        return None
    if isinstance(dt, datetime):
        if dt.tzinfo is None:
            return dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    if isinstance(dt, str):
        return parse_timestamp_utc(dt)
    return None


def parse_timestamp_utc(raw: Optional[str]) -> Optional[datetime]:
    """Parse SQLite timestamps ('YYYY-MM-DD HH:MM:SS(.ffffff)', '...T...Z', '+00:00') into UTC datetime."""
    if not raw or not isinstance(raw, str):
        return None
    s = raw.strip()
    if not s:
        return None
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    elif " " in s and "T" not in s:
        # Handle SQLite 'YYYY-MM-DD HH:MM:SS' without breaking timezone offsets
        s = s.replace(" ", "T", 1)
    try:
        dt = datetime.fromisoformat(s)
    except ValueError:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def invalidate_quota_cache(user_id: Optional[str] = None) -> None:
    """Immediately evict one user's or all users' cached quota evaluations."""
    if user_id:
        _quota_cache.pop(user_id, None)
    else:
        _quota_cache.clear()


def _parse_optional_float(val: Any) -> Optional[float]:
    if val is None:
        return None
    if isinstance(val, (int, float)):
        v = float(val)
        return v if v >= 0 else None
    s = str(val).strip().lower()
    if not s or s in ("none", "null", "unlimited"):
        return None
    try:
        v = float(s)
        return v if v >= 0 else None
    except ValueError:
        return None


def _parse_optional_int(val: Any) -> Optional[int]:
    if val is None:
        return None
    if isinstance(val, int) and not isinstance(val, bool):
        return val if val >= 0 else None
    s = str(val).strip().lower()
    if not s or s in ("none", "null", "unlimited"):
        return None
    try:
        v = int(float(s))
        return v if v >= 0 else None
    except ValueError:
        return None


def get_default_quota_config_from_settings() -> Dict[str, Any]:
    """Build normalized initial quota dictionary from global DEFAULT_QUOTA_* settings."""
    mode = str(getattr(settings, "DEFAULT_QUOTA_MODE", "monthly") or "monthly").strip().lower()
    if mode not in ("daily", "weekly", "monthly", "lifetime"):
        mode = "monthly"
    enf = str(getattr(settings, "DEFAULT_QUOTA_ENFORCEMENT", "hard_block") or "hard_block").strip().lower()
    if enf not in ("hard_block", "soft_warn"):
        enf = "hard_block"
    try:
        warn_pct = max(1, min(99, int(getattr(settings, "DEFAULT_QUOTA_WARNING_PCT", 80) or 80)))
    except (TypeError, ValueError):
        warn_pct = 80
    return {
        "quota_mode": mode,
        "max_spend_usd": _parse_optional_float(getattr(settings, "DEFAULT_QUOTA_MAX_SPEND_USD", "")),
        "max_tokens": _parse_optional_int(getattr(settings, "DEFAULT_QUOTA_MAX_TOKENS", "")),
        "enforcement_mode": enf,
        "warning_threshold_pct": warn_pct,
        "count_local_tokens": bool(getattr(settings, "DEFAULT_QUOTA_COUNT_LOCAL_TOKENS", False)),
        "is_paused": False,
    }


def get_period_key_and_bounds(
    quota_mode: str,
    now: Optional[datetime] = None,
    period_reset_at: Optional[Any] = None,
) -> Tuple[str, Optional[datetime], Optional[datetime]]:
    """Return (period_key, effective_window_start_utc, calendar_window_end_utc)."""
    now_utc = ensure_utc(now) or datetime.now(timezone.utc)
    mode = (quota_mode or "monthly").strip().lower()

    cal_start: Optional[datetime] = None
    cal_end: Optional[datetime] = None

    if mode == "daily":
        period_key = now_utc.strftime("%Y-%m-%d")
        cal_start = datetime(now_utc.year, now_utc.month, now_utc.day, tzinfo=timezone.utc)
        cal_end = cal_start + timedelta(days=1)
    elif mode == "weekly":
        iso = now_utc.isocalendar()
        period_key = f"{iso.year}-W{iso.week:02d}"
        day_start = datetime(now_utc.year, now_utc.month, now_utc.day, tzinfo=timezone.utc)
        cal_start = day_start - timedelta(days=now_utc.weekday())
        cal_end = cal_start + timedelta(days=7)
    elif mode == "lifetime":
        period_key = "lifetime"
        cal_start = None
        cal_end = None
    else:
        period_key = now_utc.strftime("%Y-%m")
        cal_start = datetime(now_utc.year, now_utc.month, 1, tzinfo=timezone.utc)
        if now_utc.month == 12:
            cal_end = datetime(now_utc.year + 1, 1, 1, tzinfo=timezone.utc)
        else:
            cal_end = datetime(now_utc.year, now_utc.month + 1, 1, tzinfo=timezone.utc)

    reset_dt = ensure_utc(period_reset_at)
    if cal_start is not None and reset_dt is not None:
        eff_start: Optional[datetime] = max(cal_start, reset_dt)
    else:
        eff_start = reset_dt or cal_start

    return period_key, eff_start, cal_end


async def _query_usage_in_window(
    user_id: str,
    since_dt: Optional[datetime],
    count_local_tokens: bool,
) -> Tuple[float, int]:
    """Query user's spend (USD) and tokens in app.db >= since_dt cleanly across timestamp formats."""
    db, lock = await get_db_connection()
    params: List[Any] = [user_id]
    date_floor_clause = ""
    if since_dt is not None:
        # Use YYYY-MM-DD floor so idx_api_usage_user_ts range scan works regardless of ' ' vs 'T' separator
        date_floor_clause = " AND timestamp >= ?"
        params.append(since_dt.strftime("%Y-%m-%d"))

    async with lock:
        async with db.execute(
            f"""
            SELECT timestamp, cost_usd, input_tokens, output_tokens, thinking_tokens,
                   audio_input_tokens, audio_output_tokens, pricing_status, status
            FROM api_usage_records
            WHERE user_id = ?{date_floor_clause}
            """,
            params,
        ) as cursor:
            rows = await cursor.fetchall()

    total_usd = 0.0
    total_tokens = 0
    for row in rows:
        row_status = str(row["status"] or "").lower()
        if row_status == "quota_blocked":
            continue
        if since_dt is not None:
            row_ts = parse_timestamp_utc(row["timestamp"])
            if row_ts is not None and row_ts < since_dt:
                continue

        total_usd += float(row["cost_usd"] or 0.0)
        is_local_free = str(row["pricing_status"] or "").lower() == "local_free"
        if count_local_tokens or not is_local_free:
            total_tokens += (
                int(row["input_tokens"] or 0)
                + int(row["output_tokens"] or 0)
                + int(row["thinking_tokens"] or 0)
                + int(row["audio_input_tokens"] or 0)
                + int(row["audio_output_tokens"] or 0)
            )

    return round(total_usd, 6), int(total_tokens)


def _compute_evaluation_dict(
    *,
    user_id: str,
    quota_row: Optional[UserQuota],
    used_spend_usd: float,
    used_tokens: int,
    now_utc: datetime,
) -> Dict[str, Any]:
    if quota_row is None:
        period_key, eff_start, cal_end = get_period_key_and_bounds("monthly", now=now_utc, period_reset_at=None)
        return {
            "user_id": user_id,
            "has_quota_row": False,
            "quota_mode": "monthly",
            "period_key": period_key,
            "period_start": eff_start.isoformat() if eff_start else None,
            "period_end": cal_end.isoformat() if cal_end else None,
            "max_spend_usd": None,
            "bonus_spend_usd": 0.0,
            "effective_max_spend_usd": None,
            "used_spend_usd": round(used_spend_usd, 6),
            "remaining_spend_usd": None,
            "spend_pct": None,
            "max_tokens": None,
            "bonus_tokens": 0,
            "effective_max_tokens": None,
            "used_tokens": int(used_tokens),
            "remaining_tokens": None,
            "tokens_pct": None,
            "enforcement_mode": "hard_block",
            "warning_threshold_pct": 80,
            "count_local_tokens": False,
            "period_reset_at": None,
            "is_paused": False,
            "status": "unlimited",
            "allowed": True,
            "reason": None,
            "bonus_cleared": False,
        }

    reset_dt = ensure_utc(quota_row.period_reset_at)
    period_key, eff_start, cal_end = get_period_key_and_bounds(
        quota_row.quota_mode,
        now=now_utc,
        period_reset_at=reset_dt,
    )

    bonus_applies = (quota_row.bonus_period_key == period_key) if quota_row.bonus_period_key else False
    active_bonus_usd = round(max(0.0, float(quota_row.bonus_spend_usd or 0.0)), 6) if bonus_applies else 0.0
    active_bonus_tok = max(0, int(quota_row.bonus_tokens or 0)) if bonus_applies else 0

    base_usd = float(quota_row.max_spend_usd) if quota_row.max_spend_usd is not None else None
    eff_max_usd = round(max(0.0, base_usd) + active_bonus_usd, 6) if base_usd is not None else None

    base_tok = int(quota_row.max_tokens) if quota_row.max_tokens is not None else None
    eff_max_tok = (max(0, base_tok) + active_bonus_tok) if base_tok is not None else None

    rem_usd: Optional[float] = None
    spend_pct: Optional[float] = None
    usd_exceeded = False
    usd_warning = False
    warn_pct = max(1, min(99, int(quota_row.warning_threshold_pct or 80)))

    if eff_max_usd is not None:
        rem_usd = round(max(0.0, eff_max_usd - used_spend_usd), 6)
        if eff_max_usd <= 0.0:
            spend_pct = 100.0 if used_spend_usd > 0 else 100.0
            usd_exceeded = True
        else:
            spend_pct = round((used_spend_usd / eff_max_usd) * 100.0, 2)
            usd_exceeded = used_spend_usd >= eff_max_usd
            usd_warning = spend_pct >= warn_pct

    rem_tok: Optional[int] = None
    tokens_pct: Optional[float] = None
    tok_exceeded = False
    tok_warning = False

    if eff_max_tok is not None:
        rem_tok = max(0, eff_max_tok - used_tokens)
        if eff_max_tok <= 0:
            tokens_pct = 100.0
            tok_exceeded = True
        else:
            tokens_pct = round((used_tokens / eff_max_tok) * 100.0, 2)
            tok_exceeded = used_tokens >= eff_max_tok
            tok_warning = tokens_pct >= warn_pct

    any_exceeded = usd_exceeded or tok_exceeded
    any_warning = usd_warning or tok_warning
    is_unlimited = eff_max_usd is None and eff_max_tok is None

    if quota_row.is_paused:
        q_status = "paused"
        allowed = False
        reason = "Your account usage has been paused by an administrator."
    elif any_exceeded:
        if quota_row.enforcement_mode == "soft_warn":
            q_status = "exceeded_soft"
            allowed = True
            reason = "Usage quota exceeded (soft warning active)."
        else:
            q_status = "blocked"
            allowed = False
            if usd_exceeded and tok_exceeded:
                reason = "Spend and token quota limits have been reached for this period."
            elif usd_exceeded:
                reason = "Spend quota limit reached for this period."
            else:
                reason = "Token quota limit reached for this period."
    elif is_unlimited:
        q_status = "unlimited"
        allowed = True
        reason = None
    elif any_warning:
        q_status = "warning"
        allowed = True
        reason = f"Approaching usage quota ({max(spend_pct or 0.0, tokens_pct or 0.0):.0f}% used)."
    else:
        q_status = "ok"
        allowed = True
        reason = None

    return {
        "user_id": user_id,
        "has_quota_row": True,
        "quota_mode": quota_row.quota_mode,
        "period_key": period_key,
        "period_start": eff_start.isoformat() if eff_start else None,
        "period_end": cal_end.isoformat() if cal_end else None,
        "max_spend_usd": base_usd,
        "bonus_spend_usd": active_bonus_usd,
        "effective_max_spend_usd": eff_max_usd,
        "used_spend_usd": round(used_spend_usd, 6),
        "remaining_spend_usd": rem_usd,
        "spend_pct": spend_pct,
        "max_tokens": base_tok,
        "bonus_tokens": active_bonus_tok,
        "effective_max_tokens": eff_max_tok,
        "used_tokens": int(used_tokens),
        "remaining_tokens": rem_tok,
        "tokens_pct": tokens_pct,
        "enforcement_mode": quota_row.enforcement_mode,
        "warning_threshold_pct": warn_pct,
        "count_local_tokens": bool(quota_row.count_local_tokens),
        "period_reset_at": reset_dt.isoformat() if reset_dt else None,
        "is_paused": bool(quota_row.is_paused),
        "status": q_status,
        "allowed": allowed,
        "reason": reason,
        "bonus_cleared": False,
    }


async def evaluate_user_quota(
    user_id: str,
    *,
    fresh: bool = False,
    now: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Evaluate a user's current Spend & Token quota against api_usage_records."""
    if not user_id:
        return _compute_evaluation_dict(
            user_id="",
            quota_row=None,
            used_spend_usd=0.0,
            used_tokens=0,
            now_utc=ensure_utc(now) or datetime.now(timezone.utc),
        )

    now_ts = time.monotonic()
    if not fresh and now is None:
        cached = _quota_cache.get(user_id)
        if cached is not None and (now_ts - cached[0]) < QUOTA_CACHE_TTL_SECONDS:
            return dict(cached[1])

    with auth_db_session() as db:
        quota_row = db.get(UserQuota, user_id)
        if quota_row is not None:
            db.expunge(quota_row)

    now_utc = ensure_utc(now) or datetime.now(timezone.utc)
    if quota_row is None:
        _, eff_start, _ = get_period_key_and_bounds("monthly", now=now_utc, period_reset_at=None)
        count_local = False
    else:
        _, eff_start, _ = get_period_key_and_bounds(
            quota_row.quota_mode,
            now=now_utc,
            period_reset_at=quota_row.period_reset_at,
        )
        count_local = bool(quota_row.count_local_tokens)

    used_usd, used_tok = await _query_usage_in_window(user_id, eff_start, count_local)
    result = _compute_evaluation_dict(
        user_id=user_id,
        quota_row=quota_row,
        used_spend_usd=used_usd,
        used_tokens=used_tok,
        now_utc=now_utc,
    )
    if now is None:
        _quota_cache[user_id] = (time.monotonic(), dict(result))
    return result


async def evaluate_all_users_quotas(user_ids: List[str], *, now: Optional[datetime] = None) -> Dict[str, Dict[str, Any]]:
    """Batch-evaluate quotas for admin listings and analytics without N+1 auth DB sessions."""
    now_utc = ensure_utc(now) or datetime.now(timezone.utc)
    if not user_ids:
        return {}

    with auth_db_session() as db:
        rows = db.query(UserQuota).filter(UserQuota.user_id.in_(user_ids)).all()
        row_map: Dict[str, UserQuota] = {}
        for r in rows:
            db.expunge(r)
            row_map[r.user_id] = r

    async def _eval_one(uid: str) -> Tuple[str, Dict[str, Any]]:
        qr = row_map.get(uid)
        if qr is None:
            _, eff_start, _ = get_period_key_and_bounds("monthly", now=now_utc, period_reset_at=None)
            count_local = False
        else:
            _, eff_start, _ = get_period_key_and_bounds(qr.quota_mode, now=now_utc, period_reset_at=qr.period_reset_at)
            count_local = bool(qr.count_local_tokens)
        used_usd, used_tok = await _query_usage_in_window(uid, eff_start, count_local)
        return uid, _compute_evaluation_dict(
            user_id=uid,
            quota_row=qr,
            used_spend_usd=used_usd,
            used_tokens=used_tok,
            now_utc=now_utc,
        )

    results = await asyncio.gather(*(_eval_one(uid) for uid in user_ids))
    return dict(results)


def _is_cloud_voice_active() -> bool:
    voice_prov = str(getattr(settings, "effective_voice_provider", "") or "").lower().strip()
    if voice_prov == "disabled":
        return False
    mode = str(getattr(settings, "effective_voice_engine_mode", "modular_tts") or "modular_tts").lower().strip()
    if mode in ("gemini_live", "openai_realtime"):
        return True
    for prov_attr in ("effective_stt_provider", "effective_llm_provider", "effective_tts_provider"):
        if str(getattr(settings, prov_attr, "local") or "").lower().strip() != "local":
            return True
    return False


def _record_debounced_quota_audit(
    user_id: str,
    action: str,
    details: str,
    *,
    target_email: Optional[str] = None,
) -> None:
    now_m = time.monotonic()
    key = (user_id, action)
    last_m = _audit_debounce.get(key)
    if last_m is not None and (now_m - last_m) < _AUDIT_DEBOUNCE_SECONDS:
        return
    _audit_debounce[key] = now_m
    try:
        with auth_db_session() as db:
            u = db.get(User, user_id)
            email = target_email or (u.email if u else user_id)
            record_audit_event(
                db,
                actor_email=email,
                action=action,
                target=email,
                details=details,
            )
            db.commit()
    except Exception as exc:
        logger.warning(f"[Quotas] Failed to record audit event {action} for {user_id}: {exc}")


async def enforce_user_quota(
    user_id: str,
    *,
    channel: str = "text",
    check_voice_buffer: bool = False,
    target_email: Optional[str] = None,
) -> Dict[str, Any]:
    """Check user's live quota before starting a request/session.

    Raises HTTPException(429) if blocked, paused, or below cloud voice buffer.
    Returns evaluation dict when allowed (including 'warning' and 'exceeded_soft').
    """
    ev = await evaluate_user_quota(user_id, fresh=True)
    if not ev["allowed"]:
        code = "quota_paused" if ev["status"] == "paused" else "quota_exceeded"
        _record_debounced_quota_audit(
            user_id,
            "QUOTA_EXCEEDED",
            f"channel={channel} status={ev['status']} spend=${ev['used_spend_usd']:.4f} tokens={ev['used_tokens']}",
            target_email=target_email,
        )
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail={
                "code": code,
                "message": ev["reason"] or "Usage quota exceeded.",
                "quota": ev,
            },
        )

    if (
        check_voice_buffer
        and ev["has_quota_row"]
        and ev["enforcement_mode"] == "hard_block"
        and ev["remaining_spend_usd"] is not None
        and _is_cloud_voice_active()
    ):
        min_buf = max(0.0, float(getattr(settings, "VOICE_QUOTA_MIN_BUFFER_USD", 0.02) or 0.0))
        if ev["remaining_spend_usd"] < min_buf:
            _record_debounced_quota_audit(
                user_id,
                "QUOTA_EXCEEDED",
                f"channel={channel} insufficient_voice_buffer remaining=${ev['remaining_spend_usd']:.4f} < buffer=${min_buf:.2f}",
                target_email=target_email,
            )
            ev_blocked = dict(ev)
            ev_blocked["status"] = "blocked"
            ev_blocked["allowed"] = False
            ev_blocked["reason"] = (
                f"Remaining balance (${ev['remaining_spend_usd']:.4f}) is below the "
                f"${min_buf:.2f} minimum buffer required to start a cloud voice session."
            )
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail={
                    "code": "quota_insufficient_voice_buffer",
                    "message": ev_blocked["reason"],
                    "quota": ev_blocked,
                },
            )

    return ev


@asynccontextmanager
async def guard_text_stream_concurrency(user_id: str, evaluation: Dict[str, Any]):
    """Limit concurrent in-flight text/offline streams for hard_block quota users."""
    await acquire_text_stream_slot(user_id, evaluation)
    try:
        yield
    finally:
        await release_text_stream_slot(user_id, evaluation)


async def acquire_text_stream_slot(user_id: str, evaluation: Dict[str, Any]) -> bool:
    """Acquire an in-flight text/offline stream slot before returning StreamingResponse."""
    enforce_cap = bool(evaluation.get("has_quota_row") and evaluation.get("enforcement_mode") == "hard_block")
    max_conc = max(1, int(getattr(settings, "TEXT_QUOTA_MAX_CONCURRENT_STREAMS", 2) or 2))
    if not (enforce_cap and user_id):
        return False
    async with _active_text_lock:
        cur = _active_text_streams.get(user_id, 0)
        if cur >= max_conc:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail={
                    "code": "quota_concurrency_limit",
                    "message": f"Maximum {max_conc} concurrent active chat streams reached.",
                    "quota": evaluation,
                },
            )
        _active_text_streams[user_id] = cur + 1
    return True


async def release_text_stream_slot(user_id: str, evaluation_or_acquired: Any = True) -> None:
    """Release an acquired in-flight stream slot cleanly."""
    if isinstance(evaluation_or_acquired, dict):
        should_release = bool(
            evaluation_or_acquired.get("has_quota_row")
            and evaluation_or_acquired.get("enforcement_mode") == "hard_block"
        )
    else:
        should_release = bool(evaluation_or_acquired)
    if not (should_release and user_id):
        return
    async with _active_text_lock:
        cur = _active_text_streams.get(user_id, 0)
        if cur <= 1:
            _active_text_streams.pop(user_id, None)
        else:
            _active_text_streams[user_id] = cur - 1


def upsert_user_quota(
    db: Session,
    *,
    user_id: str,
    quota_mode: str,
    max_spend_usd: Optional[float],
    max_tokens: Optional[int],
    enforcement_mode: str,
    warning_threshold_pct: int,
    count_local_tokens: bool,
    is_paused: bool,
    actor_email: str,
    actor_user_id: str,
    request_id: Optional[str] = None,
) -> Tuple[UserQuota, bool]:
    """Create or update a user's quota row; clears stale bonuses if quota_mode changed."""
    target = db.get(User, user_id)
    if target is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")

    now_utc = datetime.now(timezone.utc)
    row = db.get(UserQuota, user_id)
    bonus_cleared = False

    if row is None:
        row = UserQuota(
            user_id=user_id,
            quota_mode=quota_mode,
            max_spend_usd=max_spend_usd,
            max_tokens=max_tokens,
            bonus_spend_usd=0.0,
            bonus_tokens=0,
            bonus_period_key=None,
            enforcement_mode=enforcement_mode,
            warning_threshold_pct=warning_threshold_pct,
            count_local_tokens=count_local_tokens,
            period_reset_at=None,
            is_paused=is_paused,
            updated_by_user_id=actor_user_id,
            created_at=now_utc,
            updated_at=now_utc,
        )
        db.add(row)
    else:
        if row.quota_mode != quota_mode:
            if float(row.bonus_spend_usd or 0.0) > 0.0 or int(row.bonus_tokens or 0) > 0 or row.bonus_period_key is not None:
                bonus_cleared = True
            row.bonus_spend_usd = 0.0
            row.bonus_tokens = 0
            row.bonus_period_key = None
        row.quota_mode = quota_mode
        row.max_spend_usd = max_spend_usd
        row.max_tokens = max_tokens
        row.enforcement_mode = enforcement_mode
        row.warning_threshold_pct = warning_threshold_pct
        row.count_local_tokens = count_local_tokens
        row.is_paused = is_paused
        row.updated_by_user_id = actor_user_id
        row.updated_at = now_utc

    usd_lbl = "unlimited" if max_spend_usd is None else f"${max_spend_usd:.2f}"
    tok_lbl = "unlimited" if max_tokens is None else str(max_tokens)
    note = " (stale bonus cleared on mode change)" if bonus_cleared else ""
    record_audit_event(
        db,
        actor_email=actor_email,
        action="QUOTA_UPDATED",
        target=target.email,
        details=f"mode={quota_mode} usd={usd_lbl} tokens={tok_lbl} enforcement={enforcement_mode} paused={is_paused}{note}",
        request_id=request_id,
    )
    db.commit()
    db.refresh(row)
    invalidate_quota_cache(user_id)
    return row, bonus_cleared


def apply_quota_topup(
    db: Session,
    *,
    user_id: str,
    add_spend_usd: float,
    add_tokens: int,
    actor_email: str,
    actor_user_id: str,
    request_id: Optional[str] = None,
) -> UserQuota:
    """Grant one-off spend USD / tokens bonus scoped cleanly to current period (or lifetime)."""
    if add_spend_usd <= 0.0 and add_tokens <= 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Supply positive add_spend_usd or add_tokens to apply a top-up.",
        )
    target = db.get(User, user_id)
    if target is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
    row = db.get(UserQuota, user_id)
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Configure a quota policy for this user before applying a top-up.",
        )

    now_utc = datetime.now(timezone.utc)
    period_key, _, _ = get_period_key_and_bounds(row.quota_mode, now=now_utc, period_reset_at=row.period_reset_at)
    if row.bonus_period_key != period_key:
        row.bonus_spend_usd = 0.0
        row.bonus_tokens = 0
        row.bonus_period_key = period_key

    row.bonus_spend_usd = round(float(row.bonus_spend_usd or 0.0) + float(add_spend_usd), 6)
    row.bonus_tokens = int(row.bonus_tokens or 0) + int(add_tokens)
    row.updated_by_user_id = actor_user_id
    row.updated_at = now_utc

    record_audit_event(
        db,
        actor_email=actor_email,
        action="QUOTA_TOPUP",
        target=target.email,
        details=f"period={period_key} +${add_spend_usd:.2f} +{add_tokens} tokens",
        request_id=request_id,
    )
    db.commit()
    db.refresh(row)
    invalidate_quota_cache(user_id)
    return row


def reset_user_quota_window(
    db: Session,
    *,
    user_id: str,
    clear_bonus: bool,
    actor_email: str,
    actor_user_id: str,
    request_id: Optional[str] = None,
) -> UserQuota:
    """Non-destructively advance period_reset_at to now UTC (never deleting api_usage_records)."""
    target = db.get(User, user_id)
    if target is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
    row = db.get(UserQuota, user_id)
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No quota policy exists for this user to reset.",
        )

    now_utc = datetime.now(timezone.utc)
    row.period_reset_at = now_utc
    if clear_bonus:
        row.bonus_spend_usd = 0.0
        row.bonus_tokens = 0
        row.bonus_period_key = None
    row.updated_by_user_id = actor_user_id
    row.updated_at = now_utc

    record_audit_event(
        db,
        actor_email=actor_email,
        action="QUOTA_RESET",
        target=target.email,
        details=f"Non-destructive usage window reset (mode={row.quota_mode}, clear_bonus={clear_bonus})",
        request_id=request_id,
    )
    db.commit()
    db.refresh(row)
    invalidate_quota_cache(user_id)
    return row
