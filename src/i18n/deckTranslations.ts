import type { LanguageCode } from '../types/deck';

/**
 * Bilingual UI string catalog (German / English) mirroring the GNU gettext
 * translation domains shipped inside the Linux Mint GTK3 applet.
 */
export interface TranslationCatalog {
  nav: {
    board: string;
    plugins: string;
    source: string;
    docs: string;
    exportTar: string;
  };
  sidebar: {
    goaAccount: string;
    boards: string;
    pluginsActive: string;
    connectionMode: string;
    connected: string;
    connectedFull: string;
    syncing: string;
    offlineCache: string;
    offlineCacheFull: string;
    unconfigured: string;
    unconfiguredFull: string;
    goaHint: string;
    openGoaSettings: string;
    cinnamonPanel: string;
    showPanel: string;
    hidePanel: string;
    collapseSidebar: string;
    expandSidebar: string;
  };
  toolbar: {
    searchPlaceholder: string;
    searchNoResults: string;
    searchSuggestionSingular: string;
    searchSuggestionPlural: string;
    syncNow: string;
    syncing: string;
    newCard: string;
    themeLight: string;
    themeDark: string;
    allLabels: string;
    lastSync: string;
    deltaCache: string;
  };
  board: {
    emptyStack: string;
    addCard: string;
    wipExceeded: string;
    wipLimitLabel: string;
    overdue: string;
    dueSoon: string;
    duePrefix: string;
    noCardsMatch: string;
    clearFilters: string;
    offlineBannerTitle: string;
    offlineBannerText: string;
    unconfiguredTitle: string;
    unconfiguredText: string;
    reconnectDemo: string;
    cardCountSingular: string;
    cardCountPlural: string;
    noDescription: string;
    cardClickHint: string;
    moveToBoard: string;
    moveToColumn: string;
    startPrefix: string;
    segmentOverlayHint: string;
    clarifyTitle: string;
    clarifyDropHint: string;
    moveToClarify: string;
    moveToActiveWip: string;
  };
  dialog: {
    createTitle: string;
    editTitle: string;
    titleLabel: string;
    titlePlaceholder: string;
    boardLabel: string;
    stackLabel: string;
    descriptionLabel: string;
    descriptionPlaceholder: string;
    descriptionTab: string;
    previewTab: string;
    renderedTab: string;
    markdownTab: string;
    nextcloudSyntaxHint: string;
    insertLinkUrlPlaceholder: string;
    insertLinkTextPlaceholder: string;
    insertLinkConfirm: string;
    pangoPreview: string;
    pangoDisabledHint: string;
    startDateLabel: string;
    startTimeLabel: string;
    dueDateLabel: string;
    dueTimeLabel: string;
    clearDate: string;
    pickDateTime: string;
    today: string;
    tomorrow: string;
    nextWeek: string;
    timeLabel: string;
    done: string;
    assigneeLabel: string;
    labelsLabel: string;
    newTagPlaceholder: string;
    addTag: string;
    noTagsYet: string;
    save: string;
    cancel: string;
    deleteCard: string;
    moveLeft: string;
    moveRight: string;
  };
  plugins: {
    heading: string;
    subtitle: string;
    enabled: string;
    disabled: string;
    hooksLabel: string;
    viewSource: string;
    wipThreshold: string;
    notifyWindow: string;
    hoursSuffix: string;
    testNotification: string;
    notificationTitle: string;
    notificationBody: string;
    hookLifecycleHeading: string;
    pluginDirectoryLabel: string;
  };
  source: {
    heading: string;
    subtitle: string;
    filterPlaceholder: string;
    allCategories: string;
    copyCode: string;
    copied: string;
    downloadFile: string;
    downloadBundle: string;
    lines: string;
    filesCount: string;
    executableFlag: string;
  };
  panel: {
    appletTooltip: string;
    openCards: string;
    clickToToggle: string;
    minimizedNotice: string;
    restoreWindow: string;
  };
  toast: {
    exported: string;
    synced: string;
    movedCard: string;
    movedCardToBoard: string;
    wipGuard: string;
    dueAlertTitle: string;
    dueAlertBody: string;
    boardCreated: string;
    boardUpdated: string;
    boardDeleted: string;
    boardRestored: string;
    stackCreated: string;
    stackUpdated: string;
    stackDeleted: string;
    labelCreated: string;
    undoAction: string;
  };
  boardManager: {
    newBoard: string;
    editBoard: string;
    titleLabel: string;
    titlePlaceholder: string;
    colorLabel: string;
    customColorLabel: string;
    buttonPreviewLabel: string;
    archiveBoard: string;
    unarchiveBoard: string;
    deleteBoard: string;
    showArchived: string;
    archivedTag: string;
    noActiveBoards: string;
  };
  stackManager: {
    addStack: string;
    editStack: string;
    stackPlaceholder: string;
    wipLimitInput: string;
    wipUnlimitedHint: string;
    createStack: string;
    renameStack: string;
    moveStackLeft: string;
    moveStackRight: string;
    dragStackHint: string;
    dragBoardHint: string;
    deleteStack: string;
    saveRename: string;
    columnMenu: string;
    columnGroupTitle: string;
    collapseGroupSidebar: string;
    expandGroupSidebar: string;
    parkColumnInGroup: string;
    restoreColumnToBoard: string;
    dropColumnHere: string;
    parkedColumnsHint: string;
  };
}

