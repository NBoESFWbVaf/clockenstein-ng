"""Hintergrund-Benachrichtigungs-Agent (clockenstein-ng-agent) fuer Erinnerungen & Wecker."""

from __future__ import annotations

import logging
import shutil
import subprocess
import threading
import time
from datetime import datetime, timedelta
from typing import Any

from .ics import compute_alarm_fire_times, get_effective_alarms
from .storage import event_occurs_on_date, load_store, parse_dt, update_store_atomic
from .weather import alert_meets_min_severity, fetch_weather_snapshot

LOG = logging.getLogger("clockenstein_ng.daemon")
_FIRED_RETENTION_SECONDS = 48.0 * 3600.0
_NOTIFICATION_TIMEOUT_SECONDS = 3.0
_MAX_CONCURRENT_NOTIFICATIONS = 4
_MAX_PENDING_NOTIFICATIONS = 32
_NOTIFY_SEM = threading.Semaphore(_MAX_CONCURRENT_NOTIFICATIONS)
_NOTIFY_PENDING_LOCK = threading.Lock()
_NOTIFY_PENDING_COUNT = 0


def _run_notify_send_bounded(
    notify_bin: str,
    title: str,
    body: str,
    timeout: float,
) -> None:
    global _NOTIFY_PENDING_COUNT
    try:
        with _NOTIFY_SEM:
            try:
                proc = subprocess.Popen(
                    [
                        notify_bin,
                        "-a",
                        "clockenstein-ng",
                        "-i",
                        "x-office-calendar",
                        "--",
                        title,
                        body,
                    ],
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
            except OSError as exc:
                LOG.warning("notify-send konnte nicht gestartet werden: %s", exc)
                return

            try:
                proc.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                LOG.warning(
                    "notify-send Zeitueberschreitung nach %.1fs – beende Prozess (PID %s).",
                    timeout,
                    proc.pid,
                )
                try:
                    proc.terminate()
                    proc.wait(timeout=0.5)
                except subprocess.TimeoutExpired:
                    try:
                        proc.kill()
                    except OSError:
                        pass
                    try:
                        proc.wait(timeout=1.0)
                    except (subprocess.TimeoutExpired, OSError):
                        pass
                except OSError:
                    pass
    finally:
        with _NOTIFY_PENDING_LOCK:
            _NOTIFY_PENDING_COUNT = max(0, _NOTIFY_PENDING_COUNT - 1)


def send_desktop_notification(
    title: str,
    body: str,
    timeout: float = _NOTIFICATION_TIMEOUT_SECONDS,
) -> None:
    """Sendet eine native Linux-Desktop-Benachrichtigung nicht-blockierend mit Timeout."""
    global _NOTIFY_PENDING_COUNT
    safe_title = str(title)
    safe_body = str(body)
    notify_bin = shutil.which("notify-send")
    if not notify_bin:
        print(f"[clockenstein-ng-agent] {safe_title}: {safe_body}", flush=True)
        return

    effective_timeout = max(0.2, float(timeout))
    with _NOTIFY_PENDING_LOCK:
        if _NOTIFY_PENDING_COUNT >= _MAX_PENDING_NOTIFICATIONS:
            LOG.warning("Benachrichtigungs-Warteschlange voll – verwerfe Benachrichtigung: %s", safe_title)
            return
        _NOTIFY_PENDING_COUNT += 1

    try:
        threading.Thread(
            target=_run_notify_send_bounded,
            args=(notify_bin, safe_title, safe_body, effective_timeout),
            daemon=True,
            name="clockenstein-notify",
        ).start()
    except RuntimeError as exc:
        with _NOTIFY_PENDING_LOCK:
            _NOTIFY_PENDING_COUNT = max(0, _NOTIFY_PENDING_COUNT - 1)
        LOG.warning("Benachrichtigungs-Thread konnte nicht gestartet werden: %s", exc)


def _resolve_task_anchor_datetimes(task: dict[str, Any]) -> tuple[datetime | None, datetime | None]:
    start_dt: datetime | None = None
    due_dt: datetime | None = None
    start_raw = str(task.get("start_date") or "").strip()
    if start_raw:
        st_time = str(task.get("start_time") or "").strip()
        try:
            start_dt = parse_dt(
                f"{start_raw[:10]}T{st_time[:5]}"
                if st_time and not task.get("start_all_day", True)
                else f"{start_raw[:10]}T09:00"
            )
        except ValueError:
            start_dt = None
    due_raw = str(task.get("due_date") or "").strip()
    if due_raw:
        du_time = str(task.get("due_time") or "").strip()
        try:
            due_dt = parse_dt(
                f"{due_raw[:10]}T{du_time[:5]}"
                if du_time and not task.get("due_all_day", True)
                else f"{due_raw[:10]}T09:00"
            )
        except ValueError:
            due_dt = None
    return start_dt, due_dt


def evaluate_due_notifications(
    store: dict[str, Any],
    now: datetime,
    fired: set[str],
    window_seconds: int = 30,
) -> list[tuple[str, str]]:
    """Prueft aktive Wecker, Termin-VALARMs (inkl. Mehrfach/RELATED=END/absolut/REPEAT) und Aufgaben-VALARMs."""
    due_notifs: list[tuple[str, str]] = []
    today = now.date()
    hhmm = now.strftime("%H:%M")
    iso_day = today.isoweekday()

    # 1. Aktive Wecker pruefen
    for alarm in store.get("alarms", []):
        if not alarm.get("enabled"):
            continue
        if iso_day not in alarm.get("days", []):
            continue
        if alarm.get("time") == hhmm:
            key = f"alarm:{alarm['id']}:{today.isoformat()}:{hhmm}"
            if key not in fired:
                fired.add(key)
                due_notifs.append(
                    (
                        f"Wecker: {alarm.get('label', 'Wecker')}",
                        f"{hhmm} Uhr (Schlummern: {alarm.get('snooze_minutes', 10)} Min.)",
                    )
                )

    visible_cals = {
        src["id"] for src in store.get("sources", []) if src.get("visible", True)
    }

    # 2. Termin-Erinnerungen (alle VALARMs, inkl. RELATED=END, absolut, REPEAT/DURATION)
    check_days = [today - timedelta(days=1), today, today + timedelta(days=1)]
    for ev in store.get("events", []):
        if ev.get("calendar_id") not in visible_cals:
            continue
        ev_alarms = get_effective_alarms(ev, is_task=False)
        if not ev_alarms:
            continue

        # Absolute Alarme unabhaengig vom Tagesfenster pruefen
        for a_idx, al in enumerate(ev_alarms):
            if str(al.get("trigger_type") or "relative").lower() != "absolute":
                continue
            for fire_dt, rep_idx in compute_alarm_fire_times(al, None, None):
                if abs((now - fire_dt).total_seconds()) <= window_seconds:
                    key = f"ev_abs:{ev['id']}:{a_idx}:{fire_dt.strftime('%Y%m%dT%H%M')}:{rep_idx}"
                    if key not in fired:
                        fired.add(key)
                        loc = f" · {ev['location']}" if ev.get("location") else ""
                        due_notifs.append(
                            (
                                ev.get("title", "Termin-Erinnerung"),
                                f"Erinnerung ({fire_dt.strftime('%H:%M')} Uhr){loc}",
                            )
                        )

        # Relative Alarme fuer Instanzen um heute herum pruefen
        seen_occ_starts: set[str] = set()
        for day in check_days:
            occ = event_occurs_on_date(ev, day)
            if not occ:
                continue
            start_dt, end_dt = occ
            occ_key = start_dt.strftime("%Y%m%dT%H%M")
            if occ_key in seen_occ_starts:
                continue
            seen_occ_starts.add(occ_key)
            for a_idx, al in enumerate(ev_alarms):
                if str(al.get("trigger_type") or "relative").lower() == "absolute":
                    continue
                if ev.get("all_day") and str(al.get("related") or "START").upper() == "START":
                    eff_start = start_dt.replace(hour=9, minute=0, second=0, microsecond=0)
                    eff_end = end_dt.replace(hour=17, minute=0, second=0, microsecond=0)
                else:
                    eff_start, eff_end = start_dt, end_dt
                for fire_dt, rep_idx in compute_alarm_fire_times(al, eff_start, eff_end):
                    if abs((now - fire_dt).total_seconds()) <= window_seconds:
                        key = f"ev:{ev['id']}:{occ_key}:{a_idx}:{rep_idx}"
                        if key not in fired:
                            fired.add(key)
                            loc = f" · {ev['location']}" if ev.get("location") else ""
                            rel = str(al.get("related") or "START").upper()
                            if rel == "END":
                                sub = f"Endet um {eff_end.strftime('%H:%M')} Uhr{loc}"
                            else:
                                sub = f"Beginnt um {eff_start.strftime('%H:%M')} Uhr{loc}"
                            due_notifs.append((ev.get("title", "Termin-Erinnerung"), sub))

    # 3. Aufgaben-Erinnerungen (VTODO VALARM)
    for task in store.get("tasks", []):
        if task.get("completed") or task.get("calendar_id") not in visible_cals:
            continue
        task_alarms = get_effective_alarms(task, is_task=True)
        if not task_alarms:
            continue
        t_start, t_due = _resolve_task_anchor_datetimes(task)
        for a_idx, al in enumerate(task_alarms):
            for fire_dt, rep_idx in compute_alarm_fire_times(al, t_start, t_due):
                if abs((now - fire_dt).total_seconds()) <= window_seconds:
                    key = f"task:{task['id']}:{a_idx}:{fire_dt.strftime('%Y%m%dT%H%M')}:{rep_idx}"
                    if key not in fired:
                        fired.add(key)
                        due_txt = f"Fällig {task['due_date']}" if task.get("due_date") else "Aufgabe"
                        due_notifs.append((f"Aufgabe: {task.get('title', 'Erinnerung')}", due_txt))

    return due_notifs


def evaluate_weather_alerts(store: dict[str, Any]) -> list[tuple[str, str]]:
    """Prueft aktive Unwetterwarnungen am Standard-Standort, wenn Wettermodul & Warnungen aktiv sind."""
    settings = store.get("settings", {})
    if not bool(settings.get("modules", {}).get("weather", False)):
        return []
    if not bool(settings.get("weather_alerts_enabled", True)):
        return []
    locs = store.get("weather_locations") or []
    if not locs:
        return []
    default_loc = next((loc for loc in locs if loc.get("is_default")), locs[0])
    try:
        snap = fetch_weather_snapshot(default_loc)
    except Exception:
        return []

    min_sev = str(settings.get("weather_alert_min_severity", "moderate"))
    local_seen = {str(x) for x in (store.get("weather_seen_alerts") or []) if x}
    candidates: list[tuple[str, str, str]] = []
    candidate_ids: set[str] = set()
    for al in snap.get("alerts") or []:
        aid = str(al.get("id") or "")
        if not aid or aid in local_seen or aid in candidate_ids:
            continue
        if not alert_meets_min_severity(str(al.get("severity", "moderate")), min_sev):
            continue
        candidate_ids.add(aid)
        headline = str(al.get("headline") or "Wetterwarnung")
        desc = str(al.get("description") or f"Standort: {default_loc['name']}")
        candidates.append((aid, f"Wetterwarnung ({default_loc['name']}): {headline}", desc[:240]))

    if not candidates:
        return []

    def _merge_seen_alerts(fresh_store: dict[str, Any]) -> tuple[list[tuple[str, str]], list[str]]:
        disk_seen_raw = fresh_store.get("weather_seen_alerts")
        disk_seen: list[str] = (
            [str(x) for x in disk_seen_raw if x] if isinstance(disk_seen_raw, list) else []
        )
        disk_seen_set = set(disk_seen)
        emitted: list[tuple[str, str]] = []
        for aid, title, body in candidates:
            if aid in disk_seen_set:
                continue
            disk_seen.append(aid)
            disk_seen_set.add(aid)
            emitted.append((title, body))
        trimmed = disk_seen[-200:]
        fresh_store["weather_seen_alerts"] = trimmed
        return emitted, trimmed

    out, merged_seen = update_store_atomic(_merge_seen_alerts)
    store["weather_seen_alerts"] = merged_seen
    return out


def _prune_fired_keys(
    fired: set[str],
    fired_timestamps: dict[str, float],
    now_mono: float,
    max_age_seconds: float = _FIRED_RETENTION_SECONDS,
) -> None:
    """Entfernt veraltete Erinnerungs-Schluessel, damit der Daemon-Speicher begrenzt bleibt."""
    for key in fired:
        if key not in fired_timestamps:
            fired_timestamps[key] = now_mono
    cutoff = now_mono - max(0.0, float(max_age_seconds))
    expired = [key for key, ts in fired_timestamps.items() if ts < cutoff or key not in fired]
    for key in expired:
        fired.discard(key)
        fired_timestamps.pop(key, None)


def run_agent_loop() -> None:
    fired: set[str] = set()
    fired_timestamps: dict[str, float] = {}
    last_weather_check = 0.0
    print("clockenstein-ng-agent gestartet.", flush=True)

    while True:
        try:
            now = datetime.now()
            now_mono = time.monotonic()
            store = load_store()
            for title, body in evaluate_due_notifications(store, now, fired):
                send_desktop_notification(title, body)
            _prune_fired_keys(fired, fired_timestamps, now_mono)
            if now_mono - last_weather_check >= 900.0:
                last_weather_check = now_mono
                for title, body in evaluate_weather_alerts(store):
                    send_desktop_notification(title, body)
        except (KeyboardInterrupt, SystemExit):
            raise
        except Exception as exc:  # noqa: BLE001
            LOG.exception("Fehler im clockenstein-ng-agent Durchlauf: %s", exc)
        time.sleep(20)


if __name__ == "__main__":
    run_agent_loop()
