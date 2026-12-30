"""Hintergrund-Benachrichtigungs-Agent (clockenstein-ng-agent) fuer Erinnerungen & Wecker."""

from __future__ import annotations

import shutil
import subprocess
import time
from datetime import datetime, timedelta
from typing import Any

from .ics import compute_alarm_fire_times, get_effective_alarms
from .storage import event_occurs_on_date, load_store, parse_dt, save_store
from .weather import alert_meets_min_severity, fetch_weather_snapshot


def send_desktop_notification(title: str, body: str) -> None:
    """Sendet eine native Linux-Desktop-Benachrichtigung via notify-send."""
    if shutil.which("notify-send"):
        subprocess.run(
            ["notify-send", "-a", "clockenstein-ng", "-i", "x-office-calendar", title, body],
            check=False,
        )
    else:
        print(f"[clockenstein-ng-agent] {title}: {body}", flush=True)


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
    seen = store.setdefault("weather_seen_alerts", [])
    seen_set = set(seen)
    out: list[tuple[str, str]] = []
    changed = False
    for al in snap.get("alerts") or []:
        aid = str(al.get("id") or "")
        if not aid or aid in seen_set:
            continue
        if not alert_meets_min_severity(str(al.get("severity", "moderate")), min_sev):
            continue
        seen.append(aid)
        seen_set.add(aid)
        changed = True
        headline = str(al.get("headline") or "Wetterwarnung")
        desc = str(al.get("description") or f"Standort: {default_loc['name']}")
        out.append((f"Wetterwarnung ({default_loc['name']}): {headline}", desc[:240]))
    if changed:
        store["weather_seen_alerts"] = seen[-200:]
        save_store(store)
    return out


def run_agent_loop() -> None:
    fired: set[str] = set()
    last_weather_check = 0.0
    print("clockenstein-ng-agent gestartet.", flush=True)

    while True:
        now = datetime.now()
        store = load_store()
        for title, body in evaluate_due_notifications(store, now, fired):
            send_desktop_notification(title, body)
        now_mono = time.monotonic()
        if now_mono - last_weather_check >= 900.0:
            last_weather_check = now_mono
            for title, body in evaluate_weather_alerts(store):
                send_desktop_notification(title, body)
        time.sleep(20)


if __name__ == "__main__":
    run_agent_loop()