export const TRANSLATIONS: Record<LanguageCode, TranslationCatalog> = {
  de: {
    nav: {
      board: 'Kanban-Board',
      plugins: 'Plugins',
      source: 'Quellcode',
      docs: 'Dokumentation',
      exportTar: 'Paket (.tar.gz)',
    },
    sidebar: {
      goaAccount: 'GNOME Online-Konten',
      boards: 'Meine Boards',
      pluginsActive: 'Aktive Plugins',
      connectionMode: 'GOA-Verbindungsstatus',
      connected: 'Verbunden (GOA)',
      connectedFull: 'Verbunden über GNOME Online-Konten',
      syncing: 'Synchronisiere...',
      offlineCache: 'Offline-Cache (WAL)',
      offlineCacheFull: 'Offline-Cache (SQLite WAL)',
      unconfigured: 'Kein Nextcloud-Konto',
      unconfiguredFull: 'Kein Nextcloud-Konto in den Online-Konten',
      goaHint: 'Zugangsdaten werden direkt über org.gnome.OnlineAccounts abgerufen.',
      openGoaSettings: 'Online-Konten prüfen',
      cinnamonPanel: 'Cinnamon-Leiste',
      showPanel: 'Leiste einblenden',
      hidePanel: 'Leiste ausblenden',
      collapseSidebar: 'Meine Boards einklappen',
      expandSidebar: 'Meine Boards ausklappen',
    },
    toolbar: {
      searchPlaceholder: 'Karten in allen Boards suchen...',
      searchNoResults: 'Keine passenden Karten gefunden.',
      searchSuggestionSingular: 'Vorschlag',
      searchSuggestionPlural: 'Vorschläge',
      syncNow: 'Synchronisieren',
      syncing: 'Synchronisiere...',
      newCard: 'Neue Karte',
      themeLight: 'Mint-Y Hell',
      themeDark: 'Mint-Y Dunkel',
      allLabels: 'Alle Tags',
      lastSync: 'Letzter Abgleich',
      deltaCache: '304 Not Modified',
    },
    board: {
      emptyStack: 'Keine Karten in dieser Spalte',
      addCard: 'Karte hinzufügen',
      wipExceeded: 'WIP-Limit überschritten',
      wipLimitLabel: 'Limit',
      overdue: 'Überfällig',
      dueSoon: 'Bald fällig',
      duePrefix: 'Fällig',
      noCardsMatch: 'Keine Karten entsprechen den aktiven Filtern.',
      clearFilters: 'Filter zurücksetzen',
      offlineBannerTitle: 'Lokaler SQLite-WAL-Cache aktiv',
      offlineBannerText: 'Änderungen werden lokal gepuffert und bei nächster GLib/GIO-Verbindung mit Nextcloud Deck abgeglichen.',
      unconfiguredTitle: 'Kein Nextcloud-Konto in GNOME Online Accounts gefunden',
      unconfiguredText: 'Fügen Sie unter Linux Mint > Einstellungen > Online-Konten eine Nextcloud-Instanz hinzu. Das Applet erkennt das Konto automatisch über D-Bus.',
      reconnectDemo: 'GOA-Konto verbinden',
      cardCountSingular: 'Karte',
      cardCountPlural: 'Karten',
      noDescription: 'Keine Beschreibung vorhanden.',
      cardClickHint: 'Einzelklick: Aufklappen · Doppelklick: Bearbeiten · Rechtsklick: Menü',
      moveToBoard: 'In anderes Board verschieben',
      moveToColumn: 'In Spalte verschieben',
      startPrefix: 'Start',
      segmentOverlayHint: 'Segment-Overlay (Strg+Alt+Shift+N zum Ausblenden)',
      clarifyTitle: 'Zu klären',
      clarifyDropHint: 'Karten mit Klärungsbedarf hierher ziehen',
      moveToClarify: 'In „Zu klären“ verschieben',
      moveToActiveWip: 'Zurück in aktiven WIP-Bereich',
    },
    dialog: {
      createTitle: 'Neue Deck-Karte erstellen',
      editTitle: 'Deck-Karte bearbeiten',
      titleLabel: 'Kartentitel',
      titlePlaceholder: 'z. B. GIO-Async-Client für Deck v1.1 testen',
      boardLabel: 'Board',
      stackLabel: 'Spalte (Stack)',
      descriptionLabel: 'Beschreibung (Nextcloud Markdown)',
      descriptionPlaceholder: 'Aufgabendetails, Checklisten oder Links…',
      descriptionTab: 'Markdown-Code',
      previewTab: 'Gerendert (Webview)',
      renderedTab: 'Gerendert (Webview)',
      markdownTab: 'Markdown-Code',
      nextcloudSyntaxHint: 'Ausschließlich Nextcloud-Deck-Markdown-Syntax (kein Roh-HTML)',
      insertLinkUrlPlaceholder: 'https://…',
      insertLinkTextPlaceholder: 'Linktext',
      insertLinkConfirm: 'Link einfügen',
      pangoPreview: 'Pango-Vorschau (Plugin)',
      pangoDisabledHint: 'Aktivieren Sie das Markdown-Plugin für die Pango-Vorschau.',
      startDateLabel: 'Startdatum',
      startTimeLabel: 'Startzeit',
      dueDateLabel: 'Fälligkeitsdatum',
      dueTimeLabel: 'Fälligkeitszeit',
      clearDate: 'Löschen',
      pickDateTime: 'Datum & Zeit wählen…',
      today: 'Heute',
      tomorrow: 'Morgen',
      nextWeek: '+1 Woche',
      timeLabel: 'Uhrzeit',
      done: 'Übernehmen',
      assigneeLabel: 'Zuständig',
      labelsLabel: 'Tags (Nextcloud Deck)',
      newTagPlaceholder: 'Eigenes Tag eingeben…',
      addTag: 'Tag erstellen',
      noTagsYet: 'Noch keine Tags in diesem Board definiert.',
      save: 'Speichern',
      cancel: 'Abbrechen',
      deleteCard: 'Archivieren',
      moveLeft: 'Nach links',
      moveRight: 'Nach rechts',
    },
    plugins: {
      heading: 'Modulare Plugin-Architektur',
      subtitle: 'Erweitern Sie das GTK3-Applet isoliert über definierte Python-Hooks ohne Neustart der Cinnamon-Sitzung.',
      enabled: 'Aktiviert',
      disabled: 'Deaktiviert',
      hooksLabel: 'Registrierte Hooks',
      viewSource: 'Python-Code öffnen',
      wipThreshold: 'Maximale Karten pro aktiver Spalte',
      notifyWindow: 'Benachrichtigung vor Fälligkeit',
      hoursSuffix: 'Std.',
      testNotification: 'Desktop-Benachrichtigung testen',
      notificationTitle: 'Nextcloud Deck: Fälligkeit beachten',
      notificationBody: 'Karte läuft in weniger als 24 Stunden ab (über Gio.Notification).',
      hookLifecycleHeading: 'Ausführungsreihenfolge der Plugin-Hooks',
      pluginDirectoryLabel: 'Benutzer-Plugin-Verzeichnis',
    },
    source: {
      heading: 'Linux Mint Applet-Quellcode',
      subtitle: 'Vollständige Python-3-, GTK3/GTK4-, GLib/GIO-, GOA- und Cinnamon-Dateien. Alle Kommentare und Dokumentationen sind auf Englisch verfasst.',
      filterPlaceholder: 'Dateien filtern...',
      allCategories: 'Alle',
      copyCode: 'Kopieren',
      copied: 'Kopiert',
      downloadFile: 'Datei laden',
      downloadBundle: 'Komplettpaket (.tar.gz)',
      lines: 'Zeilen',
      filesCount: 'Dateien',
      executableFlag: 'Ausführbar (+x)',
    },
    panel: {
      appletTooltip: 'Nextcloud Deck Kanban (D-Bus org.mint.DeckKanban)',
      openCards: 'offene Karten',
      clickToToggle: 'Klicken zum Ein-/Ausblenden',
      minimizedNotice: 'Das GTK3-Fenster befindet sich im Energiesparmodus (Idle-Sync aktiv).',
      restoreWindow: 'Kanban-Fenster öffnen',
    },
    toast: {
      exported: 'Archiv mint-deck-kanban-applet.tar.gz wurde erstellt und heruntergeladen.',
      synced: 'Nextcloud Deck Delta-Sync über GLib/GIO abgeschlossen.',
      movedCard: 'Karte verschoben und per PUT /reorder synchronisiert.',
      movedCardToBoard: 'Karte in anderes Board verschoben.',
      wipGuard: 'WIP-Limit-Hinweis: Spalte überschreitet das konfigurierte Limit.',
      dueAlertTitle: 'Gio.Notification ausgelöst',
      dueAlertBody: 'Plugin "Due Date Notifier" meldet anstehende Fälligkeiten.',
      boardCreated: 'Neues Board über POST /boards angelegt.',
      boardUpdated: 'Board-Einstellungen über PUT /boards/{id} aktualisiert.',
      boardDeleted: 'Board gelöscht (DELETE /boards/{id}).',
      boardRestored: 'Board über POST /boards/{id}/undo_delete wiederhergestellt.',
      stackCreated: 'Neue Spalte über POST /boards/{id}/stacks erstellt.',
      stackUpdated: 'Spalte über PUT /boards/{id}/stacks/{stackId} aktualisiert.',
      stackDeleted: 'Spalte über DELETE /boards/{id}/stacks/{stackId} entfernt.',
      labelCreated: 'Neues Tag über POST /boards/{id}/labels mit Nextcloud Deck synchronisiert.',
      undoAction: 'Rückgängig',
    },
    boardManager: {
      newBoard: 'Neues Board',
      editBoard: 'Board bearbeiten',
      titleLabel: 'Board-Name',
      titlePlaceholder: 'z. B. Produkt-Roadmap Q1',
      colorLabel: 'Board-Farbe (Schaltflächenhintergrund)',
      customColorLabel: 'Eigene Farbe',
      buttonPreviewLabel: 'Vorschau Schaltfläche',
      archiveBoard: 'Board archivieren',
      unarchiveBoard: 'Archivierung aufheben',
      deleteBoard: 'Board löschen',
      showArchived: 'Archivierte anzeigen',
      archivedTag: 'Archiviert',
      noActiveBoards: 'Alle Boards sind archiviert oder gelöscht.',
    },
    stackManager: {
      addStack: 'Spalte hinzufügen',
      editStack: 'Spalte bearbeiten',
      stackPlaceholder: 'Spaltenname (z. B. QA)',
      wipLimitInput: 'WIP-Limit (0 = unbegrenzt)',
      wipUnlimitedHint: '0 = unbegrenzt',
      createStack: 'Erstellen',
      renameStack: 'Spalte bearbeiten',
      moveStackLeft: 'Spalte nach links',
      moveStackRight: 'Spalte nach rechts',
      dragStackHint: 'Ziehen zum Verschieben der Spalte',
      dragBoardHint: 'Ziehen zum Sortieren der Boards',
      deleteStack: 'Spalte löschen',
      saveRename: 'Speichern',
      columnMenu: 'Spaltenaktionen',
      columnGroupTitle: 'Gruppierung',
      collapseGroupSidebar: 'Gruppierungsspalte einklappen',
      expandGroupSidebar: 'Gruppierungsspalte ausklappen',
      parkColumnInGroup: 'In Gruppierung parken',
      restoreColumnToBoard: 'Zurück ins Kanban',
      dropColumnHere: 'Spalten per Drag & Drop hierher ziehen',
      parkedColumnsHint: 'Ziehen zum Zurücklegen oder klicken zum Aufklappen',
    },
  },
  en: {
    nav: {
      board: 'Kanban Board',
      plugins: 'Plugins',
      source: 'Source Code',
      docs: 'Documentation',
      exportTar: 'Package (.tar.gz)',
    },
    sidebar: {
      goaAccount: 'GNOME Online Accounts',
      boards: 'My Boards',
      pluginsActive: 'Active Plugins',
      connectionMode: 'GOA Connection State',
      connected: 'Connected (GOA)',
      connectedFull: 'Connected via GNOME Online Accounts',
      syncing: 'Synchronizing...',
      offlineCache: 'Offline Cache (WAL)',
      offlineCacheFull: 'Offline Cache (SQLite WAL)',
      unconfigured: 'No Nextcloud Account',
      unconfiguredFull: 'No Nextcloud account in Online Accounts',
      goaHint: 'Credentials are retrieved directly via org.gnome.OnlineAccounts.',
      openGoaSettings: 'Inspect Online Accounts',
      cinnamonPanel: 'Cinnamon Panel',
      showPanel: 'Show Panel Bar',
      hidePanel: 'Hide Panel Bar',
      collapseSidebar: 'Collapse My Boards',
      expandSidebar: 'Expand My Boards',
    },
    toolbar: {
      searchPlaceholder: 'Search cards across all boards...',
      searchNoResults: 'No matching cards found.',
      searchSuggestionSingular: 'suggestion',
      searchSuggestionPlural: 'suggestions',
      syncNow: 'Sync Now',
      syncing: 'Syncing...',
      newCard: 'New Card',
      themeLight: 'Mint-Y Light',
      themeDark: 'Mint-Y Dark',
      allLabels: 'All Tags',
      lastSync: 'Last Sync',
      deltaCache: '304 Not Modified',
    },
    board: {
      emptyStack: 'No cards in this stack',
      addCard: 'Add card',
      wipExceeded: 'WIP limit exceeded',
      wipLimitLabel: 'Limit',
      overdue: 'Overdue',
      dueSoon: 'Due soon',
      duePrefix: 'Due',
      noCardsMatch: 'No cards match your active filters.',
      clearFilters: 'Clear filters',
      offlineBannerTitle: 'Local SQLite WAL cache active',
      offlineBannerText: 'Edits are queued locally and reconciled via GLib/GIO when Nextcloud Deck becomes reachable.',
      unconfiguredTitle: 'No Nextcloud account detected in GNOME Online Accounts',
      unconfiguredText: 'Open Linux Mint Settings > Online Accounts and sign in to your Nextcloud server. The applet binds automatically over D-Bus.',
      reconnectDemo: 'Connect GOA Account',
      cardCountSingular: 'card',
      cardCountPlural: 'cards',
      noDescription: 'No description provided.',
      cardClickHint: 'Single click: expand · Double click: edit · Right click: menu',
      moveToBoard: 'Move to Board',
      moveToColumn: 'Move to Column',
      startPrefix: 'Start',
      segmentOverlayHint: 'Segment Overlay (Ctrl+Alt+Shift+N to hide)',
      clarifyTitle: 'To Clarify',
      clarifyDropHint: 'Drop cards needing clarification here',
      moveToClarify: 'Move to "To Clarify"',
      moveToActiveWip: 'Move back to active WIP',
    },
    dialog: {
      createTitle: 'Create Deck Card',
      editTitle: 'Edit Deck Card',
      titleLabel: 'Card Title',
      titlePlaceholder: 'e.g. Verify GIO async client against Deck v1.1',
      boardLabel: 'Board',
      stackLabel: 'Stack (Column)',
      descriptionLabel: 'Description (Nextcloud Markdown)',
      descriptionPlaceholder: 'Task notes, checklists, or references…',
      descriptionTab: 'Markdown Code',
      previewTab: 'Rendered (WebView)',
      renderedTab: 'Rendered (WebView)',
      markdownTab: 'Markdown Code',
      nextcloudSyntaxHint: 'Strictly Nextcloud Deck Markdown syntax (no raw HTML)',
      insertLinkUrlPlaceholder: 'https://…',
      insertLinkTextPlaceholder: 'Link label',
      insertLinkConfirm: 'Insert Link',
      pangoPreview: 'Pango Preview (Plugin)',
      pangoDisabledHint: 'Enable the Markdown Preview plugin to render Pango markup.',
      startDateLabel: 'Start Date',
      startTimeLabel: 'Start Time',
      dueDateLabel: 'Due Date',
      dueTimeLabel: 'Due Time',
      clearDate: 'Clear',
      pickDateTime: 'Pick date & time…',
      today: 'Today',
      tomorrow: 'Tomorrow',
      nextWeek: '+1 Week',
      timeLabel: 'Time',
      done: 'Done',
      assigneeLabel: 'Assignee',
      labelsLabel: 'Tags (Nextcloud Deck)',
      newTagPlaceholder: 'Create custom tag…',
      addTag: 'Add Tag',
      noTagsYet: 'No tags defined on this board yet.',
      save: 'Save',
      cancel: 'Cancel',
      deleteCard: 'Archive',
      moveLeft: 'Move left',
      moveRight: 'Move right',
    },
    plugins: {
      heading: 'Modular Plugin Architecture',
      subtitle: 'Extend the GTK3 applet through isolated Python lifecycle hooks without restarting the Cinnamon session.',
      enabled: 'Enabled',
      disabled: 'Disabled',
      hooksLabel: 'Subscribed Hooks',
      viewSource: 'Open Python Source',
      wipThreshold: 'Maximum cards per active stack',
      notifyWindow: 'Notify before due date',
      hoursSuffix: 'hrs',
      testNotification: 'Trigger Desktop Notification',
      notificationTitle: 'Nextcloud Deck: Upcoming Due Date',
      notificationBody: 'A tracked card is due within 24 hours (dispatched via Gio.Notification).',
      hookLifecycleHeading: 'Plugin Hook Dispatch Order',
      pluginDirectoryLabel: 'User Plugin Directory',
    },
    source: {
      heading: 'Linux Mint Applet Source Tree',
      subtitle: 'Complete Python 3, GTK3/GTK4, GLib/GIO, GOA, and Cinnamon applet files. All source comments and documentation are written strictly in English.',
      filterPlaceholder: 'Filter files...',
      allCategories: 'All',
      copyCode: 'Copy',
      copied: 'Copied',
      downloadFile: 'Download File',
      downloadBundle: 'Download Bundle (.tar.gz)',
      lines: 'lines',
      filesCount: 'files',
      executableFlag: 'Executable (+x)',
    },
    panel: {
      appletTooltip: 'Nextcloud Deck Kanban (D-Bus org.mint.DeckKanban)',
      openCards: 'open cards',
      clickToToggle: 'Click to toggle window',
      minimizedNotice: 'The GTK3 window is suspended in low-power idle mode.',
      restoreWindow: 'Restore Kanban Window',
    },
    toast: {
      exported: 'Archive mint-deck-kanban-applet.tar.gz generated and downloaded.',
      synced: 'Nextcloud Deck delta sync finished via GLib/GIO.',
      movedCard: 'Card moved and synced via PUT /reorder.',
      movedCardToBoard: 'Card moved to another board.',
      wipGuard: 'WIP limit notice: stack exceeds configured card limit.',
      dueAlertTitle: 'Gio.Notification dispatched',
      dueAlertBody: 'Plugin "Due Date Notifier" flagged upcoming deadlines.',
      boardCreated: 'Board created via POST /boards.',
      boardUpdated: 'Board updated via PUT /boards/{id}.',
      boardDeleted: 'Board deleted via DELETE /boards/{id}.',
      boardRestored: 'Board restored via POST /boards/{id}/undo_delete.',
      stackCreated: 'Stack created via POST /boards/{id}/stacks.',
      stackUpdated: 'Stack updated via PUT /boards/{id}/stacks/{stackId}.',
      stackDeleted: 'Stack deleted via DELETE /boards/{id}/stacks/{stackId}.',
      labelCreated: 'Custom tag synced with Nextcloud Deck via POST /boards/{id}/labels.',
      undoAction: 'Undo',
    },
    boardManager: {
      newBoard: 'New Board',
      editBoard: 'Edit Board',
      titleLabel: 'Board Title',
      titlePlaceholder: 'e.g. Product Roadmap Q1',
      colorLabel: 'Board Color (Button Background)',
      customColorLabel: 'Custom Color',
      buttonPreviewLabel: 'Button Preview',
      archiveBoard: 'Archive Board',
      unarchiveBoard: 'Restore from Archive',
      deleteBoard: 'Delete Board',
      showArchived: 'Show archived',
      archivedTag: 'Archived',
      noActiveBoards: 'All boards are archived or deleted.',
    },
    stackManager: {
      addStack: 'Add Stack',
      editStack: 'Edit Stack',
      stackPlaceholder: 'Stack title (e.g. QA)',
      wipLimitInput: 'WIP Limit (0 = unlimited)',
      wipUnlimitedHint: '0 = unlimited',
      createStack: 'Create',
      renameStack: 'Edit stack',
      moveStackLeft: 'Move stack left',
      moveStackRight: 'Move stack right',
      dragStackHint: 'Drag to reorder stack',
      dragBoardHint: 'Drag to reorder boards',
      deleteStack: 'Delete stack',
      saveRename: 'Save',
      columnMenu: 'Column Actions',
      columnGroupTitle: 'Column Group',
      collapseGroupSidebar: 'Collapse Column Group',
      expandGroupSidebar: 'Expand Column Group',
      parkColumnInGroup: 'Park in Column Group',
      restoreColumnToBoard: 'Restore to Board',
      dropColumnHere: 'Drag & drop columns here to park them',
      parkedColumnsHint: 'Drag back to board or click to inspect cards',
    },
  },
};
