"""Lokale XDG-Datenhaltung, Serientermine, Konflikterkennung, Freie-Zeit-Suche und Schnelleingabe."""

from __future__ import annotations

import calendar
import contextlib
import json
import math
import os
import random
import re
import threading
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Iterator
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

try:
    import fcntl
except ImportError:  # pragma: no cover - non-POSIX fallback
    fcntl = None  # type: ignore[assignment]

_STORE_THREAD_LOCK = threading.RLock()

GERMAN_MONTHS = [
    "Januar",
    "Februar",
    "März",
    "April",
    "Mai",
    "Juni",
    "Juli",
    "August",
    "September",
    "Oktober",
    "November",
    "Dezember",
]

GERMAN_WEEKDAYS_SHORT = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]
GERMAN_WEEKDAYS_FULL = [
    "Montag",
    "Dienstag",
    "Mittwoch",
    "Donnerstag",
    "Freitag",
    "Samstag",
    "Sonntag",
]

CALENDAR_PALETTE = [
    ("Smaragd (Mint)", "#1E8E5A"),
    ("Kobaltblau", "#2563EB"),
    ("Bernstein", "#D97706"),
    ("Violett", "#7C3AED"),
    ("Karmesin", "#DC2626"),
    ("Petrol", "#0891B2"),
    ("Graphit", "#475569"),
]

WORLD_CLOCK_DIRECTORY = [
    ("Berlin", "Deutschland", "Europe/Berlin"),
    ("Zürich", "Schweiz", "Europe/Zurich"),
    ("Wien", "Österreich", "Europe/Vienna"),
    ("London", "Vereinigtes Königreich", "Europe/London"),
    ("Paris", "Frankreich", "Europe/Paris"),
    ("New York", "USA", "America/New_York"),
    ("San Francisco", "USA", "America/Los_Angeles"),
    ("Chicago", "USA", "America/Chicago"),
    ("Toronto", "Kanada", "America/Toronto"),
    ("São Paulo", "Brasilien", "America/Sao_Paulo"),
    ("Dubai", "VAE", "Asia/Dubai"),
    ("Bengaluru", "Indien", "Asia/Kolkata"),
    ("Singapur", "Singapur", "Asia/Singapore"),
    ("Tokio", "Japan", "Asia/Tokyo"),
    ("Sydney", "Australien", "Australia/Sydney"),
    ("Auckland", "Neuseeland", "Pacific/Auckland"),
]


def get_data_path() -> Path:
    xdg_data = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    data_dir = Path(xdg_data) / "clockenstein-ng"
    data_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        os.chmod(data_dir, 0o700)
    except OSError:
        pass
    return data_dir / "store.json"


def format_german_date(d: date, include_weekday: bool = True) -> str:
    base = f"{d.day}. {GERMAN_MONTHS[d.month - 1]} {d.year}"
    if include_weekday:
        return f"{GERMAN_WEEKDAYS_FULL[d.isoweekday() - 1]}, {base}"
    return base


def start_of_week(d: date) -> date:
    return d - timedelta(days=d.isoweekday() - 1)


def get_month_grid_days(year: int, month: int) -> list[date]:
    first = date(year, month, 1)
    last = date(year, month, calendar.monthrange(year, month)[1])
    grid_start = start_of_week(first)
    grid_end = start_of_week(last) + timedelta(days=6)
    total_days = (grid_end - grid_start).days + 1
    return [grid_start + timedelta(days=i) for i in range(total_days)]


