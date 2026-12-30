import type { AppletPlugin, DeckBoard, GoaAccountInfo } from '../types/deck';

/**
 * Initial Nextcloud Deck boards and plugin registry for the interactive GTK3 preview.
 */
export const INITIAL_GOA_ACCOUNT: GoaAccountInfo = {
  id: 'account_1732512000_0',
  providerName: 'Nextcloud',
  presentationIdentity: 'mirko@cloud.linuxmint.local',
  baseUrl: 'https://cloud.linuxmint.local',
  deckApiVersion: 'v1.1',
  lastSyncIso: '2026-11-25T14:12:00Z',
  etagHits: 14,
};

export const INITIAL_BOARDS: DeckBoard[] = [
  {
    id: 101,
    title: 'Linux Mint 22.3 Applet',
    color: '#35A854',
    owner: 'mirko',
    labels: [
      { id: 1, title: 'Erledigt', color: '#31CC7C' },
      { id: 2, title: 'Zu überprüfen', color: '#317CCC' },
      { id: 3, title: 'Handlungsbedarf', color: '#FF7A66' },
      { id: 4, title: 'Später', color: '#F1DB50' },
    ],
    stacks: [
      { id: 10, title: 'Backlog', order: 0 },
      { id: 11, title: 'In Progress', order: 1, wipLimit: 2 },
      { id: 12, title: 'Review', order: 2, wipLimit: 3 },
      { id: 13, title: 'Done', order: 3 },
    ],
    cards: [
      {
        id: 1001,
        title: 'Bind Gio.Settings to Mint-Y dark/light switch',
        description:
          'Subscribe to `org.cinnamon.desktop.interface` `gtk-theme` and XDG Portal `color-scheme`.\n- Apply `Gtk.Settings.gtk_application_prefer_dark_theme`\n- Zero polling on the GLib main loop',
        stackId: 13,
        order: 0,
        duedate: null,
        labels: [{ id: 1, title: 'Erledigt', color: '#31CC7C' }],
        assignee: 'mirko',
        archived: false,
        lastModified: '2026-11-24T16:40:00Z',
        etag: '"a91f3c02"',
      },
      {
        id: 1002,
        title: 'Async Nextcloud discovery via Goa.Client',
        description:
          'Use `Goa.Client.new(cancellable, callback)` to resolve `owncloud`/`nextcloud` providers.\n- Fetch app token via `call_get_password`\n- Never write credentials to disk',
        stackId: 11,
        order: 0,
        duedate: '2026-11-26T17:30',
        labels: [
          { id: 3, title: 'Handlungsbedarf', color: '#FF7A66' },
          { id: 2, title: 'Zu überprüfen', color: '#317CCC' },
        ],
        assignee: 'mirko',
        archived: false,
        lastModified: '2026-11-25T10:15:00Z',
        etag: '"b72d11e8"',
      },
      {
        id: 1003,
        title: 'Conditional Deck delta sync with If-Modified-Since',
        description:
          'Send `If-Modified-Since` and `OCS-APIRequest: true` on `Soup.Session` over `Gio.AsyncResult`.\n- Skip JSON parsing on **HTTP 304**\n- Persist deltas in SQLite WAL cache',
        stackId: 11,
        order: 1,
        duedate: '2026-11-25T18:00',
        labels: [{ id: 3, title: 'Handlungsbedarf', color: '#FF7A66' }],
        assignee: 'mirko',
        archived: false,
        lastModified: '2026-11-25T13:50:00Z',
        etag: '"c48e992a"',
      },
      {
        id: 1008,
        title: 'Clarify Deck v1.1 attachment upload quota behavior',
        description:
          'Verify whether server-side upload limits return **HTTP 413** or **HTTP 507** on self-hosted Nextcloud 30.\n- [ ] Check OCS error payload\n- [ ] Confirm retry policy with team',
        stackId: 11,
        order: 2,
        duedate: '2026-11-28T16:00',
        labels: [{ id: 2, title: 'Zu überprüfen', color: '#317CCC' }],
        assignee: 'mirko',
        archived: false,
        lastModified: '2026-11-25T14:05:00Z',
        etag: '"d84a221f"',
      },
      {
        id: 1004,
        title: 'Isolate plugin hook execution with safe dispatch',
        description:
          'Wrap every plugin callback (`on_card_render`, `on_card_moved`, `on_sync_complete`) in fault-isolated handlers so third-party extensions never freeze GTK3.',
        stackId: 12,
        order: 0,
        duedate: '2026-11-27',
        labels: [{ id: 2, title: 'Zu überprüfen', color: '#317CCC' }],
        assignee: 'elena',
        archived: false,
        lastModified: '2026-11-25T11:05:00Z',
        etag: '"d12c504f"',
      },
      {
        id: 1005,
        title: 'Verify Gtk.ListBox model binding memory footprint',
        description:
          'Profile RSS under **250+ cards** with `Gio.ListStore` widget reuse.\n- Target: `< 35 MB RSS`\n- Target idle CPU: `0.0%`',
        stackId: 10,
        order: 0,
        duedate: '2026-11-29',
        labels: [{ id: 4, title: 'Später', color: '#F1DB50' }],
        assignee: 'mirko',
        archived: false,
        lastModified: '2026-11-23T09:20:00Z',
        etag: '"e09b771c"',
      },
      {
        id: 1006,
        title: 'Compile GNU gettext DE/EN message catalogs',
        description:
          'Generate `.mo` binaries from `locale/de/LC_MESSAGES/deck-kanban.po` and `en.po` inside `install.sh` with runtime locale fallback.',
        stackId: 10,
        order: 1,
        duedate: '2026-12-02',
        labels: [{ id: 4, title: 'Später', color: '#F1DB50' }],
        assignee: 'elena',
        archived: false,
        lastModified: '2026-11-22T18:10:00Z',
        etag: '"f31a884d"',
      },
      {
        id: 1007,
        title: 'GTK4 compatibility bridge adapter',
        description:
          'Provide `ui/gtk4/window.py` implementing the same `BaseWindow` interface while keeping GTK3 as default primary runtime on Linux Mint 22.3.',
        stackId: 12,
        order: 1,
        duedate: null,
        labels: [{ id: 2, title: 'Zu überprüfen', color: '#317CCC' }],
        assignee: 'mirko',
        archived: false,
        lastModified: '2026-11-24T14:00:00Z',
        etag: '"a20d193b"',
      },
    ],
  },
  {
    id: 102,
    title: 'Nextcloud Ops',
    color: '#2563EB',
    owner: 'mirko',
    labels: [
      { id: 10, title: 'Erledigt', color: '#31CC7C' },
      { id: 11, title: 'Zu überprüfen', color: '#317CCC' },
      { id: 12, title: 'Handlungsbedarf', color: '#FF7A66' },
      { id: 13, title: 'Später', color: '#F1DB50' },
    ],
    stacks: [
      { id: 20, title: 'Queued', order: 0 },
      { id: 21, title: 'Running', order: 1, wipLimit: 3 },
      { id: 22, title: 'Verified', order: 2 },
    ],
    cards: [
      {
        id: 2001,
        title: 'Upgrade Nextcloud Deck app to 1.14.x',
        description:
          'Validate REST API v1.1 `reorder` endpoint compatibility and verify OCS headers after upgrade.',
        stackId: 21,
        order: 0,
        duedate: '2026-11-26',
        labels: [{ id: 11, title: 'Zu überprüfen', color: '#317CCC' }],
        assignee: 'mirko',
        archived: false,
        lastModified: '2026-11-25T08:12:00Z',
        etag: '"77c12a01"',
      },
      {
        id: 2002,
        title: 'Rotate GOA app-specific token',
        description:
          'Verify seamless password refresh via `org.gnome.OnlineAccounts.PasswordBased` without breaking local SQLite cache.',
        stackId: 20,
        order: 0,
        duedate: '2026-11-24',
        labels: [{ id: 12, title: 'Handlungsbedarf', color: '#FF7A66' }],
        assignee: 'mirko',
        archived: false,
        lastModified: '2026-11-21T15:30:00Z',
        etag: '"88d45b22"',
      },
      {
        id: 2003,
        title: 'Automated nightly Borg snapshot verification',
        description: 'Confirm Nextcloud database and Deck attachment snapshots restore cleanly.',
        stackId: 22,
        order: 0,
        duedate: null,
        labels: [{ id: 10, title: 'Erledigt', color: '#31CC7C' }],
        assignee: 'elena',
        archived: false,
        lastModified: '2026-11-24T04:00:00Z',
        etag: '"99e78c33"',
      },
    ],
  },
];

