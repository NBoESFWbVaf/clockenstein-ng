"""Hintergrund-Benachrichtigungs-Agent (clockenstein-ng-agent) fuer Erinnerungen & Wecker."""

from __future__ import annotations

import shutil
import subprocess
import time
from datetime import datetime

from .storage import event_occurs_on_date, load_store


def send_desktop_notification(title: str, body: str) -> None:
    """Sendet eine native Linux-Desktop-Benachrichtigung via notify-send."""
    if shutil.which("notify-send"):
        subprocess.run(
            ["notify-send", "-a", "clockenstein-ng", "-i", "x-office-calendar", title, body],
            check=False,
        )
    else:
        print(f"[clockenstein-ng-agent] {title}: {body}", flush=True)


def run_agent_loop() -> None:
    fired: set[str] = set()
    print("clockenstein-ng-agent gestartet.", flush=True)

    while True:
        now = datetime.now()
        today = now.date()
        hhmm = now.strftime("%H:%M")
        iso_day = today.isoweekday()
        store = load_store()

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
                    send_desktop_notification(
                        f"Wecker: {alarm.get('label', 'Wecker')}",
                        f"{hhmm} Uhr (Schlummern: {alarm.get('snooze_minutes', 10)} Min.)",
                    )

        # 2. Termin-Erinnerungen pruefen
        visible_cals = {
            src["id"] for src in store.get("sources", []) if src.get("visible", True)
        }
        for ev in store.get("events", []):
            if ev.get("calendar_id") not in visible_cals or ev.get("all_day"):
                continue
            rem = ev.get("reminder_minutes")
            if rem is None:
                continue
            occ = event_occurs_on_date(ev, today)
            if not occ:
                continue
            start_dt, _ = occ
            diff_sec = (start_dt - now).total_seconds()
            rem_sec = int(rem) * 60
            if rem_sec - 30 <= diff_sec <= rem_sec + 30:
                key = f"ev:{ev['id']}:{today.isoformat()}:{rem}"
                if key not in fired:
                    fired.add(key)
                    loc = f" · {ev['location']}" if ev.get("location") else ""
                    send_desktop_notification(
                        ev.get("title", "Termin-Erinnerung"),
                        f"Beginnt um {start_dt.strftime('%H:%M')} Uhr{loc}",
                    )

        time.sleep(20)


if __name__ == "__main__":
    run_agent_loop()