RANDOM_EVENT_TEMPLATES: list[dict[str, Any]] = [
    {
        "title": "Sprint-Planung KW",
        "description": "Priorisierung der nächsten Tickets und Kapazitätsabgleich im Team.",
        "location": "Konferenzraum Süd",
        "category": "work",
        "durations": [60, 90],
        "hours": [9, 10, 11],
    },
    {
        "title": "Code-Review: CalDAV & Synchronisation",
        "description": "Gemeinsame Durchsicht offener Pull Requests und Offline-Cache-Edge-Cases.",
        "location": "Jitsi #dev-review",
        "category": "work",
        "durations": [45, 60],
        "hours": [10, 11, 14, 15],
    },
    {
        "title": "Kunden-Demo & Feedbackrunde",
        "description": "Vorstellung der neuen Drag-&-Drop-Funktionen und Aufgabenbearbeitung.",
        "location": "Online (BigBlueButton)",
        "category": "work",
        "durations": [45, 60],
        "hours": [11, 14, 15, 16],
    },
    {
        "title": "Architektur-Workshop",
        "description": "Diskussion zu Paketierung, Performance und barrierefreier Bedienung.",
        "location": "Raum 3.04",
        "category": "work",
        "durations": [90, 120],
        "hours": [9, 10, 13, 14],
    },
    {
        "title": "1:1 Abstimmung Projektleitung",
        "description": "Kurzer Statusbericht zu Meilensteinen, Risiken und nächsten Schritten.",
        "location": "Büro 2.12",
        "category": "work",
        "durations": [30, 45],
        "hours": [9, 11, 15, 16],
    },
    {
        "title": "Infrastruktur & Backup-Check",
        "description": "Prüfung der automatischen Sicherungen und Server-Updates.",
        "location": "Remote / VPN",
        "category": "work",
        "durations": [30, 60],
        "hours": [7, 8, 17, 18],
    },
    {
        "title": "UI/UX-Feinschliff",
        "description": "Abgleich von Kontrasten, Abständen und responsiven Ansichten.",
        "location": "Design-Desk",
        "category": "work",
        "durations": [60, 90],
        "hours": [10, 13, 14, 15],
    },
    {
        "title": "Release-Retrospektive",
        "description": "Was lief gut im letzten Zyklus und welche Abläufe verbessern wir?",
        "location": "Konferenzraum Nord",
        "category": "work",
        "durations": [60],
        "hours": [14, 15, 16],
    },
    {
        "title": "Frühsport: Laufrunde im Park",
        "description": "Lockere 6-km-Runde vor dem Arbeitstag.",
        "location": "Stadtpark Eingang Ost",
        "category": "personal",
        "durations": [45, 60],
        "hours": [6, 7],
    },
    {
        "title": "Krafttraining im Studio",
        "description": "Ganzkörper-Einheit + Mobility.",
        "location": "FitPark Zentrum",
        "category": "personal",
        "durations": [60, 75],
        "hours": [17, 18, 19],
    },
    {
        "title": "Steuerbelege & Buchhaltung sortieren",
        "description": "Quittungen digitalisieren und im Monatsordner ablegen.",
        "location": "",
        "category": "personal",
        "durations": [45, 60],
        "hours": [16, 17, 18],
    },
    {
        "title": "Kaffee mit Lukas",
        "description": "Austausch über gemeinsame Open-Source-Projekte.",
        "location": "Café Rösterei am Markt",
        "category": "personal",
        "durations": [45, 60],
        "hours": [12, 13, 15, 16],
    },
    {
        "title": "Fahrrad-Inspektion abholen",
        "description": "Bremsen und Schaltung wurden neu eingestellt.",
        "location": "Radwerkstatt Bergmann",
        "category": "personal",
        "durations": [30],
        "hours": [15, 16, 17],
    },
    {
        "title": "Sprachkurs Englisch (Konversation)",
        "description": "Wöchentliche Übungsstunde zu technischen Themen.",
        "location": "VHS Raum 108",
        "category": "personal",
        "durations": [60, 90],
        "hours": [18, 19],
    },
    {
        "title": "Arzttermin Hausarzt",
        "description": "Routine-Checkup und Impfpass mitbringen.",
        "location": "Gemeinschaftspraxis Lindenallee",
        "category": "personal",
        "durations": [45],
        "hours": [8, 9, 10, 14],
    },
    {
        "title": "Familienbrunch",
        "description": "Brötchen beim Bäcker vorbestellen.",
        "location": "Zuhause",
        "category": "family",
        "durations": [120],
        "hours": [10, 11],
    },
    {
        "title": "Elternabend Schule",
        "description": "Planung für Klassenfahrt und Sommerfest.",
        "location": "Aula, Gebäude B",
        "category": "family",
        "durations": [90],
        "hours": [18, 19],
    },
    {
        "title": "Spieleabend mit Freunden",
        "description": "Snacks und Brettspiele vorbereiten.",
        "location": "Bei Anna & Tom",
        "category": "family",
        "durations": [120, 150],
        "hours": [19, 20],
    },
    {
        "title": "Wocheneinkauf & Markt",
        "description": "Frisches Obst, Gemüse und Vorräte für die Woche.",
        "location": "Wochenmarkt Innenstadt",
        "category": "family",
        "durations": [60],
        "hours": [9, 10, 16, 17],
    },
    {
        "title": "Kinoabend",
        "description": "Tickets 15 Minuten vorher an der Kasse abholen.",
        "location": "Programmkino Passage",
        "category": "family",
        "durations": [120],
        "hours": [19, 20],
    },
    {
        "title": "Homeoffice-Tag",
        "description": "Konzentriertes Arbeiten von zuhause, erreichbar per Chat & Video.",
        "location": "",
        "category": "work",
        "durations": [1440],
        "all_day": True,
    },
    {
        "title": "Linux-Anwendertreffen",
        "description": "Ganztägige Community-Veranstaltung mit Vorträgen und Workshops.",
        "location": "Bürgerhaus Mitte",
        "category": "personal",
        "durations": [1440],
        "all_day": True,
    },
    {
        "title": "Team-Offsite & Jahresplanung",
        "description": "Strategie-Tag mit dem gesamten Produktteam.",
        "location": "Tagungshaus am See",
        "category": "work",
        "durations": [1440],
        "all_day": True,
    },
    {
        "title": "Besuch von Freunden",
        "description": "Gästezimmer vorbereiten und Ausflugstipps sammeln.",
        "location": "Zuhause",
        "category": "family",
        "durations": [1440],
        "all_day": True,
    },
]


def generate_random_test_events(
    sources: list[dict[str, Any]],
    count: int = 18,
    anchor_date: date | None = None,
) -> list[dict[str, Any]]:
    writable = [
        s
        for s in sources
        if not s.get("read_only") and s.get("sync_status") not in ("offline_readonly", "error")
    ]
    pool = writable if writable else sources
    if not pool:
        return []

    def resolve_cal(cat: str) -> str:
        pref = "cal_work" if cat == "work" else ("cal_family" if cat == "family" else "cal_personal")
        for s in pool:
            if s["id"] == pref:
                return s["id"]
        return random.choice(pool)["id"]

    base = anchor_date or date.today()
    minute_choices = [0, 15, 30, 45]
    reminder_choices = [0, 5, 10, 15, 30, 60]
    used_slots: set[str] = set()
    generated: list[dict[str, Any]] = []

    for i in range(count):
        tpl = random.choice(RANDOM_EVENT_TEMPLATES)
        if i < (count * 55 + 99) // 100:
            day_offset = random.randint(-3, 6)
        else:
            day_offset = random.randint(-10, 32)
        target_day = base + timedelta(days=day_offset)
        day_iso = target_day.isoformat()
        cal_id = resolve_cal(tpl["category"])

        if tpl.get("all_day"):
            slot_key = f"allday_{day_iso}_{tpl['title']}"
            if slot_key in used_slots:
                continue
            used_slots.add(slot_key)
            generated.append(
                {
                    "id": f"ev_rnd_{uuid.uuid4().hex[:8]}",
                    "calendar_id": cal_id,
                    "title": tpl["title"],
                    "location": tpl.get("location", ""),
                    "description": tpl.get("description", ""),
                    "start": f"{day_iso}T00:00",
                    "end": f"{day_iso}T23:59",
                    "all_day": True,
                    "reminder_minutes": 1440,
                    "recurrence": "none",
                }
            )
            continue

        hour = random.choice(tpl.get("hours") or list(range(8, 18)))
        minute = random.choice(minute_choices)
        duration = random.choice(tpl["durations"])
        start_dt = datetime(target_day.year, target_day.month, target_day.day, hour, minute)
        end_dt = start_dt + timedelta(minutes=duration)
        day_end = datetime(target_day.year, target_day.month, target_day.day, 23, 45)
        if end_dt > day_end:
            end_dt = day_end

        slot_key = f"{day_iso}_{hour}_{minute}_{tpl['title']}"
        if slot_key in used_slots:
            continue
        used_slots.add(slot_key)

        generated.append(
            {
                "id": f"ev_rnd_{uuid.uuid4().hex[:8]}",
                "calendar_id": cal_id,
                "title": tpl["title"],
                "location": tpl.get("location", ""),
                "description": tpl.get("description", ""),
                "start": start_dt.strftime("%Y-%m-%dT%H:%M"),
                "end": end_dt.strftime("%Y-%m-%dT%H:%M"),
                "all_day": False,
                "reminder_minutes": random.choice(reminder_choices),
                "recurrence": "none",
            }
        )

    return generated