export const INITIAL_PLUGINS: AppletPlugin[] = [
  {
    id: 'wip_limits',
    name: 'Stack WIP Limits',
    version: '1.0.0',
    author: 'Deck Kanban Core',
    enabled: true,
    hooks: ['on_stack_render', 'on_card_moved'],
    sourcePath: 'deck_kanban/plugins/builtin/wip_limits.py',
    summaryDe:
      'Überwacht konfigurierbare Karten-Limits pro Kanban-Spalte und zeigt bei Überschreitung einen visuellen Hinweis an.',
    summaryEn:
      'Enforces soft Work-In-Progress limits per stack and surfaces inline warnings when a column exceeds capacity.',
    config: {
      wipLimit: 3,
    },
  },
  {
    id: 'markdown_preview',
    name: 'Pango Markdown Renderer',
    version: '1.0.0',
    author: 'Deck Kanban Core',
    enabled: true,
    hooks: ['on_card_render', 'on_card_detail_open'],
    sourcePath: 'deck_kanban/plugins/builtin/markdown_preview.py',
    summaryDe:
      'Wandelt Deck-Markdown-Beschreibungen direkt in leichtgewichtiges Pango-Markup um (ohne WebKitGTK-Speicherbedarf).',
    summaryEn:
      'Converts Nextcloud Deck Markdown card descriptions into lightweight Pango markup without loading WebKitGTK.',
    config: {
      enableCodeBlocks: true,
    },
  },
  {
    id: 'due_date_notifier',
    name: 'Due Date Notifier',
    version: '1.0.0',
    author: 'Deck Kanban Core',
    enabled: true,
    hooks: ['on_sync_complete', 'on_card_updated'],
    sourcePath: 'deck_kanban/plugins/builtin/due_date_notifier.py',
    summaryDe:
      'Versendet native Linux-Mint-Benachrichtigungen über Gio.Notification für fällige oder überfällige Deck-Karten.',
    summaryEn:
      'Dispatches native desktop notifications via Gio.Notification when synced Deck cards approach or pass their due date.',
    config: {
      notifyHoursBefore: 24,
    },
  },
];
