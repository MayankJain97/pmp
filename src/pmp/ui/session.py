"""Streamlit session glue: current user, page guards and activity heartbeat."""
from __future__ import annotations

import time

import streamlit as st

from ..rbac import PermissionDenied, has_perm
from ..services import analytics
from ..services.auth import CurrentUser, validate_session


def current_user() -> CurrentUser | None:
    tok = st.session_state.get("token")
    u = validate_session(tok) if tok else None
    if tok and u is None:
        st.session_state.pop("token", None)
        st.session_state["flash"] = "Your session expired. Please sign in again."
    return u


def guard(perm: str, module: str) -> CurrentUser:
    """Call at the top of every page. Enforces login + permission and logs a throttled page view."""
    u = current_user()
    if u is None:
        st.warning("Please sign in.")
        st.stop()
    if not has_perm(u.role, perm):
        st.error("You do not have access to this page.")
        st.stop()
    key = f"_pv_{module}"
    if time.time() - st.session_state.get(key, 0) > 60:
        analytics.log_page_view(u.id, module)
        st.session_state[key] = time.time()
    return u


def viewer_tz():
    """The viewer's browser time zone (falls back to UTC). Stored times are UTC."""
    from datetime import timezone

    try:
        from zoneinfo import ZoneInfo

        name = getattr(st.context, "timezone", None)
        return ZoneInfo(name) if name else timezone.utc
    except Exception:
        return timezone.utc


def local(dt):
    """Convert a stored (naive = UTC) datetime to the viewer's time zone."""
    from datetime import datetime, timezone

    if not isinstance(dt, datetime):
        return dt
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(viewer_tz())


def now_local():
    from datetime import datetime, timezone

    return datetime.now(timezone.utc).astimezone(viewer_tz())


def local_df(rows):
    """DataFrame (or list of dicts) with every datetime column shown in the viewer's time zone."""
    import pandas as pd

    df = rows if isinstance(rows, pd.DataFrame) else pd.DataFrame(rows)
    tz = viewer_tz()
    for col in df.columns:
        if pd.api.types.is_datetime64_any_dtype(df[col]):
            s = df[col]
            s = s.dt.tz_localize("UTC") if s.dt.tz is None else s
            df[col] = s.dt.tz_convert(tz).dt.tz_localize(None)
    return df


def safe(fn, *args, **kwargs):
    """Run a service call and show permission or validation errors instead of crashing."""
    try:
        return fn(*args, **kwargs)
    except PermissionDenied as e:
        st.error(f"Not allowed: {e}")
    except (ValueError, PermissionError) as e:
        st.error(str(e))
    return None