def default_store() -> dict[str, Any]:
    today = date.today()
    yesterday_iso = (today - timedelta(days=1)).isoformat()
    today_iso = today.isoformat()
    tomorrow_iso = (today + timedelta(days=1)).isoformat()
    in_two_iso = (today + timedelta(days=2)).isoformat()
    in_three_iso = (today + timedelta(days=3)).isoformat()
    default_sources = [
        {
            "id": "cal_personal",
            "name": "Persönlich",
            "provider": "local",
            "color": "#1E8E5A",
            "visible": True,
            "read_only": False,
            "sync_status": "local",
        },
        {
            "id": "cal_work",
            "name": "Arbeit & Projekte",
            "provider": "caldav",
            "color": "#2563EB",
            "visible": True,
            "read_only": False,
            "sync_status": "synced",
            "remote_url": "https://cloud.example.de/remote.php/dav/calendars/team/",
        },
        {
            "id": "cal_family",
            "name": "Familie (Google)",
            "provider": "google",
            "color": "#D97706",
            "visible": True,
            "read_only": False,
            "sync_status": "synced",
            "account_email": "familie@gmail.com",
        },
        {
            "id": "cal_holidays",
            "name": "Feiertage DE (WebCal)",
            "provider": "webcal",
            "color": "#475569",
            "visible": True,
            "read_only": True,
            "sync_status": "synced",
            "remote_url": "webcal://feiertage.example.de/deutschland.ics",
        },
    ]
    return {
        "settings": {
            "theme": "system",
            "prefer_gtk3_theme": True,
            "workday_start_hour": 8,
            "workday_end_hour": 18,
            "collapse_off_hours": False,
            "collapse_weekend": False,
            "show_description_day": True,
            "show_description_week": False,
            "show_description_agenda": True,
            "sidebar_calendar_count": 3,
            "sidebar_width": 272,
            "show_moon_phases_in_month": False,
            "show_leap_year_in_year": False,
            "show_dst_changes": False,
            "show_seasons": False,
            "weather_show_in_calendar": True,
            "weather_alerts_enabled": True,
            "weather_alert_min_severity": "moderate",
            "weather_unit": "celsius",
            "modules": {
                "tasks": True,
                "deck": True,
                "contacts": False,
                "notes": False,
                "clocks": True,
                "worldclock": True,
                "weather": False,
            },
        },
        "weather_locations": [
            {
                "id": "wloc_berlin",
                "name": "Berlin",
                "admin1": "Berlin",
                "country": "Deutschland",
                "country_code": "DE",
                "latitude": 52.52,
                "longitude": 13.405,
                "time_zone": "Europe/Berlin",
                "is_default": True,
            },
        ],
        "weather_seen_alerts": [],
        "sources": default_sources,
        "events": [
            {
                "id": f"ev_{uuid.uuid4().hex[:8]}",
                "calendar_id": "cal_work",
                "title": "Tägliches Entwickler-Standup",
                "location": "Jitsi #clockenstein-ng",
                "description": "Kurzer Abgleich zu GTK3-Release, CalDAV-Sync und offenen PRs.",
                "start": f"{yesterday_iso}T09:30",
                "end": f"{yesterday_iso}T10:00",
                "all_day": False,
                "reminder_minutes": 10,
                "recurrence": "weekdays",
            },
            {
                "id": f"ev_{uuid.uuid4().hex[:8]}",
                "calendar_id": "cal_work",
                "title": "clockenstein-ng Feature-Review",
                "location": "Konferenzraum Nord",
                "description": "Review: Wochenraster, Aufgaben-Zeitblockung und ICS-Export.",
                "start": f"{today_iso}T11:00",
                "end": f"{today_iso}T12:15",
                "all_day": False,
                "reminder_minutes": 15,
                "recurrence": "none",
            },
            {
                "id": f"ev_{uuid.uuid4().hex[:8]}",
                "calendar_id": "cal_personal",
                "title": "Fokusblock: Dokumentation & Tests",
                "location": "",
                "description": "Ungestörte Arbeitszeit für Testfälle.",
                "start": f"{today_iso}T14:00",
                "end": f"{today_iso}T15:30",
                "all_day": False,
                "reminder_minutes": 5,
                "recurrence": "none",
            },
            {
                "id": f"ev_{uuid.uuid4().hex[:8]}",
                "calendar_id": "cal_personal",
                "title": "Zahnarzt-Vorsorge",
                "location": "Praxis Dr. Weber, Hauptstraße 14",
                "description": "",
                "start": f"{tomorrow_iso}T15:00",
                "end": f"{tomorrow_iso}T16:00",
                "all_day": False,
                "reminder_minutes": 30,
                "recurrence": "none",
            },
            {
                "id": f"ev_{uuid.uuid4().hex[:8]}",
                "calendar_id": "cal_family",
                "title": "Abendessen mit der Familie",
                "location": "Zuhause",
                "description": "",
                "start": f"{in_two_iso}T18:30",
                "end": f"{in_two_iso}T20:30",
                "all_day": False,
                "reminder_minutes": 60,
                "recurrence": "none",
            },
            {
                "id": f"ev_{uuid.uuid4().hex[:8]}",
                "calendar_id": "cal_work",
                "title": "Meilenstein: Beta-Freigabe",
                "location": "",
                "description": "Abschluss der Paketierung und Upload der Release-Notes.",
                "start": f"{in_three_iso}T00:00",
                "end": f"{in_three_iso}T23:59",
                "all_day": True,
                "reminder_minutes": 1440,
                "recurrence": "none",
            },
            *generate_random_test_events(default_sources, count=18, anchor_date=today),
        ],
        "tasks": [
            {
                "id": f"task_{uuid.uuid4().hex[:8]}",
                "title": "CalDAV-Offline-Modus mit Nextcloud prüfen",
                "notes": "Verifizieren, dass schreibgeschützte Cache-Einträge sauber markiert werden.",
                "priority": "high",
                "duration_minutes": 45,
                "due_date": today_iso,
                "calendar_id": "cal_work",
                "completed": False,
            },
            {
                "id": f"task_{uuid.uuid4().hex[:8]}",
                "title": "Jahreskalender als .ics-Backup exportieren",
                "notes": "Monatliche Sicherung der lokalen Termine.",
                "priority": "medium",
                "duration_minutes": 30,
                "due_date": in_two_iso,
                "calendar_id": "cal_personal",
                "completed": False,
            },
            {
                "id": f"task_{uuid.uuid4().hex[:8]}",
                "title": "Wochenplanung & Erinnerungen abgleichen",
                "notes": "",
                "priority": "low",
                "duration_minutes": 20,
                "due_date": yesterday_iso,
                "calendar_id": "cal_personal",
                "completed": True,
            },
        ],
        "alarms": [
            {
                "id": f"alarm_{uuid.uuid4().hex[:8]}",
                "label": "Aufstehen (Werktags)",
                "time": "07:00",
                "days": [1, 2, 3, 4, 5],
                "enabled": True,
                "snooze_minutes": 10,
            },
            {
                "id": f"alarm_{uuid.uuid4().hex[:8]}",
                "label": "Vorbereitung Standup",
                "time": "09:20",
                "days": [1, 2, 3, 4, 5],
                "enabled": False,
                "snooze_minutes": 5,
            },
        ],
        "world_clocks": [
            {"city": "Berlin", "country": "Deutschland", "time_zone": "Europe/Berlin"},
            {"city": "London", "country": "Vereinigtes Königreich", "time_zone": "Europe/London"},
            {"city": "New York", "country": "USA", "time_zone": "America/New_York"},
            {"city": "Tokio", "country": "Japan", "time_zone": "Asia/Tokyo"},
        ],
        "contact_sources": [
            {
                "id": "csrc_local",
                "name": "Lokales Adressbuch",
                "provider": "local",
                "sync_status": "local",
                "read_only": False,
            }
        ],
        "contacts": [
            {
                "id": "cnt_anna_bergmann",
                "source_id": "csrc_local",
                "uid": "clockenstein-cnt-anna-bergmann@local",
                "first_name": "Anna",
                "last_name": "Bergmann",
                "display_name": "Anna Bergmann",
                "organization": "Nordlicht Werkstätten GmbH",
                "job_title": "Projektleitung",
                "emails": [{"type": "work", "value": "a.bergmann@nordlicht-werkstaetten.de"}],
                "phones": [
                    {"type": "mobile", "value": "+49 170 4829103"},
                    {"type": "work", "value": "+49 30 9018240"},
                ],
                "addresses": [
                    {
                        "type": "work",
                        "street": "Torstraße 118",
                        "postal_code": "10119",
                        "city": "Berlin",
                        "country": "Deutschland",
                    }
                ],
                "birthday": "1988-05-14",
                "website": "https://nordlicht-werkstaetten.de",
                "groups": ["Arbeit", "Projekt"],
                "notes": "Bevorzugt kurze Abstimmungen am Vormittag.",
                "favorite": True,
                "created_at": datetime.now(timezone.utc).isoformat(),
                "updated_at": datetime.now(timezone.utc).isoformat(),
            },
            {
                "id": "cnt_lukas_weber",
                "source_id": "csrc_local",
                "uid": "clockenstein-cnt-lukas-weber@local",
                "first_name": "Lukas",
                "last_name": "Weber",
                "display_name": "Lukas Weber",
                "organization": "Praxis am Park",
                "job_title": "Hausarzt",
                "emails": [{"type": "work", "value": "termin@praxis-am-park.example"}],
                "phones": [{"type": "work", "value": "+49 40 2841900"}],
                "addresses": [
                    {
                        "type": "work",
                        "street": "Parkallee 22",
                        "postal_code": "20144",
                        "city": "Hamburg",
                        "country": "Deutschland",
                    }
                ],
                "birthday": "",
                "website": "",
                "groups": ["Gesundheit"],
                "notes": "Sprechzeiten Mo–Fr 08:00–12:30 Uhr, Di & Do auch nachmittags.",
                "favorite": False,
                "created_at": datetime.now(timezone.utc).isoformat(),
                "updated_at": datetime.now(timezone.utc).isoformat(),
            },
            {
                "id": "cnt_clara_hoffmann",
                "source_id": "csrc_local",
                "uid": "clockenstein-cnt-clara-hoffmann@local",
                "first_name": "Clara",
                "last_name": "Hoffmann",
                "display_name": "Clara Hoffmann",
                "organization": "",
                "job_title": "",
                "emails": [{"type": "home", "value": "clara.hoffmann@posteo.example"}],
                "phones": [{"type": "mobile", "value": "+49 151 77420911"}],
                "addresses": [
                    {
                        "type": "home",
                        "street": "Lindenweg 7",
                        "postal_code": "04109",
                        "city": "Leipzig",
                        "country": "Deutschland",
                    }
                ],
                "birthday": "1991-11-03",
                "website": "",
                "groups": ["Familie & Freunde"],
                "notes": "Gemeinsame Wanderung im Herbst planen.",
                "favorite": True,
                "created_at": datetime.now(timezone.utc).isoformat(),
                "updated_at": datetime.now(timezone.utc).isoformat(),
            },
        ],
        "contact_pending_deletes": [],
        "note_sources": [
            {
                "id": "nsrc_local",
                "name": "Lokale Notizen",
                "provider": "local",
                "sync_status": "local",
            }
        ],
        "notes": [
            {
                "id": "note_welcome_checklist",
                "source_id": "nsrc_local",
                "title": "Willkommen in den Notizen",
                "content": (
                    "# Schnellstart\n\n"
                    "Hier lassen sich **Markdown-Notizen**, Kategorien, Tags und anklickbare Checklisten "
                    "lokal verwalten – oder direkt mit **Nextcloud Notes** abgleichen.\n\n"
                    "- [x] Notizen-Modul in den Einstellungen aktiviert\n"
                    "- [ ] Erste eigene Kategorie anlegen\n"
                    "- [ ] Checklisten-Eintrag direkt in der Vorschau abhaken\n"
                    "- [ ] Bei Bedarf als `.md`-Datei exportieren\n\n"
                    "> Tipp: Über den Umschalter oben links lässt sich jederzeit zwischen *Notizen* und *Tagesjournal* wechseln."
                ),
                "category": "Allgemein",
                "tags": ["einstieg", "checkliste"],
                "pinned": True,
                "favorite": True,
                "journal_date": "",
                "linked_event_id": "",
                "created_at": datetime.now(timezone.utc).isoformat(),
                "updated_at": datetime.now(timezone.utc).isoformat(),
            },
            {
                "id": "note_journal_today",
                "source_id": "nsrc_local",
                "title": f"Tagesnotiz {today.strftime('%d.%m.%Y')}",
                "content": (
                    "## Fokus heute\n\n"
                    "- [ ] Wichtigste Aufgabe des Tages festlegen\n"
                    "- [ ] Offene Rückmeldungen prüfen\n"
                    "- [ ] Kurze Notizen zum Tagesabschluss festhalten\n\n"
                    "## Gedanken & Notizen\n\n"
                    "Ruhiger Start in den Tag."
                ),
                "category": "Tagesjournal",
                "tags": ["journal", "fokus"],
                "pinned": False,
                "favorite": False,
                "journal_date": today_iso,
                "linked_event_id": "",
                "created_at": datetime.now(timezone.utc).isoformat(),
                "updated_at": datetime.now(timezone.utc).isoformat(),
            },
        ],
        "note_pending_deletes": [],
    }


