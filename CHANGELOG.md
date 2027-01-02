# Changelog

Alle wesentlichen Änderungen an **clockenstein-ng** werden in dieser Datei dokumentiert.

Das Format orientiert sich an [Keep a Changelog](https://keepachangelog.com/de/1.1.0/),
und dieses Projekt folgt [Semantic Versioning](https://semver.org/lang/de/).

## [Unreleased]

## [1.29.1] - 2027-01-02

### Behoben
- **Notizen-Symbolleiste ohne Scrollbalken & einzeiliges Layout (GTK3 & Web-Vorschau):** Das überbreite Theme-Padding und der horizontale Scrollbalken der GTK3-Formatierungsleiste wurden entfernt, sodass alle 21 Markdown-Icons inkl. Fußnote (`*`) sauber und unbeschnitten in einer Zeile neben *Schreiben / Geteilt / Vorschau* sitzen; in der Web-Vorschau bleibt der Ansichts-Umschalter durch kompaktere Icon-Buttons und `ml-auto` sauber rechts ausgerichtet (`theme.py`, `notes_workspace.py`, `NotesWorkspace.tsx`).
- **Einheitliche Aktions-Icons & Kalender-Picker für Tagesjournal-Datum (GTK3):** *Anheften*, *Favorit* (mit goldenem Stern-Icon) und *Löschen* nutzen nun dieselben modernen Lucide-Icons wie in der Web-Vorschau; das Journaldatum-Feld erhielt einen verknüpften Kalender-Popover-Button (*Heute* / *Leeren*) (`notes_markdown.py`, `notes_workspace.py`, `theme.py`).

## [1.29.0] - 2027-01-01

### Hinzugefügt
- **Vollständige Nextcloud-Notes-Markdown-Unterstützung (GTK3 & Web-Vorschau):** Überschriften `H1`–`H6` (ATX & Setext), verschachtelte Inline-Formatierungen (**Fett**, *Kursiv*, ***Fett+Kursiv***, ~~Durchgestrichen~~, `<u>` Unterstrichen, `==` / `<mark>` Hervorheben, `^` / `<sup>` Hochgestellt, `~` / `<sub>` Tiefgestellt, Inline-Code `` ` `` / `` `` ``, `<kbd>`, Inline- & Block-Mathe `$` / `$$`, Backslash-Escapes, `<br>`), GFM-Tabellen mit Spaltenausrichtung, verschachtelte Aufzählungen, nummerierte Listen und interaktive Checklisten, Codeblöcke (` ``` ` & `~~~`) mit Sprachanzeige und Kopier-Button, verschachtelte Zitate sowie Nextcloud-/GFM-Hinweisboxen (`> [!NOTE]`, `TIP`, `IMPORTANT`, `WARNING`, `CAUTION`), klappbare `<details><summary>`-Bereiche (inkl. klickbarer Checklisten darin), Bilder (`![alt](url)`), Referenz-Links, Autolinks und Fußnoten (`[^1]`).
- **Modernes Lucide-Iconset & intelligente Formatierungs-Symbolleiste (GTK3 & Web-Vorschau):** Die Text-Toolbar in den Notizen wurde durch eine gruppierte, moderne Lucide-Vektor-Symbolleiste mit `H1`–`H6`-Auswahlmenü, einheitlichen Ansichts-Icons (*Schreiben*, *Geteilt*, *Vorschau*), automatischer Dark-/Light-Theme-Einfärbung unter GTK3, intelligenter Auswahl-Umschließung sowie Tastaturkürzeln (`Strg+B/I/U/K/E`, `Strg+Umschalt+X/H`, `Tab`/`Umschalt+Tab`) ersetzt (`notes_markdown.py`, `notes_workspace.py`, `theme.py`, `contactsNotesUtils.ts`, `NotesWorkspace.tsx`).

## [1.28.3] - 2027-01-01

### Geändert
- **Einheitliches GTK3-Theme, Navigation & Kopfzeilen (GTK3 & Web-Vorschau):** Aktive Navigationspunkte in der Seitenleiste sowie aktive Tab-, Filter- und Ansichts-Umschalter (*Woche*, *Offen*, *Tagesjournal*, *Geteilt*, *Anheften*, *Favoriten*) nutzen nun ein dezentes Smaragd-Highlight statt grellem Mint-Y-Dark-Blau; *Wetter* sitzt in Seitenleiste von GTK3 und Web an derselben Position; doppelte Modul-Überschriften in *Aufgaben & Zeitblockung*, *Wecker & Fokus-Timer* sowie *Weltzeituhr & Zeitzonen-Planer* wurden entfernt (`theme.py`, `app.py`, `workspaces.py`, `TasksWorkspace.tsx`, `ClocksWorkspace.tsx`, `WorldClockWorkspace.tsx`, `App.tsx`).
- **Adressbuch & Notizen — Spaltenabstände, Proportionen & Wortzählung (GTK3 & Web-Vorschau):** Beide Module verwenden nun eine einheitliche 320-px-Listenbreite und 12 px Spaltenabstand ohne zusammenklebende Rahmen; im Adressbuch wurde die Detailkarte auf eine angenehme Lesebreite begrenzt, linke Kanten bündig ausgerichtet und Zeilenabstände gestrafft; in den Notizen erhalten Split-Editor und Vorschau konsistente Rahmen und 12 px Trennabstand, kontrastreichere Dark-Mode-Checkboxen, ausgewogene Metadaten-Abstände und eine bereinigte Wortzählung ohne reine Markdown-Syntax-Tokens (`contacts_workspace.py`, `notes_workspace.py`, `contacts_notes_io.py`, `contactsNotesUtils.ts`, `NotesWorkspace.tsx`).
- **Aufgaben, Deck Kanban, Wecker & Weltzeit (GTK3):** Ausgewogenes 4-Spalten-Formulargrid mit Kalender-Popover und deaktiviertem Erstellen-Button bei leerem Titel in *Aufgaben*; klar hervorgehobene überfällige/bald fällige Karten, dezenteres Bearbeiten-Icon und bereinigter Seitenleisten-Footer in *Deck Kanban*; Abschnittsüberschrift mit Aktiv-Zähler, sauberer Leerzustand, Feld-Beschriftungen, Signalton-Auswahl inkl. *Ton vorhören* und besser sichtbarer Fokus-Fortschrittsbalken in *Wecker & Fokus-Timer*; Überschrift *Meeting-Zeit simulieren*, Skalenbeschriftung, Smaragd-Regler, Trennlinien und Dark-Mode-Statusfarben in *Weltzeituhr* (`workspaces.py`, `deck_workspace.py`, `board_view.py`).

### Behoben
- **Zentrale Dark-Mode-Erkennung & Wetter-/Kalender-Kontrast (GTK3):** Eine zentrale `is_dark_theme`/`theme_accent_hex`-Erkennung in `theme.py` (auch für noch nicht realisierte Hintergrund-Renderings) behebt dunkelblaue Regen- und Statuswerte im Dark-Theme in Wochenkalender, 24-Stunden- und 7-Tage-Vorhersage; Wetterwarnungen erscheinen als kontrastreiche Warnkarten (Bernstein/Orange/Rot); Böen werden mit Einheit (`Böen … km/h`), `O₃`/`NO₂` sauber tiefgestellt, der 24h-Streifen mit sichtbarem Scrollhinweis und die Sonntag-Kopfzeile ohne Abschneiden neben dem Einklapp-Pfeil dargestellt (`theme.py`, `weather.py`, `calendar_views.py`).

## [1.28.2] - 2027-01-01

### Geändert
- **Kontextabhängiger Haupt-Button oben links (GTK3 & Web-Vorschau):** Der grüne Haupt-Button in der Kopfzeile wechselt nun automatisch je nach aktivem Modul auf **„+ Neuer Kontakt“** im Adressbuch, **„+ Neue Notiz“** in den Notizen und **„+ Neuer Termin“** in den übrigen Bereichen; die doppelten grünen Buttons in den inneren Modul-Kopfzeilen wurden entfernt (`app.py`, `contacts_workspace.py`, `notes_workspace.py`, `App.tsx`, `ContactsWorkspace.tsx`, `NotesWorkspace.tsx`).

### Behoben
- **Notizen-Split-Ansicht & fehlende Fußzeile (GTK3):** Die geteilte Markdown-Ansicht (`Gtk.Paned`) teilt Editor und Vorschau nun beim Öffnen exakt 50/50 (Mindestbreite 240 px, umgebrochene Vorschau-Labels) statt den Editor auf ~120 px zusammenzudrücken. Außerdem wurde die Fußzeile mit Checklisten-Fortschritt und Wortzahl ergänzt (`notes_workspace.py`).
- **Listen-Auswahlkontrast & native Icons im Dark-Theme (GTK3):** Die grellblaue Mint-Y-Dark-Standardmarkierung in den Kontakt- und Notizlisten wurde durch eine dezente Smaragd-Markierung mit klarem Kontrast für Untertitel, Avatare und aktive Favoritensterne ersetzt; das rote Pin-Emoji wurde durch ein natives symbolisches `view-pin-symbolic`-Icon abgelöst (`theme.py`, `notes_workspace.py`, `contacts_workspace.py`).
- **Metadaten, Markdown-Vorschau & Adressbuch-Details (GTK3 & Web-Vorschau):** Das Kategorie-Feld in den Notizen nutzt eine kompakte Breite zugunsten des Tag-Felds; die Vorschau unterstützt nun Trennlinien (`---`), sichere Inline-Links (`[Text](https://...)`), ungeschlossene Codeblöcke und sauber formatierte Zitate; im Adressbuch wurde die doppelte Überschrift entfernt, Feldbezeichnungen und Trennlinien geglättet, Webseiten/E-Mails direkt öffenbar gemacht und Kopier-Buttons im Web ergänzt (`notes_workspace.py`, `contacts_workspace.py`, `ContactsWorkspace.tsx`, `NotesWorkspace.tsx`).

## [1.28.1] - 2027-01-01

### Behoben
- **Flackern in Notizen & Adressbuch (GTK3):** Eine unbeabsichtigte 300-ms-Aktualisierungs- und Speicherschleife wurde behoben, die beim Aktualisieren der Notizquellen-Auswahl (`note_source_combo`) ausgelöst wurde und beide Module fortlaufend neu aufgebaut hat (`notes_workspace.py`, `contacts_workspace.py`, `app.py`).
- **Stabile Listen-, Detail- und Editor-Ansicht (GTK3):** Filter-Auswahlfelder, Kontakt-/Notizlisten und Detailansichten werden nur noch bei tatsächlichen Datenänderungen neu aufgebaut; Scrollposition, Auswahl und geöffnete Eingabemasken bleiben erhalten, und das Tippen in Notizen speichert im Hintergrund ohne kompletten Seiten-Neuaufbau (`persist_quiet`).

## [1.28.0] - 2027-01-01

### Hinzugefügt
- **Adressbuch-Modul (GTK3 & Web-Vorschau, standardmäßig aus):** Eigenständige Kontaktverwaltung mit Master-Detail-Ansicht, Gruppen/Kategorien, Favoriten, A–Z-Sortierung, Mehrfach-E-Mail-/Telefon-/Adressfeldern, Geburtstag, Webseite, Notizen, 1-Klick-Kopieren, **vCard 3.0/4.0 (`.vcf`)-Import/Export** sowie **Nextcloud-CardDAV-Zwei-Wege-Synchronisation** (inkl. automatischer Adressbuch-Erkennung und Passwort-Ablage im Linux-Schlüsselbund). Über die Einstellungen unabhängig zuschaltbar.
- **Notizen- & Tagesjournal-Modul (GTK3 & Web-Vorschau, standardmäßig aus):** Kombiniertes Markdown-Notizmodul mit Kategorien, Tags, Anheften/Favoriten, Volltextsuche, sicherer Live-Vorschau mit direkt anklickbaren Checklisten (`- [ ]` / `- [x]`), umschaltbarem **Tagesjournal** inkl. *Heutige Tagesnotiz*, **Markdown (`.md`) + YAML-Frontmatter Import/Export** sowie **Nextcloud Notes REST API v1 Zwei-Wege-Synchronisation**. Über die Einstellungen unabhängig zuschaltbar.

## [1.27.0] - 2027-01-01

### Hinzugefügt
- **Schaltjahr-Zeile im Jahreskalender (GTK3 & Web-Vorschau):** Neue Hinweiszeile direkt über dem Jahreskalender, wenn das angezeigte Jahr ein Schaltjahr ist (inkl. Schnellzugriff auf den 29. Februar). Über die Einstellungen (`Schaltjahr-Hinweis im Jahreskalender anzeigen`) ein- und ausschaltbar, standardmäßig deaktiviert.
- **Zeitumstellungen & Jahreszeiten in allen Kalenderansichten (GTK3 & Web-Vorschau):** Optionale Hinweise für Sommer-/Winterzeit-Umstellungen sowie astronomische Jahreszeitenanfänge (Frühlings-, Sommer-, Herbst- und Winteranfang inkl. Hemisphären-Berücksichtigung) in Jahres-, Monats-, Wochen-, Tages- und Agenda-Ansicht. Beide Optionen sind unabhängig über die Einstellungen ein- und ausschaltbar (`Zeitumstellungen im Kalender anzeigen` & `Jahreszeiten im Kalender anzeigen`), standardmäßig deaktiviert.

## [1.26.2] - 2027-01-01

### Sicherheit
- **Wetter- & Radar-Netzwerkclient (GTK3 & Web-Vorschau):** Strikte HTTPS-URL-Validierung, RainViewer-Host-Allowlist (`*.rainviewer.com`) und Pfadprüfung gegen Traversal sowie feste Byte-Obergrenzen beim blockweisen Auslesen aller HTTP-Antworten (`weather.py`, `WeatherRadarCard.tsx`).
- **Deck-Plugin-Manager (GTK3):** Benutzer-Plugin-Ordner wird restriktiv (`0o700`) angelegt; externe `.py`-Plugins werden vor dem Laden auf Eigentümerschaft, Gruppen-/Welt-Schreibrechte und ausbrechende Symlinks geprüft (`deck_workspace.py`, `deck_kanban/plugins/manager.py`).

### Behoben
- **Hintergrund-Daemon & `store.json` (GTK3):** Interprozess-Dateisperre (`fcntl.flock`) + atomares Aktualisieren (`update_store_atomic`), gezieltes Zusammenführen von `weather_seen_alerts` ohne Verlust paralleler GUI-Änderungen, Fehler-Abfangen in der Daemon-Schleife und 48-Stunden-Bereinigung der `fired`-Erinnerungsmenge (`storage.py`, `daemon.py`).
- **CalDAV-Hintergrund-Sync (GTK3):** Verlustfreier Delta-Abgleich schützt während des Syncs lokal erstellte/geänderte Termine, Aufgaben (`sync_dirty`) und `pending_deletes` vor Überschreiben (`sync.py`, `app.py`).
- **Deck-Offline-Cache (GTK3):** Echte SQLite-Transaktionen (`BEGIN IMMEDIATE`/`COMMIT`/`ROLLBACK`) inkl. `busy_timeout`, atomare Spaltengruppen-Speicherung und Bereinigung serverseitig gelöschter Geister-Boards (`deck_kanban/core/cache.py`, `sync_engine.py`).
- **Timer-, Callback- & CSS-Lifecycle (GTK3):** Zuverlässiges Entfernen aller `GLib`-Timer, `_alive`-Schutz für asynchrone Callbacks, referenzgezählte `Gtk.CssProvider`-Deregistrierung und Drag-Timer-Cleanup beim Zerstören von Fenstern/Widgets (`app.py`, `deck_workspace.py`, `board_view.py`, `workspaces.py`).
- **Absturzsichere `localStorage`-Zugriffe (Web-Vorschau):** Zentrale Storage-Helfer (`storageUtils.ts`) mit Fehlerbehandlung und automatischer Wetter-Cache-Freigabe bei `QuotaExceededError`.

### Verbessert (Performance)
- **Asynchrone Desktop-Benachrichtigungen (GTK3 & Daemon):** Nicht-blockierender Versand von `notify-send` in begrenzten Hintergrund-Threads mit 3-Sekunden-Timeout und sauberem Prozess-Cleanup (`daemon.py`).
- **Kalender-Minutentakt & Jahresansicht (GTK3):** Leichter Minutentakt (`tick_minute()`) ohne unnötigen Full-Rebuild (nur `queue_draw()` der Zeitlinie bzw. Neurendern bei Mitternacht) sowie Einmal-Expansion der Jahresansicht über `get_range_instances()` (`ics.py`, `storage.py`, `calendar_views.py`, `app.py`).
- **RRULE-Iterationsgrenzen (GTK3 & Web-Vorschau):** Sicherheits-Obergrenzen für Schleifen-Iterationen, `COUNT`, extreme Intervalle und Jahresüberläufe schützen vor Blockaden durch pathologische `.ics`-Regeln (`ics.py`, `dateUtils.ts`).
- **Wetterradar-Kacheln & Redraws (GTK3 & Web-Vorschau):** 30-Sekunden-Cooldown mit automatischem Nachladen statt dauerhafter Negativ-Cache-Einträge, begrenzter 4-Worker-`ThreadPoolExecutor` in GTK3 und `requestAnimationFrame`-gebündeltes Canvas-Neuzeichnen im Web-Client (`weather.py`, `WeatherRadarCard.tsx`).

## [1.26.1] - 2026-12-31

### Behoben
- **GTK3-Absturz/Warnung beim Ansichts- oder Einstellungswechsel (`calendar_views.py`):** Der `GLib.idle_add`-Scroll-Callback in der Wochen-/Tagesansicht (sowie die Idle-Callbacks für Jahresansicht und Dialog-Revealer) werden beim Zerstören des Widgets nun sauber per `GLib.source_remove` abgebrochen und prüfen `in_destruction()` sowie `vadj is not None`, sodass `gtk_range_get_adjustment: assertion 'GTK_IS_RANGE (range)' failed` und `AttributeError: 'NoneType' object has no attribute 'set_value'` nicht mehr auftreten.

## [1.26.0] - 2026-12-31

### Hinzugefügt
- **Optionale Mondphasen im Monatskalender (GTK3 & Web-Vorschau):**
  - Neuer Schalter **„Mondphasen im Monatskalender anzeigen“** in den Einstellungen (*Erscheinungsbild → Kernarbeitszeit & Kalender-Optionen*), standardmäßig **deaktiviert** (`false`).
  - Bei Aktivierung wird in der oberen rechten Ecke jeder Tageszelle im Monatskalender ein präzises Mondphasen-Symbol mit Beleuchtungsanteil, Hemisphären-Ausrichtung (Nord-/Südhalbkugel nach Standard-Wetterort) und Tooltip (Phase & Beleuchtung in %) angezeigt.

## [1.25.1] - 2026-12-31

### Geändert
- **Kanban-Spaltenhintergrund an linke Seitenleiste angeglichen (GTK3 & Web-Vorschau):** Die Spalten im Kanban-Board (inklusive geparkter Spalten) verwenden nun exakt dieselbe Hintergrundfarbe wie die linke Seitenleiste (`@theme_base_color` in GTK3 bzw. `bg-white dark:bg-[#111821]` in der Web-Vorschau) bei klar abgegrenzten Kartenrändern im Hell- und Dunkelmodus.

## [1.25.0] - 2026-12-31

### Hinzugefügt
- **Vertikales Stapeln von Wetter-Modulen innerhalb einer Spalte (GTK3 & Web-Vorschau):**
  - Das Wetter-Raster unterstützt nun echte verschachtelte Spaltenstapel (`Zeile → Spalte → vertikale Kacheln`), rückwärtskompatibel zu bestehenden Layouts.
  - Zieht man eine Kachel auf die obere oder untere Mitte einer anderen Kachel, öffnet sich eine smaragdgrüne Platzhaltefläche („In dieser Spalte platzieren“), um 2–3 Module untereinander in derselben Spalte anzuordnen, während benachbarte Spalten derselben Zeile (z. B. ein allein stehendes Niederschlagsradar) sich automatisch auf die volle Zeilenhöhe strecken.
  - Ziehen an den linken/rechten Rand legt weiterhin eine neue Spalte daneben an; Ziehen in den Zeilenabstand bzw. an den obersten/untersten Zeilenrand erzeugt eine eigene Zeile.

## [1.24.3] - 2026-12-31

### Behoben
- **„+ Ort hinzufügen“ in der GTK3-Wetter-Seitenleiste:** Durch `set_no_show_all(True)` auf dem Suchpanel blieben dessen Eingabefeld und Buttons beim Aufruf von `show_all()` unsichtbar; `_on_toggle_search` hebt `no_show_all` nun beim Öffnen gezielt auf, sodass sich die Ortssuche sofort öffnet und fokussiert wird.
- **UV-Index & Mondphase für weltweite Standorte (z. B. Rio de Janeiro, GTK3 & Web-Vorschau):**
  - Open-Meteo `models=icon_seamless` liefert weltweit keine UV-Werte (`null` → `0.0`); die Abfrage nutzt nun `best_match` (automatisch DWD ICON in Europa + vollständiger globaler UV-Index und Tagesmaximum) sowie Ortszeit statt lokaler Rechnerzeit für UV, Tageslicht-Fortschritt und 24-Stunden-Streifen.
  - Die Mondphase berücksichtigt nun Nord- und Südhalbkugel: Für Orte südlich des Äquators (wie Rio de Janeiro) wird die beleuchtete Mondscheibe korrekt spiegelverkehrt dargestellt und mit „Südhalbkugel“ ausgewiesen.
- **Einheitliche Stern-Ausrichtung in der Ortsliste (GTK3 & Web-Vorschau):** Der farbige Stern (`★`) des Standardorts sitzt nun an exakt derselben rechten Position vor dem Entfernen-Button wie die Sterne (`☆`) aller übrigen Orte.

## [1.24.2] - 2026-12-31

### Behoben
- **Nextcloud Deck Fälligkeits-Benachrichtigungen (`due_date_notifier`):** `DeckKanbanPage` leitet nun `send_notification` und `withdraw_notification` thread-sicher über `GLib.idle_add` an die `Gtk.Application`/`Gio.Application` weiter, sodass `on_sync_complete` keinen `AttributeError` (`'DeckKanbanPage' object has no attribute 'send_notification'`) mehr auslöst. Zudem überspringt das Plugin bereits erledigte oder archivierte Karten und nutzt bei Bedarf `Gio.Application.get_default()` als Fallback.

## [1.24.1] - 2026-12-31

### Behoben
- **Wetterradar-Kartenkacheln ohne API-Schlüssel (GTK3 & Web-Vorschau):** CARTO-Basiskarten lieferten ein „API-KEY-Required“-Wasserzeichen und wurden durch schlüsselfreie Kartenkacheln ersetzt: **OpenStreetMap DE** im Light-Theme sowie **Esri World Dark Gray Base + Reference** (mit kontrastreichen Ortsbeschriftungen über dem Niederschlags-Overlay) im Dark-Theme.

## [1.24.0] - 2026-12-31

### Hinzugefügt
- **Interaktives Niederschlagsradar in der Wetteransicht (GTK3 & Web-Vorschau):**
  - Neues frei verschiebbares Wettermodul „Niederschlagsradar“ mit Live-Radardaten über RainViewer (letzte 2 Stunden in 10-Minuten-Schritten) auf einer theme-angepassten Karte (CARTO Dark Matter im Dark-Theme, CARTO Voyager im Light-Theme).
  - Interaktive Kartensteuerung mit Verschieben per Maus, Doppelklick-Zoom, `+`/`−`-Zoomstufen (mit nahtlosem Radar-Overzoom), Standort-Pin inklusive Ortsname und Zentrieren-Button.
  - Animierte Zeitleiste mit „Abspielen / Pause“, Zeitstrahl-Regler, Live-Zeitstempel und Niederschlagsintensitäts-Legende (Leicht bis Stark / Hagel).

## [1.23.0] - 2026-12-30

### Hinzugefügt & Verbessert
- **Kanban-artige Platzhalteflächen beim Drag-and-Drop in der Wetteransicht (GTK3 & Web-Vorschau):** Beim Verschieben einer Wetter-Kachel öffnet sich nun dynamisch genau an der aktiven Zielposition eine gestrichelte smaragdgrüne Platzhaltefläche (Spalten-Platzhalter daneben oder Zeilen-Platzhalter darüber/darunter) und schiebt benachbarte Karten flüssig beiseite — identisch zum Kanban-Board und ohne unnötige No-Op-Slots.
- **Visuelle Angleichung von GTK3-App & Web-Vorschau (insbesondere Dark-Theme):**
  - Ziehgriffe (`⋮⋮`) sitzen in allen fünf Wetterkarten einheitlich oben rechts; der Ortsname in „Aktuelles Wetter“ schließt linksbündig ab.
  - Kontraststarke Dark-Theme-Akzentfarben in GTK3 (u. a. helles Himmelblau `#38BDF8` für Regenwahrscheinlichkeiten und helles Smaragdgrün `#34D399` für Status-Badges) sowie dunkel-angepasster Marker-Ring auf den EAQI- und UV-Farbskalen.
  - Proportionales 12-Spalten-Raster in der 7-Tage-Vorhersage (kein überbreiter Temperaturbalken mehr), feinere Werte-Hierarchie bei den Kennzahlen, dezente Overlay-Scrollbar im 24-Stunden-Streifen und konsistentes heutiges UV-Tagesmaximum (`Max ≥ Aktuell`).

## [1.22.0] - 2026-12-30

### Hinzugefügt & Verbessert
- **Frei verschiebbare Spalten & Zeilen in der Wetteransicht (GTK3 & Web-Vorschau):** Alle fünf Wetterbereiche (Aktuelles Wetter, Sonne & UV-Index, Luftqualität & Pollenflug, Stündliche Vorhersage, 7-Tage-Vorhersage) lassen sich per Maus (Drag-and-Drop) beliebig neu anordnen.
- **Explizite `column-gap`- und `row-gap`-Ablagezonen:** Beim Ziehen erscheinen hervorgehobene Ablagezonen zwischen/neben Spalten (`column-gap`) sowie oberhalb, zwischen und unterhalb von Zeilen (`row-gap`), sodass Karten sowohl nebeneinander in einer Zeile als auch als eigene Zeile platziert werden können.
- **Automatische Breiten- und Höhenanpassung + Speicherung:** Spalten innerhalb einer Zeile teilen sich die verfügbare Breite und strecken sich auf eine einheitliche Zeilenhöhe; interne Raster (Kennzahlen, Pollenflug, 7-Tage-Vorhersage) passen sich automatisch an die Spaltenanzahl an. Die benutzerdefinierte Anordnung bleibt gespeichert und lässt sich in der Seitenleiste per Klick auf „Standard-Anordnung“ zurücksetzen.

## [1.21.0] - 2026-12-30

### Hinzugefügt & Verbessert
- **Ortsverwaltung in der Wetter-Seitenleiste (GTK3 & Web-Vorschau):** In der Wetteransicht werden die Mini-Kalender in der linken Seitenleiste ausgeblendet; stattdessen sitzen dort nun übersichtlich die gespeicherten Orte inklusive „Aktualisieren“, „Stand …“-Zeitstempel und „+ Ort hinzufügen“ mit integrierter Ortssuche.
- **UV-Index-Farbskala mit beweglichem Marker (GTK3 & Web-Vorschau):** Zeigt im Bereich „Sonne & UV-Index“ eine durchgängige WHO-Farbskala von „Niedrig“ (Grün) über „Hoch“ (Orange) bis „Extrem“ (Violett) mit beweglichem Marker für den aktuellen UV-Wert sowie optionaler Tagesmaximum-Markierung.

## [1.20.1] - 2026-12-30

### Behoben
- **GTK3-Startabsturz (`Speicherzugriffsfehler`) behoben:**
  - Direkten `import cairo`- und `cairo.LinearGradient`-Aufruf aus `clockenstein_ng/weather.py` entfernt und den Farbverlauf der Luftqualitäts-Skala rein über den GTK-Zeichenkontext gerendert (vermeidet pycairo/gi-cairo-ABI-Konflikte unter Python 3.12); zusätzlich Schutzprüfungen gegen leere Zeichenflächen (`width/height <= 0`) ergänzt.
  - Scrollbar-Breitenausgleich in der Wochen-/Tagesansicht (`clockenstein_ng/calendar_views.py`) über ein destroy-sicheres `GLib.idle_add` entkoppelt, sodass beim Neuaufbau oder Schließen keine `set_size_request`-Aufrufe mehr synchron in `size-allocate`/`hide` oder auf bereits zerstörte Widgets laufen.
  - `WebKit2 4.1` in `clockenstein_ng/deck_kanban/ui/gtk3/card_dialog.py` wird nun erst bei Bedarf beim Öffnen eines Deck-Karten-Dialogs geladen statt beim Anwendungsstart.
- **Python-3.12-`SyntaxWarning` behoben:** Ungültige Escape-Sequenzen `\/` in `clockenstein_ng/deck_kanban/ui/gtk3/card_dialog.py` (Zeilen 64–65) korrekt maskiert.

## [1.20.0] - 2026-12-30

### Hinzugefügt & Verbessert
- **Luftqualitäts-Farbskala mit beweglichem Wert-Marker (GTK3 & Web-Vorschau):** Zeigt eine durchgängige Farbskala von „Sehr gut“ (Grün) über „Mäßig“ (Gelb/Amber) bis „Sehr schlecht“ (Rot), auf der sich der aktuelle EAQI-Wert dynamisch per Marker positioniert.
- **Hover-Hilfetexte für Abkürzungen im Wettermodul (GTK3 & Web-Vorschau):** Beim Überfahren mit der Maus zeigen `EAQI`, `PM2.5`, `PM10`, `O₃`, `NO₂`, `UV-Index`, `hPa`, `H / T`, `mm`, `km/h` & Windrichtungen, `DWD ICON` sowie die Pollenwerte verständliche deutschsprachige Erläuterungen als Tooltip an.

## [1.19.0] - 2026-12-30

### Hinzugefügt & Verbessert
- **Mondphasen in „Sonne & UV-Index“ (GTK3 & Web-Vorschau):** Zeigt für den aktuellen bzw. gewählten Vorhersagetag eine präzise astronomische Mondphasen-Vektorgrafik (Cairo in GTK3, SVG in der Web-Vorschau), die deutsche Phasenbezeichnung, den Beleuchtungsgrad in Prozent sowie den Countdown zum nächsten Voll- oder Neumond.
- **Größere Wetter-Icons im Wettermodul (GTK3 & Web-Vorschau):** Aktuelles Haupt-Icon, Sonnenauf-/-untergangs- und UV-Symbole sowie alle Icons in der 24h-Stunden- und 7-Tage-Vorhersage wurden deutlich vergrößert.

## [1.18.1] - 2026-12-30

### Behoben & Verbessert
- **Kalender-Spaltenausrichtung (GTK3):** Die vertikale Trennlinie in der Wochen- und Tages-Kopfzeile liegt nun wieder am äußeren Rand jeder Tagesspalte statt zwischen Wochentag und Wetteranzeige. Kopfzeile und Ganztägig-Leiste nutzen exakt homogene `Gtk.Grid`-Spalten inklusive dynamischem Breitenausgleich für die vertikale Scrollleiste und die linke Zeitachse.
- **Größere Wetter-Icons im Kalender (GTK3 & Web-Vorschau):** Wetter- und Warnsymbole in der Monats-, Wochen- und Tagesansicht wurden vergrößert; die Regenwahrscheinlichkeit wird in der Wochen-/Tages-Kopfzeile kompakt unter der Temperatur gestapelt.
- **Paketierung (`meson.build` & Rechte):** `clockenstein_ng/weather.py` in `meson.build` für `.deb`-Pakete ergänzt sowie Ausführungsrechte (`+x`) für `install.sh`, `debian/rules` und die Starter in `bin/` wiederhergestellt.

## [1.18.0] - 2026-12-30

### Hinzugefügt & Verbessert
- **Wettermodul (GTK3 & Web-Vorschau):**
  - Kostenlose, schlüssellose Wetterdaten über Open-Meteo (DWD ICON-Modell), Luftqualität & Pollenflug sowie DWD-Unwetterwarnungen (Bright Sky mit WMO-Fallback) inklusive nativer Desktop-Benachrichtigungen über `clockenstein-ng-agent`.
  - Aktuelles Wetter mit Bewölkungsgrad, 3-spaltiger Kopfbereich („Aktuell“, „Sonne & UV-Index“ mit Tageslichtbalken, „Luftqualität & Pollenflug“ mit 4 Schadstoff-Karten), 24h-Stundenprognose als Mini-Karten mit „Jetzt“-Hervorhebung, blauen Regenbalken und sauberem Scrollbalken-Abstand sowie 7-Tage-Prognose mit Zeilentrennern und proportionalen Min-Max-Temperaturbalken.
  - Verwaltung mehrerer Standorte mit Standard-Standort, kompakte Wetter-Vorschau in der Kalenderansicht sowie scharfe, farbige Cairo-Vektor-Wettericons in GTK3 (ohne fehlerhafte System-Emojis).
  - Per Standard deaktiviert (`modules.weather: false`); bei Aktivierung erscheint automatisch ein eigener Reiter „Wetter“ in den Einstellungen.
- **Einheitliche Toggle-Schalter in den Einstellungen (GTK3 & Web-Vorschau):** Alle Checkboxen in den Einstellungsreitern wurden durch moderne Toggle-Schalter (`Gtk.Switch` bzw. barrierefreie Switch-Komponenten) ersetzt.

## [1.17.0] - 2026-12-30

### Hinzugefügt & Verbessert
- **Nextcloud Deck Kanban (GTK3 & Web-Vorschau):**
  - Vollständige farbliche Angleichung der Kanban-Oberfläche (Boards, Listen, Karten, Badges, Aktionen) an das Design- und Smaragdgrün-Farbsystem von `clockenstein-ng`.
  - In der Deck-Ansicht werden die Mini-Kalender in der linken Seitenleiste ausgeblendet und stattdessen die komplette Board-Spalte inklusive aller Board-Aktionen dorthin verschoben.

## [1.16.0] - 2026-12-23

### Hinzugefügt
- **RFC-5545-Einladungen & Anhänge für Nextcloud (GTK3 & Web-Vorschau):**
  - **Organisator & Teilnehmer (`ORGANIZER`, `ATTENDEE`):** Natives Parsen, Bearbeiten und Exportieren von `ORGANIZER` (`CN`, `mailto:...`) sowie `ATTENDEE`-Listen inklusive `CN`, `ROLE`, `PARTSTAT` (`NEEDS-ACTION` / `ACCEPTED` / `TENTATIVE` / `DECLINED` / `DELEGATED`), `RSVP`, `CUTYPE` und verlustfreiem Erhalt unbekannter Parameter (`SCHEDULE-STATUS`, `SENT-BY`, `X-*` u. a.).
  - **Eigene Teilnahme-Antwort (`PARTSTAT`):** Wenn das eigene Kalenderkonto in der Teilnehmerliste steht, bieten Termin-Editor (GTK3 & Web) direkte Ein-Klick-Schaltflächen (`Zusagen` / `Vielleicht` / `Ablehnen`) sowie eine kompakte Teilnehmerverwaltung zum Hinzufügen, Entfernen und Status-Ändern.
  - **Anhänge (`ATTACH` auf `VEVENT` & `VTODO`):** Natives Parsen, Anzeigen, Hinzufügen, Entfernen und Exportieren von Dateilinks (`FMTTYPE`, `FILENAME`, sichere `http(s)://`-Links öffnen) in Termin- und Aufgaben-Editoren, kompakte Anhang-Anzeige in der Aufgabenliste sowie verlustfreies Durchreichen eingebetteter `VALUE=BINARY`-Anhänge.

## [1.15.0] - 2026-12-23

### Hinzugefügt & Verbessert
- **RFC-5545-Metadaten & Sync-Hygiene für Nextcloud (GTK3 & Web-Vorschau):**
  - **Kategorien (`CATEGORIES`), Sichtbarkeit (`CLASS`), Verfügbarkeit (`TRANSP`), `URL` & `RESOURCES`:** Termine (`VEVENT`) und Aufgaben (`VTODO`) parsen, verwalten und exportieren diese Felder nun nativ (inkl. Escaping von Kommas `\,`, Zusammenführen mehrerer `CATEGORIES`/`RESOURCES`-Zeilen und nahtloser Migration aus älteren `extra_ics_lines` ohne Duplikate).
  - **Konfliktfreie „Frei“-Termine (`TRANSP:TRANSPARENT`):** Als „Frei“ markierte Termine lösen in GTK3 und Web-Vorschau keine Zeitkonflikt-Warnungen mehr aus und blockieren nicht die automatische Zeitblockung offener Aufgaben.
  - **Gezielte UI-Felder & sichere Links:** Termin- und Aufgaben-Editoren bieten kompakte Felder für Sichtbarkeit, Verfügbarkeit (bei Terminen), Kategorien/Tags, Ressourcen sowie URLs mit sicherer `http(s)://`-Prüfung und direkter Öffnen-Schaltfläche; die Aufgabenliste zeigt Tags, Vertraulichkeit, Ressourcen und klickbare Links kompakt an.
  - **Automatische Sync-Hygiene (`SEQUENCE`, `CREATED`, `LAST-MODIFIED`):** Beim Erstellen, Bearbeiten, Verschieben, Duplizieren und Abhaken von Terminen und Aufgaben wird `SEQUENCE` automatisch erhöht (`0` bei Neu-Anlage, `+1` bei Änderung), `CREATED` initialisiert bzw. unverändert erhalten und `LAST-MODIFIED` auf den aktuellen UTC-Zeitstempel gesetzt.

## [1.14.0] - 2026-12-23

### Hinzugefügt
- **Erweiterte `VALARM`-Engine für `VEVENT` & `VTODO` (GTK3, Hintergrund-Daemon & Web-Vorschau):**
  - **Mehrfach-Erinnerungen & Aufgaben-Alarme:** Termine und Aufgaben unterstützen nun beliebig viele strukturierte `VALARM`-Blöcke (`alarms[]`) inklusive nahtloser Migration bestehender `reminder_minutes`- und Roh-`VALARM`-Einträge ohne Duplikate.
  - **Vollständige RFC-5545-Trigger & Aktionen:** Unterstützt `ACTION:DISPLAY`, `ACTION:EMAIL` (mit `SUMMARY` und `ATTENDEE`) sowie `ACTION:AUDIO`, relative Trigger mit `RELATED=START` oder `RELATED=END` (vor oder nach Beginn/Ende bzw. Fälligkeit), absolute `TRIGGER;VALUE=DATE-TIME`-Zeitpunkte (UTC-Export), `REPEAT` + `DURATION`-Wiederholungen sowie verlustfreien Erhalt zusätzlicher `VALARM`-Properties (`X-WR-ALARMUID`, `ACKNOWLEDGED`, `ATTACH` u. a.).
  - **Auslöse-Engine in `clockenstein-ng-agent` & Web-Vorschau:** Der Hintergrund-Daemon und der Web-Benachrichtigungs-Agent werten nun alle `DISPLAY`/`AUDIO`-Erinnerungen auf Terminen (inkl. `RELATED=END`, absoluter Zeitpunkte und `REPEAT`/`DURATION`) sowie auf offenen Aufgaben aus; `ACTION:EMAIL`-Erinnerungen werden bewusst nicht doppelt als lokales Popup ausgelöst, sondern sauber für Nextcloud synchronisiert.
  - **Gezielter Mehrfach-Erinnerungs-Editor:** Termin- und Aufgaben-Editoren in GTK3 und Web-Vorschau bieten nun das Hinzufügen und Entfernen mehrerer Erinnerungen (Typ, Bezug/Zeitpunkt, optionale Wiederholung, optionale E-Mail-Empfänger) sowie eine kompakte Erinnerungsanzeige in der Aufgabenliste.

## [1.13.0] - 2026-12-23

### Hinzugefügt
- **Wiederkehrende `VTODO`-Aufgaben (`RRULE`, `EXDATE`, `RDATE`) in GTK3 & Web-Vorschau:**
  - **RFC-5545-Import, Export & CalDAV-Sync:** `RRULE`, `EXDATE` und `RDATE` werden nun nativ für Aufgaben geparst, dedupliziert und im `.ics`-Export sowie per CalDAV-`PUT` ausgegeben.
  - **Automatische Fortschreibung beim Abhaken:** Beim Abhaken einer wiederkehrenden Aufgabe wird anhand von `RRULE`, `EXDATE`, `RDATE`, `COUNT` und `UNTIL` automatisch die nächste Instanz berechnet; Start- und Fälligkeitsdatum werden passend verschoben, `COUNT` wird dekrementiert und die Aufgabe bleibt als `NEEDS-ACTION` für die nächste Runde offen. Nach Erreichen der letzten Instanz (`COUNT=1` oder `UNTIL`) wird die Aufgabe regulär als `COMPLETED` abgeschlossen.
  - **Wiederholungs-Steuerung in der Oberfläche:** Neuer Auswahlpunkt „Wiederholung“ im Aufgaben-Editor (`Keine`, `Täglich`, `Werktags`, `Wöchentlich`, `Monatlich`, `Jährlich` sowie verlustfreier Erhalt komplexer Nextcloud-`RRULE`s als `Benutzerdefiniert`) und kompaktes Wiederholungs-Kennzeichen in der Aufgabenliste.

## [1.12.0] - 2026-12-23

### Hinzugefügt
- **Native `VTODO`-Kernfelder für Nextcloud Tasks (GTK3 & Web-Vorschau):**
  - **Startdatum (`DTSTART`):** Aufgaben können nun ein eigenes Startdatum (ganztägig oder mit Uhrzeit beim Import/Export) verwalten und direkt im Aufgaben-Editor setzen.
  - **Dreistufiger Status (`STATUS:IN-PROCESS` & `PERCENT-COMPLETE`):** Neben „Offen“ (`NEEDS-ACTION`) und „Erledigt“ (`COMPLETED`) wird nun „In Bearbeitung“ (`IN-PROCESS`) inklusive `PERCENT-COMPLETE` (`1..99`, Standard `50`) nativ in der Aufgabenliste, im Editor sowie bei CalDAV- und `.ics`-Sync unterstützt.
  - **Unteraufgaben (`RELATED-TO;RELTYPE=PARENT`):** Aufgaben lassen sich innerhalb desselben Kalenders einer übergeordneten Aufgabe zuordnen (inklusive Zyklusschutz) und werden hierarchisch eingerückt unter ihrer Elternaufgabe dargestellt; weitere Relationstypen (`RELTYPE=CHILD`/`SIBLING`) bleiben verlustfrei erhalten.

## [1.11.0] - 2026-12-23

### Hinzugefügt & Verbessert
- **Verlustfreier RFC-5545-Round-Trip (GTK3 & Web-Vorschau):** Nicht nativ abgebildete iCalendar-Properties (`X-NEXTCLOUD-*`, `X-APPLE-*`, `X-OC-*`, `ORGANIZER`, `ATTENDEE`, `ATTACH`, `RELATED-TO`, `CATEGORIES`, `CLASS`, `TRANSP`, `SEQUENCE`, `CREATED`, `LAST-MODIFIED` u. a.) sowie zusätzliche/komplexe Subkomponenten (z. B. `VALARM` auf `VTODO`, Mehrfach-Alarme, `ACTION:EMAIL`, `RELATED=END`, `VALUE=DATE-TIME`, `REPEAT`/`DURATION`) werden beim Import verlustfrei mitgeführt und beim Bearbeiten, `.ics`-Export und CalDAV-`PUT` wieder RFC-5545-gefaltet mitausgegeben.
- **Erhalt von Serien-Geschwistern beim CalDAV-`PUT`:** Beim Bearbeiten eines Serientermins oder einer überschriebenen Einzelinstanz werden alle zugehörigen `RECURRENCE-ID`-Geschwister (inklusive `STATUS:CANCELLED`-Ausnahmen) derselben `UID` wieder gemeinsam in die `VCALENDAR`-Ressource geschrieben.
- **Keine Phantom-Erinnerungen & Erhalt benutzerdefinierter Erinnerungszeiten:** Importierte Termine ohne `VALARM` erhalten keinen künstlichen 15-Minuten-Standard-Alarm mehr; benutzerdefinierte Erinnerungsintervalle (z. B. 45 Min.) bleiben im Termin-Editor erhalten.

## [1.10.0] - 2026-12-23

### Hinzugefügt
- **Zwei-Wege-Aufgabensynchronisation nach RFC 5545 (`VTODO`):** CalDAV-Auto-Discovery erkennt nun auch reine Nextcloud-Aufgabenlisten (`VTODO`) und kennzeichnet unterstützte Komponenten (`Termine`, `Aufgaben`, `Termine & Aufgaben`). Der Sync übernimmt und aktualisiert `VTODO`-Aufgaben inklusive Titel, Notizen, Priorität (`PRIORITY`), Fälligkeitsdatum (`DUE`), Dauer (`DURATION`) und Erledigt-Status (`STATUS`/`PERCENT-COMPLETE`/`COMPLETED`) per CalDAV `REPORT`/`PUT`/`DELETE`, WebCal, Mint-27-Bridge sowie beim `.ics`-Import und -Export (GTK3 & Web-Vorschau).

## [1.9.0] - 2026-12-23

### Hinzugefügt
- **Echte Zwei-Wege-Synchronisation (Nextcloud CalDAV, GOA & Linux Mint 27 Clockenstein):** Vollständiger CalDAV-Abruf, Auto-Discovery, ETag-geschütztes Hochladen/Löschen, WebCal-Abonnements, Integration in GNOME Online Accounts (`org.gnome.OnlineAccounts` für Linux Mint 22.3 und ältere Versionen), Linux-Mint-27-Clockenstein-Schnittstelle sowie Passwort-Speicherung über den Linux-Schlüsselbund (`libsecret`/`secret-tool`) — ohne zusätzliche externe Abhängigkeiten.
- **Volle iCalendar-Kompatibilität nach RFC 5545 (GTK3 & Web-Vorschau):** Vollständige Auswertung von `RRULE` (`FREQ`, `INTERVAL`, `UNTIL`, `COUNT`, `BYDAY` inkl. Ordinalzahlen, `BYMONTHDAY`, `BYMONTH`, `BYYEARDAY`, `BYWEEKNO`, `BYSETPOS`, `WKST`), `EXDATE`, `RDATE`, `RECURRENCE-ID`, `STATUS:CANCELLED`, `DURATION`, `VTIMEZONE`/Windows-TZID, `VALARM` sowie verlustfreier Export mit 75-Oktett-UTF-8-Zeilenfaltung.

## [1.8.1] - 2026-12-22

### Verbessert
- **Geringere Transparenz der Termineinträge:** Terminblöcke in der Tages- und Wochenansicht sowie Termin-Chips in der Monats-, Ganztägig- und Agendaansicht besitzen nun eine deutlich deckendere, farbige Oberfläche mit 3px-Farbakzent links, sodass Rasterlinien nicht mehr durchscheinen (GTK3 & Web-Vorschau, Hell- & Dunkelmodus).
- **Termin-Markierungen in den Mini-Kalendern der linken Spalte (GTK3):** Die 1- bzw. 3-Monats-Kalender in der linken Seitenleiste nutzen nun eine eigene GTK3+Cairo-Darstellung mit deutlich sichtbaren Markierungspunkten unter jedem Tag mit Terminen (weiß auf dem ausgewählten Tag, smaragdgrün auf allen übrigen Tagen) — 1:1 wie in der Web-Vorschau.
- **Robustere Installation (`install.sh`):** Entfernt überlagernde Altkopien unter `~/.local` bzw. `/usr/local`, nutzt `--reinstall` bei `.deb`-Updates und gibt die aktiv geladene Version aus.

## [1.8.0] - 2026-12-22

### Hinzugefügt & Verbessert
- **500ms Slide-Animationen für Randzeiten & Bearbeitungsfenster:** Das Ein- und Ausklappen der Stunden außerhalb der Kernzeiten gleitet nun geschmeidig über 500ms (inkl. fließender Ausdehnung der Kernzeiten auf den freiwerdenden Raum). Ebenso fahren Fenster und Editoren zum Erstellen und Bearbeiten von Terminen, Aufgaben sowie der Schnelleingabe weich über 500ms ein und aus (GTK3 & Web-Vorschau, unter Berücksichtigung reduzierter Bewegung).
- **Moderner deutscher Datumsauswähler & Enddatum:** Termine unterstützen beim Erstellen und Bearbeiten nun ein separates **Startdatum** und **Enddatum** (inkl. automatischer Bereichssynchronisation, Live-Anzeige für mehrtägige Termine und spaltenübergreifender Darstellung im Zeitraster). Der neue Datumsauswähler bietet Kalenderwochen, Monats-/Jahresnavigation, visuelle Bereichsmarkierung sowie Schnellauswahl (*Heute*, *Morgen*, *+7 Tage*) — auch für Serien-Enddaten und Aufgaben-Fälligkeiten (GTK3 & Web-Vorschau).
- **Zufällige Testtermine:** Erweiterte Demo-Termindaten sowie ein Generator (`+ 12 Testtermine`) in den Einstellungen unter *Kalenderauswahl*.

## [1.7.0] - 2026-12-22

### Hinzugefügt
- **Drag & Drop für Termine:** Termine lassen sich in der Tages-, Wochen- (Zeitraster und Ganztägig-Leiste) sowie Monatsansicht direkt per Drag & Drop zeitlich oder auf einen anderen Tag verschieben — mit 15-Minuten-Einrastung, Live-Vorschau und Schutz für schreibgeschützte bzw. Offline-Kalender (GTK3 & Web-Vorschau).
- **Bestehende Aufgaben bearbeiten:** Alle Felder bestehender Aufgaben (Titel, Priorität, Zeitblock-Dauer, Fälligkeitsdatum, Kalender, Notizen sowie Erledigt-Status im GTK3-Dialog) lassen sich jederzeit bearbeiten — in der nativen GTK3-App über die Schaltfläche „Bearbeiten“ und in der Web-Vorschau per Inline-Editor.

## [1.6.2] - 2026-12-22

### Hinzugefügt
- **Terminbeschreibungen pro Ansicht umschaltbar:** Unter `Einstellungen → Theme & Darstellung → Terminbeschreibungen anzeigen` stehen nun drei separate Toggle-Schalter für **Tagesansicht**, **Wochenansicht** und **Agendaansicht** zur Verfügung. Ist die Option aktiv, werden gespeicherte Beschreibungen direkt in den Terminblöcken (inkl. Ganztägig-Leiste) bzw. unterhalb der Termindetails in der Agenda angezeigt — in der nativen GTK3-Anwendung sowie in der Web-Vorschau.

## [1.6.1] - 2026-12-22

### Verbessert
- **Volle Höhennutzung bei eingeklappten Randzeiten:** Sind die Stunden außerhalb der Kernarbeitszeiten in der Tages- oder Wochenansicht eingeklappt, dehnen sich die Zeilen der Kernzeiten nun automatisch auf die gesamte freigewordene Fensterhöhe aus (mit Mindest-Stundenhöhe für sehr kleine Fenster). Termine, Live-Zeitlinie und Klick-Erkennung skalieren exakt mit — sowohl in der nativen GTK3-Anwendung als auch in der Web-Vorschau.

## [1.6.0] - 2026-12-22

### Hinzugefügt & Geändert
- **„Neuer Termin“ in der oberen Werkzeugleiste:** Der Titel `clockenstein-ng` in der Toolbar wurde entfernt; stattdessen sitzt die Schaltfläche `+ Neuer Termin` nun direkt links in der oberen Leiste (und nicht mehr in der Seitenleiste).
- **Einklappbare Randzeiten (Einstellungen & Zeitraster):** Unter `Einstellungen → Theme & Darstellung` lässt sich festlegen, dass Zeiten außerhalb der Kernarbeitszeiten in der Tages- und Wochenansicht eingeklappt werden. Im Zeitraster zeigen kompakte Leisten oben und unten eventuelle Randzeit-Termine an und lassen sich per Klick jederzeit auf- und wieder einklappen.
- **Einheitliche Mini-Kalender in der linken Spalte:** Der zusätzliche Rahmen und abweichende Eckenradius beim aktuellen Monat wurden entfernt, sodass alle Monatskalender in der Seitenleiste identisch gerahmt und abgerundet sind.

## [1.5.2] - 2026-12-21

### Behoben & Verbessert
- **Agenda-Ansicht (Heute-Hervorhebung):** Der aktuelle Tag hebt sich nun mit smaragdgrünem Akzentrahmen, dezenter Hintergrundtönung, `Heute`-Badge und betonter Kalenderwoche klar von den übrigen Tagen ab.
- **Monatsansicht (exakter Monat, Spalten- & KW-Ausrichtung):**
  - Die Monatsansicht zeigt nur noch die tatsächlichen Wochen des gewählten Monats (4, 5 oder 6 Zeilen) — lediglich die Randtage in der ersten und letzten Woche werden aus dem Vor-/Folgemonat aufgefüllt.
  - Die 7 Wochentagsspalten (`Mo`–`So`) und die Tageszellen darunter sind über homogene Spaltenraster pixelgenau bündig ausgerichtet.
  - Jede KW-Zelle liegt direkt in derselben Wochenzeile in voller Zeilenhöhe, sodass es keinen vertikalen Versatz mehr gibt.

## [1.5.1] - 2026-12-21

### Behoben & Verbessert
- **Agenda-Ansicht (Scrollbalken & KW-Format):** Der Scrollbalken überlagert die Kalenderwochen nicht mehr (in GTK3 Overlay-Scrolling deaktiviert + rechter Abstand, in der Web-Vorschau `scrollbar-gutter: stable` + Innenabstand). Kalenderwochen werden nun zweistellig mit dem zugehörigen ISO-Jahr angezeigt (z. B. `KW 01/2026`).
- **Jahresansicht (echter responsiver Umbruch):** Beim Verkleinern der Fensterbreite brechen die 12 Monatskalender nun sauber von **4 Spalten → 3 Spalten → 2 Spalten → 1 Spalte** nach unten um (in GTK3 durch Entkopplung der Mindestbreite über `Gtk.PolicyType.EXTERNAL`, nicht-homogenen `Gtk.Stack` und gekürzte Topbar-Labels; in der Web-Vorschau über `ResizeObserver`).

## [1.5.0] - 2026-12-21

### Hinzugefügt & Verbessert
- **1 oder 3 Mini-Kalender in der linken Spalte:** Im Einstellungsfenster (`Theme & Darstellung`) lässt sich wählen, ob die linke Spalte nur den aktuellen Monat (`1 Kalender`) oder die 3-Monats-Ansicht (`3 Kalender`) anzeigt.
- **Frei definierbare Spaltenbreite:** Die Breite der linken Seitenleiste kann in den Einstellungen stufenlos zwischen `220 px` und `420 px` eingestellt und per Klick auf den Standardwert zurückgesetzt werden (GTK3-App und Web-Vorschau).
- **Jahresansicht (volle Höhe & responsiv):** Alle 12 Monatskalender füllen die gesamte verfügbare Höhe aus und passen ihr Spaltenraster (1 bis 4 Spalten) dynamisch an die Fenster- bzw. Containerbreite an.

## [1.4.0] - 2026-12-21

### Hinzugefügt & Geändert
- **Einstellungsfenster (`Strg+,`):** Eigenes Einstellungsfenster in der nativen GTK3-Anwendung (`open_settings_dialog`) und in der Web-Vorschau (`SettingsModal`), erreichbar über die Schaltfläche `Einstellungen` oben rechts.
- **Zuschaltbare Module (Default: aktiv):** `Aufgaben`, `Wecker & Timer` und `Weltzeit` lassen sich im Reiter `Module` einzeln aktivieren oder deaktivieren (deaktivierte Module werden aus der Seitenleiste ausgeblendet, ohne gespeicherte Daten zu löschen).
- **Theme-Auswahl in den Einstellungen:** Farbschema (`GTK3 / System`, `Hell`, `Dunkel`), GTK3-Priorität und Kernarbeitszeiten sind nun zentral im Reiter `Theme & Darstellung` gebündelt.
- **Kalenderauswahl in den Einstellungen:** Sichtbarkeit einzelner Kalender, Synchronisation, Offline-Nur-Lesen-Cache, neue Kalenderquellen sowie `.ics`-Import/Export befinden sich im Reiter `Kalenderauswahl`; die linke Spalte bleibt dadurch aufgeräumt für Navigation und die 3-Monats-Ansicht.

## [1.3.0] - 2026-12-21

### Hinzugefügt
- **Wochennummern (KW) in der Jahresansicht:** Jeder der 12 Monate im Reiter `Jahr` zeigt nun links die ISO-Kalenderwoche (`KW`) pro Wochenzeile an (GTK3-App und Web-Vorschau).
- **3-Monats-Seitenleiste:** Die linke Spalte zeigt jetzt untereinander 3 synchronisierte Monatskalender für den vergangenen, den aktuellen (hervorgehoben) und den künftigen Monat inklusive KW, Terminmarkierungen und gemeinsamer Monatsnavigation.

## [1.2.0] - 2026-12-21

### Hinzugefügt & Geändert
- **Reiteranordnung:** Kalender-Ansichten in GTK3-App und Web-Vorschau auf `Tag | Woche | Monat | Agenda | Jahr` umgestellt (inkl. Tastenkürzel `J`/`Y` für Jahr).
- **Jahreskalender (`Jahr`):** Neue 12-Monats-Übersicht mit Heute-/Auswahl-Hervorhebung, farbigen Termin-Markierungen, Monatszählern sowie direktem Sprung in Monats- oder Tagesansicht.
- **1px-Linien in Tages- & Wochenansicht:** Pixelgenaue 1px-Stunden-, Spalten-, Rahmen- und Jetzt-Linien sowohl im Cairo-Zeitraster (GTK3) als auch in der Web-Vorschau.
- **Kompakteres Stundenraster:** Stundenabstand in Tages- und Wochenansicht um 1/3 von `60px` auf `40px` pro Stunde reduziert.

## [1.1.0] - 2026-12-21

### Geändert & Hinzugefügt
- **Native GTK3-Oberfläche an Vorschau angeglichen (`clockenstein_ng/`):**
  - 3-Zonen-Topbar (Marke, Datumsnavigation mit KW & Ansichts-Umschalter `Monat | Woche | Tag | Agenda`, laufendes Fokus-Timer-Badge, `Schnelleingabe`, Theme-Auswahl mit GTK3-Vorrang).
  - 264px-Seitenleiste mit `+ Neuer Termin`, vertikaler Navigation inkl. Live-Zählern, Mini-Kalender mit Kalenderwochen & Terminmarkierungen sowie farbigen Kalenderfiltern + Sync.
  - Vollständige Kalenderansichten (`clockenstein_ng/calendar_views.py`): 6×7-Monatsraster mit KW & farbigen Termin-Chips, präzises 24-Stunden-Cairo-Zeitraster für Woche & Tag inkl. Konfliktwarnung und roter Jetzt-Linie, Tages-Seitenleiste mit Freie-Zeit-Finder sowie durchsuchbare 45-Tage-Agenda.
  - Vollständige GTK3-Dialoge (`clockenstein_ng/dialogs.py`): Termin-Editor mit Live-Konflikt- & Nur-Lesen-Warnungen, Duplizieren/Löschen und deutschsprachiger Schnelleingabe (`Strg+K`).
  - Erweiterte Arbeitsbereiche (`clockenstein_ng/workspaces.py`): Aufgaben mit Filtern & Ein-Klick-Zeitblockung, Mo–So-Wecker mit Test-Benachrichtigung, Pomodoro-Fokus-Timer mit Fortschrittsbalken, Weltzeituhr mit interaktivem Zeitversatz-Regler sowie Quellen-/ICS-/Arbeitszeiten-Verwaltung.
- **Paketierung (`meson.build`, `debian/control`, `install.sh`):** Neue Module und `python3-gi-cairo` / `gir1.2-pango-1.0` als Abhängigkeiten ergänzt.

## [1.0.1] - 2026-12-21

### Behoben
- **GTK3-Fensteranzeige & Fensterschaltknöpfe (`clockenstein_ng/app.py`):** Fehlendes `show_all()` vor `present()` ergänzt (GTK 3 blendet Kind-Widgets sonst standardmäßig aus) und die Titelzeile auf native Fensterdekoration (Minimieren/Maximieren/Schließen über den Window Manager) mit oberer GTK3-Werkzeugleiste umgestellt.
- **GTK3-Dialog-Schaltflächen:** Veraltete `Gtk.STOCK_*`-Konstanten durch klare deutsche Schaltflächen ersetzt.

## [1.0.0] - 2026-12-21

### Hinzugefügt
- **Native Linux-GTK3-Systemanwendung (`clockenstein_ng/`):** Vollständige PyGObject/GTK3-Desktop-Anwendung (`Gtk.Application`, `Gtk.HeaderBar`, `Gtk.Calendar`, Aufgaben mit Zeitblockung, Wecker & Fokus-Timer, Weltzeituhr, Quellen & RFC-5545-`.ics`-Import/Export).
- **Hintergrund-Daemon (`clockenstein-ng-agent`):** `systemd --user`-Dienst für Termin-Erinnerungen und Wecker via `notify-send`.
- **GTK3-Theme-Vorrang (`clockenstein_ng/theme.py`):** Priorisiert `GTK_THEME`, `~/.config/gtk-3.0/settings.ini` und `Gtk.Settings` vor Desktop-Portalen (Dark/Light).
- **Linux-Paketierung & Installer:** `install.sh` (User, System & `.deb`), `meson.build`, `debian/control`, `debian/rules`, `debian/changelog`, `data/clockenstein-ng.desktop` und `data/clockenstein-ng-agent.service`.
- **Interaktive Web-Vorschau (`src/`):** Vollständige Browser-Vorschau mit Monats-, Wochen-, Tages- und Agenda-Ansicht, Serienterminen, Konflikterkennung, Freie-Zeit-Finder, Aufgaben-Zeitblockung, Wecker/Timer, Weltzeit und Skript-Download.
- **Repository-Dateien:** `.gitignore`, `README.md`, `INSTALL.md`, `CHANGELOG.md` und `VERSION`.

### Behoben
- **Stundenraster-Ausrichtung (Web-Vorschau):** Kumulativer Versatz der linken Stundenbeschriftungen in Wochen- und Tagesansicht korrigiert.