@contextlib.contextmanager
def _store_file_lock(shared: bool = False) -> Iterator[None]:
    """Serialisiert Lese- und Schreibzugriffe auf store.json prozess- und threaduebergreifend."""
    lock_path = get_data_path().with_name(".store.lock")
    with _STORE_THREAD_LOCK:
        if fcntl is None:
            yield
            return
        fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o600)
        try:
            lock_mode = fcntl.LOCK_SH if shared else fcntl.LOCK_EX
            fcntl.flock(fd, lock_mode)
            try:
                yield
            finally:
                fcntl.flock(fd, fcntl.LOCK_UN)
        finally:
            os.close(fd)


def _normalize_loaded_store(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        return default_store()
    data = raw
    defaults = default_store()
    for key, value in defaults.items():
        data.setdefault(key, value)
    # Verschachtelte Settings- & Modul-Defaults bei bestehenden store.json-Dateien ergaenzen
    settings = data.setdefault("settings", {})
    if not isinstance(settings, dict):
        settings = dict(defaults["settings"])
        data["settings"] = settings
    for s_key, s_val in defaults["settings"].items():
        settings.setdefault(s_key, s_val)
    modules = settings.setdefault("modules", {})
    if not isinstance(modules, dict):
        modules = dict(defaults["settings"]["modules"])
        settings["modules"] = modules
    for m_key, m_val in defaults["settings"]["modules"].items():
        modules.setdefault(m_key, m_val)
    if not isinstance(data.get("weather_locations"), list) or not data["weather_locations"]:
        data["weather_locations"] = defaults["weather_locations"]
    if not isinstance(data.get("contact_sources"), list) or not data["contact_sources"]:
        data["contact_sources"] = defaults["contact_sources"]
    if not isinstance(data.get("contacts"), list):
        data["contacts"] = defaults["contacts"]
    if not isinstance(data.get("contact_pending_deletes"), list):
        data["contact_pending_deletes"] = []
    if not isinstance(data.get("note_sources"), list) or not data["note_sources"]:
        data["note_sources"] = defaults["note_sources"]
    if not isinstance(data.get("notes"), list):
        data["notes"] = defaults["notes"]
    if not isinstance(data.get("note_pending_deletes"), list):
        data["note_pending_deletes"] = []
    return data


def _read_store_unlocked(path: Path, *, strict: bool = False) -> tuple[dict[str, Any], bool]:
    if not path.is_file():
        return default_store(), True
    try:
        with open(path, "r", encoding="utf-8") as fh:
            raw = json.load(fh)
        if strict and not isinstance(raw, dict):
            raise ValueError("store.json enthaelt kein gueltiges JSON-Objekt")
        return _normalize_loaded_store(raw), False
    except (OSError, json.JSONDecodeError, ValueError):
        if strict:
            raise
        return default_store(), False


def _write_store_unlocked(path: Path, data: dict[str, Any]) -> None:
    tmp_path = path.with_name(f".store.{os.getpid()}.{uuid.uuid4().hex[:6]}.tmp")
    fd = os.open(tmp_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_path, path)
    except Exception:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def load_store() -> dict[str, Any]:
    path = get_data_path()
    with _store_file_lock(shared=True):
        if path.is_file():
            data, _ = _read_store_unlocked(path)
            return data
    with _store_file_lock(shared=False):
        data, needs_init = _read_store_unlocked(path)
        if needs_init:
            _write_store_unlocked(path, data)
        return data


def save_store(data: dict[str, Any]) -> None:
    path = get_data_path()
    with _store_file_lock(shared=False):
        _write_store_unlocked(path, data)


def update_store_atomic(mutator: Callable[[dict[str, Any]], Any]) -> Any:
    """Laedt store.json unter Exklusivsperre neu, wendet mutator an und schreibt atomar zurueck."""
    path = get_data_path()
    with _store_file_lock(shared=False):
        fresh_data, _ = _read_store_unlocked(path, strict=True)
        result = mutator(fresh_data)
        _write_store_unlocked(path, fresh_data)
        return result


def parse_dt(value: str) -> datetime:
    clean = value.strip().replace("Z", "")
    if len(clean) == 10:
        return datetime.strptime(clean, "%Y-%m-%d")
    try:
        return datetime.fromisoformat(clean)
    except ValueError:
        return datetime.strptime(clean[:16], "%Y-%m-%dT%H:%M")


def event_occurs_on_date(event: dict[str, Any], target_day: date) -> tuple[datetime, datetime] | None:
    """Prueft RFC-5545-konform, ob ein Termin (inkl. RRULE, UNTIL, COUNT, EXDATE, RDATE) am target_day stattfindet."""
    from .ics import event_occurs_on_date_rfc5545

    return event_occurs_on_date_rfc5545(event, target_day)


def get_day_instances(
    store: dict[str, Any],
    target_day: date,
    only_visible: bool = True,
) -> list[tuple[datetime, datetime, dict[str, Any]]]:
    visible_ids = {
        s["id"] for s in store.get("sources", []) if (not only_visible or s.get("visible", True))
    }
    items: list[tuple[datetime, datetime, dict[str, Any]]] = []
    for ev in store.get("events", []):
        if ev.get("calendar_id") not in visible_ids:
            continue
        occ = event_occurs_on_date(ev, target_day)
        if occ:
            items.append((occ[0], occ[1], ev))
    items.sort(key=lambda pair: (0 if pair[2].get("all_day") else 1, pair[0]))
    return items


def get_range_instances(
    store: dict[str, Any],
    range_start: date,
    range_end: date,
    only_visible: bool = True,
) -> dict[date, list[tuple[datetime, datetime, dict[str, Any]]]]:
    """Expandiert alle sichtbaren Termine einmalig ueber [range_start, range_end] pro Tag."""
    from .ics import event_occurrences_in_range_rfc5545

    if range_end < range_start:
        return {}
    visible_ids = {
        s["id"] for s in store.get("sources", []) if (not only_visible or s.get("visible", True))
    }
    by_day: dict[date, list[tuple[datetime, datetime, dict[str, Any]]]] = {}
    for ev in store.get("events", []):
        if ev.get("calendar_id") not in visible_ids:
            continue
        occs = event_occurrences_in_range_rfc5545(ev, range_start, range_end)
        for occ_day, (occ_start, occ_end) in occs.items():
            by_day.setdefault(occ_day, []).append((occ_start, occ_end, ev))
    for day_items in by_day.values():
        day_items.sort(key=lambda pair: (0 if pair[2].get("all_day") else 1, pair[0]))
    return by_day


def find_conflicts(
    store: dict[str, Any],
    start_dt: datetime,
    end_dt: datetime,
    exclude_event_id: str | None = None,
) -> list[tuple[datetime, datetime, dict[str, Any]]]:
    conflicts: list[tuple[datetime, datetime, dict[str, Any]]] = []
    for inst_start, inst_end, ev in get_day_instances(store, start_dt.date(), only_visible=False):
        if ev.get("all_day"):
            continue
        if str(ev.get("transp") or "").strip().upper() == "TRANSPARENT":
            continue
        if exclude_event_id and ev.get("id") == exclude_event_id:
            continue
        if inst_start < end_dt and inst_end > start_dt:
            conflicts.append((inst_start, inst_end, ev))
    return conflicts


def find_next_free_slots(
    store: dict[str, Any],
    duration_minutes: int,
    start_day: date | None = None,
    max_slots: int = 4,
) -> list[tuple[datetime, datetime]]:
    """Findet bis zu max_slots konfliktfreie Zeitfenster innerhalb der Arbeitszeiten."""
    day = start_day or date.today()
    work_start = int(store["settings"].get("workday_start_hour", 8))
    work_end = int(store["settings"].get("workday_end_hour", 18))
    delta = timedelta(minutes=max(15, duration_minutes))
    now = datetime.now()
    results: list[tuple[datetime, datetime]] = []

    for offset in range(14):
        if len(results) >= max_slots:
            break
        cur_day = day + timedelta(days=offset)
        slot_start = datetime(cur_day.year, cur_day.month, cur_day.day, work_start, 0)
        day_end = datetime(cur_day.year, cur_day.month, cur_day.day, work_end, 0)

        if cur_day == now.date() and now > slot_start:
            rem = now.minute % 15
            bump = 0 if rem == 0 else (15 - rem)
            slot_start = (now + timedelta(minutes=bump)).replace(second=0, microsecond=0)

        busy = [
            (s, e)
            for s, e, ev in get_day_instances(store, cur_day, only_visible=True)
            if not ev.get("all_day")
        ]
        busy.sort(key=lambda pair: pair[0])

        cursor = slot_start
        for b_start, b_end in busy:
            if b_start - cursor >= delta and cursor + delta <= day_end:
                results.append((cursor, cursor + delta))
                if len(results) >= max_slots:
                    break
            if b_end > cursor:
                cursor = b_end

        if len(results) < max_slots and day_end - cursor >= delta:
            results.append((cursor, cursor + delta))

    return results


def find_next_free_slot(
    store: dict[str, Any],
    duration_minutes: int,
    start_day: date | None = None,
) -> tuple[datetime, datetime]:
    slots = find_next_free_slots(store, duration_minutes, start_day=start_day, max_slots=1)
    if slots:
        return slots[0]
    now = datetime.now()
    fallback = (now + timedelta(hours=1)).replace(minute=0, second=0, microsecond=0)
    return fallback, fallback + timedelta(minutes=max(15, duration_minutes))


def parse_german_quick_add(raw: str, base_day: date | None = None) -> dict[str, Any] | None:
    """Parst deutsche Kurzeingaben wie 'Team-Sync morgen 10:00 1h @Büro'."""
    text = raw.strip()
    if not text:
        return None

    target_day = base_day or date.today()
    location = ""

    loc_match = re.search(r"@([^\s,;]+(?:\s+[^\s,;]+)?)", text)
    if loc_match:
        location = loc_match.group(1).strip()
        text = text.replace(loc_match.group(0), "").strip()

    if re.search(r"\bübermorgen\b", text, re.IGNORECASE):
        target_day = target_day + timedelta(days=2)
        text = re.sub(r"\bübermorgen\b", "", text, flags=re.IGNORECASE).strip()
    elif re.search(r"\bmorgen\b", text, re.IGNORECASE):
        target_day = target_day + timedelta(days=1)
        text = re.sub(r"\bmorgen\b", "", text, flags=re.IGNORECASE).strip()
    elif re.search(r"\bheute\b", text, re.IGNORECASE):
        text = re.sub(r"\bheute\b", "", text, flags=re.IGNORECASE).strip()

    date_match = re.search(r"\b(\d{1,2})\.(\d{1,2})\.(\d{4})?\b", text)
    if date_match:
        d_num = int(date_match.group(1))
        m_num = int(date_match.group(2))
        y_num = int(date_match.group(3)) if date_match.group(3) else target_day.year
        try:
            target_day = date(y_num, m_num, d_num)
            text = text.replace(date_match.group(0), "").strip()
        except ValueError:
            pass

    has_time = False
    hour = 9
    minute = 0
    time_match = re.search(r"\b(\d{1,2}):(\d{2})\b", text)
    if time_match:
        hour = min(23, int(time_match.group(1)))
        minute = min(59, int(time_match.group(2)))
        has_time = True
        text = text.replace(time_match.group(0), "").strip()
    else:
        uhr_match = re.search(r"\b(\d{1,2})\s*uhr\b", text, re.IGNORECASE)
        if uhr_match:
            hour = min(23, int(uhr_match.group(1)))
            minute = 0
            has_time = True
            text = text.replace(uhr_match.group(0), "").strip()

    duration_minutes = 60
    dur_min = re.search(r"\b(\d{1,3})\s*(?:min|m)\b", text, re.IGNORECASE)
    dur_hr = re.search(r"\b(\d+(?:[.,]\d+)?)\s*(?:std|h)\b", text, re.IGNORECASE)
    if dur_min:
        duration_minutes = max(15, int(dur_min.group(1)))
        text = text.replace(dur_min.group(0), "").strip()
    elif dur_hr:
        val = float(dur_hr.group(1).replace(",", "."))
        duration_minutes = max(15, int(round(val * 60)))
        text = text.replace(dur_hr.group(0), "").strip()

    title = re.sub(r"\s{2,}", " ", text).strip() or "Neuer Termin"

    if not has_time:
        return {
            "title": title,
            "location": location,
            "start": datetime.combine(target_day, datetime.min.time()),
            "end": datetime.combine(target_day, datetime.max.time().replace(microsecond=0)),
            "all_day": True,
        }

    start_dt = datetime(target_day.year, target_day.month, target_day.day, hour, minute)
    end_dt = start_dt + timedelta(minutes=duration_minutes)
    return {
        "title": title,
        "location": location,
        "start": start_dt,
        "end": end_dt,
        "all_day": False,
    }


# ------------------------------------------------------------------
# SCHALTJAHR, ZEITUMSTELLUNGEN (DST) & ASTRONOMISCHE JAHRESZEITEN
# ------------------------------------------------------------------
_MEEUS_SEASON_PERIODIC: tuple[tuple[int, float, float], ...] = (
    (485, 324.96, 1934.136),
    (203, 337.23, 32964.467),
    (199, 342.08, 20.186),
    (182, 27.85, 445267.112),
    (156, 73.14, 45036.886),
    (136, 171.52, 22518.443),
    (77, 222.54, 65928.934),
    (74, 296.72, 3034.906),
    (70, 243.58, 9037.513),
    (58, 119.81, 33718.147),
    (52, 297.17, 150.678),
    (50, 21.02, 2281.226),
    (45, 247.54, 29929.562),
    (44, 325.15, 31555.956),
    (29, 60.93, 4443.417),
    (18, 155.12, 67555.328),
    (17, 288.79, 4562.452),
    (16, 198.04, 62894.029),
    (14, 199.76, 31436.921),
    (12, 95.39, 14577.848),
    (12, 287.11, 31931.756),
    (12, 320.81, 34777.259),
    (9, 227.73, 1222.114),
    (8, 15.45, 16859.074),
)

_SEASON_CACHE: dict[tuple[int, bool], list[dict[str, Any]]] = {}
_DST_CACHE: dict[int, list[dict[str, Any]]] = {}


def is_leap_year(year: int) -> bool:
    """Prueft nach gregorianischer Regel, ob das angegebene Jahr ein Schaltjahr ist."""
    return calendar.isleap(int(year))


def get_default_weather_hemisphere_is_south(store: dict[str, Any]) -> bool:
    """Ermittelt aus dem Standard-Wetterort, ob die Suedhalbkugel aktiv ist."""
    w_locs = store.get("weather_locations") or []
    def_loc = next((loc for loc in w_locs if isinstance(loc, dict) and loc.get("is_default")), None)
    if def_loc is None and w_locs and isinstance(w_locs[0], dict):
        def_loc = w_locs[0]
    if isinstance(def_loc, dict) and def_loc.get("latitude") is not None:
        try:
            return float(def_loc["latitude"]) < 0.0
        except (TypeError, ValueError):
            return False
    return False


def _meeus_season_utc(year: int, season_idx: int) -> datetime:
    """Berechnet den exakten UTC-Zeitpunkt einer Tagundnachtgleiche/Sonnenwende (Jean Meeus, Kap. 27)."""
    y = (float(year) - 2000.0) / 1000.0
    if season_idx == 0:  # Maerz-Aequinoktium
        jde0 = 2451623.80984 + 365242.37404 * y + 0.05169 * (y**2) - 0.00411 * (y**3) - 0.00057 * (y**4)
    elif season_idx == 1:  # Juni-Solstitium
        jde0 = 2451716.56767 + 365241.62603 * y + 0.00325 * (y**2) + 0.00888 * (y**3) - 0.00030 * (y**4)
    elif season_idx == 2:  # September-Aequinoktium
        jde0 = 2451810.21715 + 365242.01767 * y - 0.11575 * (y**2) + 0.00337 * (y**3) + 0.00078 * (y**4)
    else:  # Dezember-Solstitium
        jde0 = 2451900.05952 + 365242.74049 * y - 0.06223 * (y**2) - 0.00823 * (y**3) + 0.00032 * (y**4)

    t = (jde0 - 2451545.0) / 36525.0
    w = 35999.373 * t - 2.47
    delta_l = 1.0 + 0.0334 * math.cos(math.radians(w)) + 0.0007 * math.cos(math.radians(2.0 * w))
    s_sum = 0.0
    for amp, b_deg, c_deg in _MEEUS_SEASON_PERIODIC:
        s_sum += amp * math.cos(math.radians(b_deg + c_deg * t))
    jde = jde0 + (0.00001 * s_sum) / delta_l
    # Julian Day 2440587.5 entspricht 1970-01-01T00:00:00Z; Delta-T (~69s) fuer moderne Jahre abziehen
    unix_sec = (jde - 2440587.5) * 86400.0 - 69.2
    return datetime.fromtimestamp(unix_sec, tz=timezone.utc)


def get_seasons_for_year(year: int, southern_hemisphere: bool = False) -> list[dict[str, Any]]:
    """Liefert die 4 astronomischen Jahreszeitenanfaenge fuer ein Jahr in lokaler Zeit."""
    key = (int(year), bool(southern_hemisphere))
    cached = _SEASON_CACHE.get(key)
    if cached is not None:
        return cached

    if southern_hemisphere:
        defs = (
            ("autumn", "Herbst", "Herbstanfang", "❧", "#EA580C"),
            ("winter", "Winter", "Winteranfang", "❄", "#0284C7"),
            ("spring", "Frühling", "Frühlingsanfang", "❀", "#16A34A"),
            ("summer", "Sommer", "Sommeranfang", "☀", "#D97706"),
        )
    else:
        defs = (
            ("spring", "Frühling", "Frühlingsanfang", "❀", "#16A34A"),
            ("summer", "Sommer", "Sommeranfang", "☀", "#D97706"),
            ("autumn", "Herbst", "Herbstanfang", "❧", "#EA580C"),
            ("winter", "Winter", "Winteranfang", "❄", "#0284C7"),
        )

    out: list[dict[str, Any]] = []
    for idx, (subkind, short_lbl, label, symbol, color) in enumerate(defs):
        utc_dt = _meeus_season_utc(year, idx)
        loc_dt = utc_dt.astimezone()
        hhmm = loc_dt.strftime("%H:%M")
        out.append(
            {
                "date": loc_dt.date(),
                "kind": "season",
                "subkind": subkind,
                "short_label": short_lbl,
                "label": label,
                "time_str": f"{hhmm} Uhr",
                "detail": f"Astronomischer {label} ({hhmm} Uhr)",
                "symbol": symbol,
                "color": color,
            }
        )
    _SEASON_CACHE[key] = out
    return out


def _collect_dst_in_tz(year: int, tz: Any | None = None) -> list[dict[str, Any]]:
    """Erkennt alle Sommer-/Winterzeitumstellungen eines Jahres in der Zeitzone (None = OS-Lokalzeit)."""

    def _local_midnight(d: date) -> datetime:
        if tz is None:
            return datetime(d.year, d.month, d.day, 0, 0).astimezone()
        return datetime(d.year, d.month, d.day, 0, 0, tzinfo=tz)

    def _to_tz(dt_utc: datetime) -> datetime:
        return dt_utc.astimezone() if tz is None else dt_utc.astimezone(tz)

    results: list[dict[str, Any]] = []
    cur = date(year, 1, 1)
    end_d = date(year, 12, 31)
    prev_off = _local_midnight(cur).utcoffset()
    while cur <= end_d:
        nxt = cur + timedelta(days=1)
        nxt_off = _local_midnight(nxt).utcoffset()
        if prev_off is not None and nxt_off is not None and nxt_off != prev_off:
            delta_min = int((nxt_off - prev_off).total_seconds() // 60)
            # Exakte Umstellungsstunde in UTC bestimmen
            day_start_utc = _local_midnight(cur).astimezone(timezone.utc)
            before_hhmm = ""
            after_hhmm = ""
            for step_min in range(0, 26 * 60, 15):
                probe_utc = day_start_utc + timedelta(minutes=step_min)
                probe_loc = _to_tz(probe_utc)
                if probe_loc.utcoffset() == nxt_off:
                    prev_loc = _to_tz(probe_utc - timedelta(minutes=1))
                    after_hhmm = probe_loc.strftime("%H:%M")
                    before_dt = prev_loc + timedelta(minutes=1)
                    before_hhmm = before_dt.strftime("%H:%M")
                    break
            hrs = abs(delta_min) // 60
            mins = abs(delta_min) % 60
            shift_txt = f"{hrs} Std." if mins == 0 else f"{hrs} Std. {mins} Min."
            time_span = f"{before_hhmm} → {after_hhmm} Uhr, " if (before_hhmm and after_hhmm) else ""
            if delta_min > 0:
                results.append(
                    {
                        "date": cur,
                        "kind": "dst",
                        "subkind": "dst_summer",
                        "short_label": "Sommerzeit",
                        "label": f"Zeitumstellung · Sommerzeit (+{shift_txt})",
                        "time_str": f"+{shift_txt}",
                        "detail": f"Zeitumstellung auf Sommerzeit ({time_span}+{shift_txt} vorstellen)",
                        "symbol": "↻",
                        "color": "#6366F1",
                    }
                )
            else:
                results.append(
                    {
                        "date": cur,
                        "kind": "dst",
                        "subkind": "dst_winter",
                        "short_label": "Winterzeit",
                        "label": f"Zeitumstellung · Winterzeit (−{shift_txt})",
                        "time_str": f"−{shift_txt}",
                        "detail": f"Zeitumstellung auf Winterzeit ({time_span}−{shift_txt} zurückstellen)",
                        "symbol": "↺",
                        "color": "#6366F1",
                    }
                )
        prev_off = nxt_off
        cur = nxt
    return results


def get_dst_transitions_for_year(year: int) -> list[dict[str, Any]]:
    """Liefert Zeitumstellungen (Sommer-/Winterzeit) fuer ein Jahr (lokale Zeitzone, Fallback Europe/Berlin)."""
    yr = int(year)
    cached = _DST_CACHE.get(yr)
    if cached is not None:
        return cached

    transitions = _collect_dst_in_tz(yr, tz=None)
    if not transitions:
        try:
            transitions = _collect_dst_in_tz(yr, ZoneInfo("Europe/Berlin"))
        except ZoneInfoNotFoundError:
            transitions = []
    _DST_CACHE[yr] = transitions
    return transitions


def get_calendar_markers_by_date(
    years: set[int] | list[int],
    show_dst: bool,
    show_seasons: bool,
    southern_hemisphere: bool = False,
) -> dict[date, list[dict[str, Any]]]:
    """Buendelt aktivierte Zeitumstellungs- und Jahreszeiten-Hinweise nach Datum."""
    if not show_dst and not show_seasons:
        return {}
    by_day: dict[date, list[dict[str, Any]]] = {}
    for yr in sorted(set(int(y) for y in years)):
        if show_dst:
            for m in get_dst_transitions_for_year(yr):
                by_day.setdefault(m["date"], []).append(m)
        if show_seasons:
            for m in get_seasons_for_year(yr, southern_hemisphere=southern_hemisphere):
                by_day.setdefault(m["date"], []).append(m)
    return by_day

