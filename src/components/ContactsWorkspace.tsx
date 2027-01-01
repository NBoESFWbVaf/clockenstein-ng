import React, { forwardRef, useImperativeHandle, useMemo, useRef, useState } from 'react';
import {
  Check,
  Copy,
  Download,
  ExternalLink,
  Pencil,
  Plus,
  RefreshCw,
  Search,
  Star,
  Trash2,
  Upload,
  UserPlus,
  X,
} from 'lucide-react';
import type {
  ContactAddress,
  ContactEmail,
  ContactItem,
  ContactPhone,
  ContactSource,
} from '../types/clockenstein';
import {
  exportContactsVcard,
  exportContactVcard,
  parseVcards,
  sanitizeSafeUrl,
} from '../utils/contactsNotesUtils';

export interface ContactsWorkspaceHandle {
  startNewContact: () => void;
}

interface ContactsWorkspaceProps {
  contacts: ContactItem[];
  sources: ContactSource[];
  onSaveContact: (contact: ContactItem, isNew: boolean) => void;
  onDeleteContact: (contactId: string) => void;
  onToggleFavorite: (contactId: string) => void;
  onImportContacts: (imported: ContactItem[]) => { added: number; updated: number };
  onSyncCardDav: () => Promise<string>;
  onOpenSyncSettings: () => void;
}

const EMAIL_TYPE_LABELS: Record<ContactEmail['type'], string> = {
  work: 'Geschäftlich',
  home: 'Privat',
  other: 'Sonstige',
};

const PHONE_TYPE_LABELS: Record<ContactPhone['type'], string> = {
  mobile: 'Mobil',
  work: 'Geschäftlich',
  home: 'Privat',
  other: 'Sonstige',
};

const ADDR_TYPE_LABELS: Record<ContactAddress['type'], string> = {
  home: 'Privat',
  work: 'Geschäftlich',
  other: 'Sonstige',
};

function getInitials(contact: Pick<ContactItem, 'firstName' | 'lastName' | 'displayName'>): string {
  const f = contact.firstName.trim();
  const l = contact.lastName.trim();
  if (f && l) return `${f[0]}${l[0]}`.toUpperCase();
  const parts = contact.displayName.trim().split(/\s+/).filter(Boolean);
  if (parts.length >= 2) return `${parts[0][0]}${parts[parts.length - 1][0]}`.toUpperCase();
  return (contact.displayName.slice(0, 2) || '?').toUpperCase();
}

function formatBirthdayGerman(iso?: string): string {
  if (!iso) return '';
  if (/^\d{4}-\d{2}-\d{2}$/.test(iso)) {
    return `${iso.slice(8, 10)}.${iso.slice(5, 7)}.${iso.slice(0, 4)}`;
  }
  return iso;
}

function downloadTextFile(filename: string, content: string, mime = 'text/vcard;charset=utf-8'): void {
  const blob = new Blob([content], { type: mime });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  URL.revokeObjectURL(url);
}

interface ContactFormState {
  sourceId: string;
  firstName: string;
  lastName: string;
  displayName: string;
  organization: string;
  jobTitle: string;
  birthday: string;
  website: string;
  groupsText: string;
  notes: string;
  favorite: boolean;
  emails: ContactEmail[];
  phones: ContactPhone[];
  addresses: ContactAddress[];
}

function toFormState(contact: ContactItem | null, defaultSourceId: string): ContactFormState {
  if (!contact) {
    return {
      sourceId: defaultSourceId,
      firstName: '',
      lastName: '',
      displayName: '',
      organization: '',
      jobTitle: '',
      birthday: '',
      website: '',
      groupsText: '',
      notes: '',
      favorite: false,
      emails: [{ type: 'work', value: '' }],
      phones: [{ type: 'mobile', value: '' }],
      addresses: [],
    };
  }
  return {
    sourceId: contact.sourceId,
    firstName: contact.firstName,
    lastName: contact.lastName,
    displayName: contact.displayName,
    organization: contact.organization ?? '',
    jobTitle: contact.jobTitle ?? '',
    birthday: contact.birthday ?? '',
    website: contact.website ?? '',
    groupsText: contact.groups.join(', '),
    notes: contact.notes ?? '',
    favorite: contact.favorite,
    emails: contact.emails.length > 0 ? contact.emails.map((e) => ({ ...e })) : [{ type: 'work', value: '' }],
    phones: contact.phones.length > 0 ? contact.phones.map((p) => ({ ...p })) : [{ type: 'mobile', value: '' }],
    addresses: contact.addresses.map((a) => ({ ...a })),
  };
}

export const ContactsWorkspace = forwardRef<ContactsWorkspaceHandle, ContactsWorkspaceProps>(({
  contacts,
  sources,
  onSaveContact,
  onDeleteContact,
  onToggleFavorite,
  onImportContacts,
  onSyncCardDav,
  onOpenSyncSettings,
}, ref) => {
  const [search, setSearch] = useState('');
  const [selectedGroup, setSelectedGroup] = useState('');
  const [selectedSourceId, setSelectedSourceId] = useState('');
  const [favoritesOnly, setFavoritesOnly] = useState(false);
  const [selectedId, setSelectedId] = useState<string | null>(contacts[0]?.id ?? null);
  const [editing, setEditing] = useState(false);
  const [editingExistingId, setEditingExistingId] = useState<string | null>(null);
  const [form, setForm] = useState<ContactFormState>(() =>
    toFormState(null, sources[0]?.id ?? 'csrc_local')
  );
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);
  const [copiedKey, setCopiedKey] = useState<string | null>(null);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [syncing, setSyncing] = useState(false);

  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const carddavCount = useMemo(
    () => sources.filter((s) => s.provider === 'carddav').length,
    [sources]
  );

  const allGroups = useMemo(() => {
    const set = new Set<string>();
    for (const c of contacts) {
      for (const g of c.groups) {
        if (g.trim()) set.add(g.trim());
      }
    }
    return Array.from(set).sort((a, b) => a.localeCompare(b, 'de'));
  }, [contacts]);

  const filteredContacts = useMemo(() => {
    const q = search.trim().toLowerCase();
    return contacts
      .filter((c) => {
        if (favoritesOnly && !c.favorite) return false;
        if (selectedSourceId && c.sourceId !== selectedSourceId) return false;
        if (selectedGroup && !c.groups.includes(selectedGroup)) return false;
        if (!q) return true;
        const hay = [
          c.displayName,
          c.firstName,
          c.lastName,
          c.organization ?? '',
          c.jobTitle ?? '',
          c.notes ?? '',
          ...c.groups,
          ...c.emails.map((e) => e.value),
          ...c.phones.map((p) => p.value),
        ]
          .join(' ')
          .toLowerCase();
        return hay.includes(q);
      })
      .sort((a, b) => {
        const keyA = (a.lastName || a.displayName).toLocaleLowerCase('de');
        const keyB = (b.lastName || b.displayName).toLocaleLowerCase('de');
        return keyA.localeCompare(keyB, 'de') || a.firstName.localeCompare(b.firstName, 'de');
      });
  }, [contacts, favoritesOnly, search, selectedGroup, selectedSourceId]);

  const groupedByLetter = useMemo(() => {
    const groups: Array<{ letter: string; items: ContactItem[] }> = [];
    for (const c of filteredContacts) {
      const sortStr = (c.lastName || c.displayName || '#').trim();
      const firstChar = sortStr[0]?.toLocaleUpperCase('de') ?? '#';
      const letter = /[A-ZÄÖÜ]/.test(firstChar) ? firstChar : '#';
      const last = groups[groups.length - 1];
      if (last && last.letter === letter) {
        last.items.push(c);
      } else {
        groups.push({ letter, items: [c] });
      }
    }
    return groups;
  }, [filteredContacts]);

  const activeContact = useMemo(() => {
    if (!selectedId) return filteredContacts[0] ?? null;
    return contacts.find((c) => c.id === selectedId) ?? filteredContacts[0] ?? null;
  }, [contacts, filteredContacts, selectedId]);

  const handleCopy = async (key: string, text: string) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopiedKey(key);
      window.setTimeout(() => setCopiedKey((prev) => (prev === key ? null : prev)), 1500);
    } catch {
      setStatusMessage('Kopieren in die Zwischenablage nicht möglich.');
    }
  };

  const handleStartNew = () => {
    setEditingExistingId(null);
    setForm(toFormState(null, sources[0]?.id ?? 'csrc_local'));
    setEditing(true);
    setConfirmDeleteId(null);
  };

  useImperativeHandle(ref, () => ({
    startNewContact: handleStartNew,
  }));

  const handleStartEdit = (contact: ContactItem) => {
    setEditingExistingId(contact.id);
    setForm(toFormState(contact, sources[0]?.id ?? 'csrc_local'));
    setEditing(true);
    setConfirmDeleteId(null);
  };

  const handleSaveForm = (e: React.FormEvent) => {
    e.preventDefault();
    const firstName = form.firstName.trim();
    const lastName = form.lastName.trim();
    const organization = form.organization.trim();
    const displayName =
      form.displayName.trim() || `${firstName} ${lastName}`.trim() || organization;

    if (!displayName) {
      setStatusMessage('Bitte mindestens Name oder Organisation angeben.');
      return;
    }

    const existing = editingExistingId
      ? contacts.find((c) => c.id === editingExistingId) ?? null
      : null;
    const nowIso = new Date().toISOString();
    const source = sources.find((s) => s.id === form.sourceId);
    const isRemote = source?.provider === 'carddav';

    const nextContact: ContactItem = {
      id: existing?.id ?? `cnt_${Math.random().toString(36).slice(2, 11)}`,
      sourceId: form.sourceId || 'csrc_local',
      uid: existing?.uid ?? `clockenstein-cnt-${Math.random().toString(36).slice(2, 12)}@local`,
      firstName,
      lastName,
      displayName,
      organization: organization || undefined,
      jobTitle: form.jobTitle.trim() || undefined,
      emails: form.emails
        .map((em) => ({ type: em.type, value: em.value.trim() }))
        .filter((em) => em.value),
      phones: form.phones
        .map((ph) => ({ type: ph.type, value: ph.value.trim() }))
        .filter((ph) => ph.value),
      addresses: form.addresses
        .map((ad) => ({
          type: ad.type,
          street: ad.street.trim(),
          postalCode: ad.postalCode.trim(),
          city: ad.city.trim(),
          country: ad.country.trim(),
        }))
        .filter((ad) => ad.street || ad.postalCode || ad.city || ad.country),
      birthday: form.birthday.trim() || undefined,
      website: sanitizeSafeUrl(form.website) || undefined,
      groups: form.groupsText
        .split(',')
        .map((g) => g.trim())
        .filter(Boolean),
      notes: form.notes.trim() || undefined,
      favorite: form.favorite,
      createdAt: existing?.createdAt ?? nowIso,
      updatedAt: nowIso,
      remoteHref: existing?.remoteHref,
      etag: existing?.etag,
      syncDirty: isRemote || existing?.syncDirty,
    };

    onSaveContact(nextContact, !existing);
    setSelectedId(nextContact.id);
    setEditing(false);
    setEditingExistingId(null);
    setStatusMessage(existing ? 'Kontakt aktualisiert.' : 'Neuer Kontakt gespeichert.');
  };

  const handleImportFile = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = '';
    if (!file) return;
    try {
      const text = await file.text();
      const parsed = parseVcards(text, sources[0]?.id ?? 'csrc_local');
      if (parsed.length === 0) {
        setStatusMessage('Keine gültigen vCard-Einträge in der Datei gefunden.');
        return;
      }
      const { added, updated } = onImportContacts(parsed);
      setStatusMessage(`vCard importiert: ${added} neu, ${updated} aktualisiert.`);
    } catch (err) {
      setStatusMessage(err instanceof Error ? err.message : 'vCard-Import fehlgeschlagen.');
    }
  };

  const handleSyncClick = async () => {
    if (carddavCount === 0) {
      onOpenSyncSettings();
      return;
    }
    setSyncing(true);
    try {
      const msg = await onSyncCardDav();
      setStatusMessage(msg);
    } catch (err) {
      setStatusMessage(err instanceof Error ? err.message : 'CardDAV-Abgleich fehlgeschlagen.');
    } finally {
      setSyncing(false);
    }
  };

  const activeSourceName = activeContact
    ? sources.find((s) => s.id === activeContact.sourceId)?.name ?? 'Lokales Adressbuch'
    : '';
  const safeWebsite = sanitizeSafeUrl(activeContact?.website);

  return (
    <div className="flex h-full flex-col bg-slate-50 dark:bg-slate-950">
      {/* Kompakte Aktionsleiste (Titel 'Adressbuch' steht in der Topbar) */}
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 bg-white px-5 py-3 dark:border-slate-800 dark:bg-slate-900">
        <p className="text-xs text-slate-500 tabular-nums dark:text-slate-400">
          {contacts.length} Kontakte · {carddavCount > 0 ? `${carddavCount} CardDAV-Konto` : 'Lokal & vCard 3.0/4.0'}
        </p>

        <div className="flex flex-wrap items-center gap-2">
          <input
            ref={fileInputRef}
            type="file"
            accept=".vcf,text/vcard"
            className="hidden"
            onChange={handleImportFile}
          />
          <button
            type="button"
            onClick={handleSyncClick}
            disabled={syncing}
            className="inline-flex items-center gap-1.5 rounded-md border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-200 dark:hover:bg-slate-700"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${syncing ? 'animate-spin' : ''}`} />
            {syncing ? 'Abgleich…' : carddavCount > 0 ? 'CardDAV abgleichen' : 'CardDAV einrichten'}
          </button>
          <button
            type="button"
            onClick={() => fileInputRef.current?.click()}
            className="inline-flex items-center gap-1.5 rounded-md border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-200 dark:hover:bg-slate-700"
          >
            <Upload className="h-3.5 w-3.5" />
            .vcf importieren
          </button>
          <button
            type="button"
            onClick={() => {
              if (filteredContacts.length === 0) {
                setStatusMessage('Keine Kontakte zum Exportieren vorhanden.');
                return;
              }
              downloadTextFile('clockenstein-kontakte.vcf', exportContactsVcard(filteredContacts));
              setStatusMessage(`${filteredContacts.length} Kontakt(e) als .vcf exportiert.`);
            }}
            className="inline-flex items-center gap-1.5 rounded-md border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-200 dark:hover:bg-slate-700"
          >
            <Download className="h-3.5 w-3.5" />
            .vcf exportieren
          </button>
        </div>
      </div>

      {statusMessage && (
        <div className="flex items-center justify-between gap-2 border-b border-emerald-200 bg-emerald-50/70 px-5 py-2 text-xs text-emerald-900 dark:border-emerald-900/60 dark:bg-emerald-950/40 dark:text-emerald-200">
          <span>{statusMessage}</span>
          <button
            type="button"
            onClick={() => setStatusMessage(null)}
            className="rounded p-0.5 hover:bg-emerald-100 dark:hover:bg-emerald-900/60"
            aria-label="Hinweis schließen"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      )}

      {/* Master-Detail-Bereich */}
      <div className="grid min-h-0 flex-1 grid-cols-1 md:grid-cols-[320px_1fr]">
        {/* Linke Liste */}
        <div className="flex min-h-0 flex-col border-b border-slate-200 bg-white md:border-b-0 md:border-r dark:border-slate-800 dark:bg-slate-900">
          <div className="space-y-2 border-b border-slate-200 p-3 dark:border-slate-800">
            <div className="relative">
              <Search className="pointer-events-none absolute left-2.5 top-2 h-3.5 w-3.5 text-slate-400" />
              <input
                type="search"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Kontakte durchsuchen…"
                className="w-full rounded-md border border-slate-200 bg-slate-50 py-1.5 pl-8 pr-3 text-xs text-slate-900 placeholder:text-slate-400 focus:border-[#1E8E5A] focus:bg-white focus:outline-none dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100"
              />
            </div>

            <div className="flex items-center gap-2">
              <select
                value={selectedGroup}
                onChange={(e) => setSelectedGroup(e.target.value)}
                aria-label="Nach Gruppe filtern"
                className="min-w-0 flex-1 rounded-md border border-slate-200 bg-white px-2 py-1 text-xs text-slate-700 focus:border-[#1E8E5A] focus:outline-none dark:border-slate-700 dark:bg-slate-950 dark:text-slate-200"
              >
                <option value="">Alle Gruppen</option>
                {allGroups.map((g) => (
                  <option key={g} value={g}>
                    {g}
                  </option>
                ))}
              </select>

              <button
                type="button"
                onClick={() => setFavoritesOnly((prev) => !prev)}
                className={`inline-flex items-center gap-1 rounded-md border px-2.5 py-1 text-xs font-medium transition-colors ${
                  favoritesOnly
                    ? 'border-amber-300 bg-amber-50 text-amber-800 dark:border-amber-700 dark:bg-amber-950/50 dark:text-amber-300'
                    : 'border-slate-200 bg-white text-slate-600 hover:bg-slate-50 dark:border-slate-700 dark:bg-slate-950 dark:text-slate-300'
                }`}
              >
                <Star className={`h-3 w-3 ${favoritesOnly ? 'fill-amber-500 text-amber-500' : ''}`} />
                Favoriten
              </button>
            </div>

            {sources.length > 1 && (
              <select
                value={selectedSourceId}
                onChange={(e) => setSelectedSourceId(e.target.value)}
                aria-label="Nach Adressbuch filtern"
                className="w-full rounded-md border border-slate-200 bg-white px-2 py-1 text-xs text-slate-700 focus:border-[#1E8E5A] focus:outline-none dark:border-slate-700 dark:bg-slate-950 dark:text-slate-200"
              >
                <option value="">Alle Adressbücher</option>
                {sources.map((src) => (
                  <option key={src.id} value={src.id}>
                    {src.name}
                  </option>
                ))}
              </select>
            )}
          </div>

          <div className="min-h-0 flex-1 overflow-y-auto p-2">
            {groupedByLetter.length === 0 ? (
              <div className="px-3 py-10 text-center text-xs text-slate-500 dark:text-slate-400">
                {search || selectedGroup || favoritesOnly
                  ? 'Keine Kontakte für diesen Filter gefunden.'
                  : 'Noch keine Kontakte vorhanden.'}
              </div>
            ) : (
              groupedByLetter.map((grp) => (
                <div key={grp.letter} className="mb-2">
                  <div className="px-2.5 py-1 text-[11px] font-semibold uppercase tracking-wider text-slate-400 dark:text-slate-500">
                    {grp.letter}
                  </div>
                  <div className="space-y-0.5">
                    {grp.items.map((contact) => {
                      const isSelected = !editing && activeContact?.id === contact.id;
                      const subtitle =
                        contact.organization ||
                        contact.emails[0]?.value ||
                        contact.phones[0]?.value ||
                        'Kein Zusatz';
                      return (
                        <button
                          key={contact.id}
                          type="button"
                          onClick={() => {
                            setSelectedId(contact.id);
                            setEditing(false);
                            setConfirmDeleteId(null);
                          }}
                          className={`flex w-full items-center gap-2.5 rounded-md px-2.5 py-2 text-left transition-colors ${
                            isSelected
                              ? 'bg-emerald-50 text-emerald-950 dark:bg-emerald-950/50 dark:text-emerald-100'
                              : 'text-slate-800 hover:bg-slate-100/80 dark:text-slate-200 dark:hover:bg-slate-800/70'
                          }`}
                        >
                          <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-emerald-600/10 text-xs font-semibold text-[#1E8E5A] dark:bg-emerald-500/20 dark:text-emerald-300">
                            {getInitials(contact)}
                          </span>
                          <span className="min-w-0 flex-1">
                            <span className="block truncate text-sm font-medium">
                              {contact.displayName}
                            </span>
                            <span className="block truncate text-xs text-slate-500 dark:text-slate-400">
                              {subtitle}
                            </span>
                          </span>
                          {contact.favorite && (
                            <Star className="h-3.5 w-3.5 shrink-0 fill-amber-400 text-amber-500" />
                          )}
                        </button>
                      );
                    })}
                  </div>
                </div>
              ))
            )}
          </div>
        </div>

        {/* Rechte Detail- / Bearbeitungsansicht */}
        <div className="min-h-0 overflow-y-auto p-6">
          {editing ? (
            <form
              onSubmit={handleSaveForm}
              className="mx-auto max-w-2xl space-y-5 rounded-lg border border-slate-200 bg-white p-6 dark:border-slate-800 dark:bg-slate-900"
            >
              <div className="flex items-center justify-between border-b border-slate-200 pb-3 dark:border-slate-800">
                <h3 className="text-base font-semibold text-slate-900 dark:text-slate-100">
                  {editingExistingId ? 'Kontakt bearbeiten' : 'Neuer Kontakt'}
                </h3>
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={() => setEditing(false)}
                    className="rounded-md border border-slate-200 px-3 py-1.5 text-xs font-medium text-slate-600 hover:bg-slate-50 dark:border-slate-700 dark:text-slate-300 dark:hover:bg-slate-800"
                  >
                    Abbrechen
                  </button>
                  <button
                    type="submit"
                    className="rounded-md bg-[#1E8E5A] px-3.5 py-1.5 text-xs font-medium text-white hover:bg-[#18754A]"
                  >
                    Speichern
                  </button>
                </div>
              </div>

              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                {sources.length > 1 && (
                  <label className="block sm:col-span-2">
                    <span className="mb-1 block text-xs font-medium text-slate-600 dark:text-slate-400">
                      Adressbuch
                    </span>
                    <select
                      value={form.sourceId}
                      onChange={(e) => setForm((f) => ({ ...f, sourceId: e.target.value }))}
                      className="w-full rounded-md border border-slate-200 bg-white px-3 py-1.5 text-sm text-slate-900 dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100"
                    >
                      {sources.map((s) => (
                        <option key={s.id} value={s.id}>
                          {s.name}
                        </option>
                      ))}
                    </select>
                  </label>
                )}

                <label className="block">
                  <span className="mb-1 block text-xs font-medium text-slate-600 dark:text-slate-400">
                    Vorname
                  </span>
                  <input
                    type="text"
                    value={form.firstName}
                    onChange={(e) => setForm((f) => ({ ...f, firstName: e.target.value }))}
                    className="w-full rounded-md border border-slate-200 bg-white px-3 py-1.5 text-sm text-slate-900 focus:border-[#1E8E5A] focus:outline-none dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100"
                  />
                </label>

                <label className="block">
                  <span className="mb-1 block text-xs font-medium text-slate-600 dark:text-slate-400">
                    Nachname
                  </span>
                  <input
                    type="text"
                    value={form.lastName}
                    onChange={(e) => setForm((f) => ({ ...f, lastName: e.target.value }))}
                    className="w-full rounded-md border border-slate-200 bg-white px-3 py-1.5 text-sm text-slate-900 focus:border-[#1E8E5A] focus:outline-none dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100"
                  />
                </label>

                <label className="block sm:col-span-2">
                  <span className="mb-1 block text-xs font-medium text-slate-600 dark:text-slate-400">
                    Anzeigename
                  </span>
                  <input
                    type="text"
                    value={form.displayName}
                    onChange={(e) => setForm((f) => ({ ...f, displayName: e.target.value }))}
                    placeholder="Optional – wird sonst aus Vor- und Nachname gebildet"
                    className="w-full rounded-md border border-slate-200 bg-white px-3 py-1.5 text-sm text-slate-900 focus:border-[#1E8E5A] focus:outline-none dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100"
                  />
                </label>

                <label className="block">
                  <span className="mb-1 block text-xs font-medium text-slate-600 dark:text-slate-400">
                    Organisation
                  </span>
                  <input
                    type="text"
                    value={form.organization}
                    onChange={(e) => setForm((f) => ({ ...f, organization: e.target.value }))}
                    className="w-full rounded-md border border-slate-200 bg-white px-3 py-1.5 text-sm text-slate-900 focus:border-[#1E8E5A] focus:outline-none dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100"
                  />
                </label>

                <label className="block">
                  <span className="mb-1 block text-xs font-medium text-slate-600 dark:text-slate-400">
                    Position
                  </span>
                  <input
                    type="text"
                    value={form.jobTitle}
                    onChange={(e) => setForm((f) => ({ ...f, jobTitle: e.target.value }))}
                    className="w-full rounded-md border border-slate-200 bg-white px-3 py-1.5 text-sm text-slate-900 focus:border-[#1E8E5A] focus:outline-none dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100"
                  />
                </label>

                <label className="block">
                  <span className="mb-1 block text-xs font-medium text-slate-600 dark:text-slate-400">
                    Geburtstag
                  </span>
                  <input
                    type="date"
                    value={form.birthday}
                    onChange={(e) => setForm((f) => ({ ...f, birthday: e.target.value }))}
                    className="w-full rounded-md border border-slate-200 bg-white px-3 py-1.5 text-sm tabular-nums text-slate-900 focus:border-[#1E8E5A] focus:outline-none dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100"
                  />
                </label>

                <label className="block">
                  <span className="mb-1 block text-xs font-medium text-slate-600 dark:text-slate-400">
                    Webseite
                  </span>
                  <input
                    type="url"
                    value={form.website}
                    onChange={(e) => setForm((f) => ({ ...f, website: e.target.value }))}
                    placeholder="https://…"
                    className="w-full rounded-md border border-slate-200 bg-white px-3 py-1.5 text-sm text-slate-900 focus:border-[#1E8E5A] focus:outline-none dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100"
                  />
                </label>

                <label className="block sm:col-span-2">
                  <span className="mb-1 block text-xs font-medium text-slate-600 dark:text-slate-400">
                    Gruppen (kommagetrennt)
                  </span>
                  <input
                    type="text"
                    value={form.groupsText}
                    onChange={(e) => setForm((f) => ({ ...f, groupsText: e.target.value }))}
                    placeholder="z. B. Arbeit, Projekt, Familie"
                    className="w-full rounded-md border border-slate-200 bg-white px-3 py-1.5 text-sm text-slate-900 focus:border-[#1E8E5A] focus:outline-none dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100"
                  />
                </label>
              </div>

              {/* E-Mails */}
              <div className="space-y-2 border-t border-slate-200 pt-4 dark:border-slate-800">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-semibold uppercase tracking-wide text-slate-500 dark:text-slate-400">
                    E-Mail-Adressen
                  </span>
                  <button
                    type="button"
                    onClick={() =>
                      setForm((f) => ({ ...f, emails: [...f.emails, { type: 'work', value: '' }] }))
                    }
                    className="inline-flex items-center gap-1 text-xs font-medium text-[#1E8E5A] hover:underline"
                  >
                    <Plus className="h-3.5 w-3.5" /> Hinzufügen
                  </button>
                </div>
                {form.emails.map((em, idx) => (
                  <div key={idx} className="flex items-center gap-2">
                    <select
                      value={em.type}
                      onChange={(e) =>
                        setForm((f) => ({
                          ...f,
                          emails: f.emails.map((it, i) =>
                            i === idx ? { ...it, type: e.target.value as ContactEmail['type'] } : it
                          ),
                        }))
                      }
                      className="rounded-md border border-slate-200 bg-white px-2 py-1.5 text-xs dark:border-slate-700 dark:bg-slate-950 dark:text-slate-200"
                    >
                      <option value="work">Geschäftlich</option>
                      <option value="home">Privat</option>
                      <option value="other">Sonstige</option>
                    </select>
                    <input
                      type="email"
                      value={em.value}
                      placeholder="name@beispiel.de"
                      onChange={(e) =>
                        setForm((f) => ({
                          ...f,
                          emails: f.emails.map((it, i) =>
                            i === idx ? { ...it, value: e.target.value } : it
                          ),
                        }))
                      }
                      className="min-w-0 flex-1 rounded-md border border-slate-200 bg-white px-3 py-1.5 text-sm dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100"
                    />
                    <button
                      type="button"
                      onClick={() =>
                        setForm((f) => ({ ...f, emails: f.emails.filter((_, i) => i !== idx) }))
                      }
                      className="rounded p-1 text-slate-400 hover:text-red-600"
                      aria-label="E-Mail entfernen"
                    >
                      <X className="h-4 w-4" />
                    </button>
                  </div>
                ))}
              </div>

              {/* Telefonnummern */}
              <div className="space-y-2 border-t border-slate-200 pt-4 dark:border-slate-800">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-semibold uppercase tracking-wide text-slate-500 dark:text-slate-400">
                    Telefonnummern
                  </span>
                  <button
                    type="button"
                    onClick={() =>
                      setForm((f) => ({ ...f, phones: [...f.phones, { type: 'mobile', value: '' }] }))
                    }
                    className="inline-flex items-center gap-1 text-xs font-medium text-[#1E8E5A] hover:underline"
                  >
                    <Plus className="h-3.5 w-3.5" /> Hinzufügen
                  </button>
                </div>
                {form.phones.map((ph, idx) => (
                  <div key={idx} className="flex items-center gap-2">
                    <select
                      value={ph.type}
                      onChange={(e) =>
                        setForm((f) => ({
                          ...f,
                          phones: f.phones.map((it, i) =>
                            i === idx ? { ...it, type: e.target.value as ContactPhone['type'] } : it
                          ),
                        }))
                      }
                      className="rounded-md border border-slate-200 bg-white px-2 py-1.5 text-xs dark:border-slate-700 dark:bg-slate-950 dark:text-slate-200"
                    >
                      <option value="mobile">Mobil</option>
                      <option value="work">Geschäftlich</option>
                      <option value="home">Privat</option>
                      <option value="other">Sonstige</option>
                    </select>
                    <input
                      type="tel"
                      value={ph.value}
                      placeholder="+49 …"
                      onChange={(e) =>
                        setForm((f) => ({
                          ...f,
                          phones: f.phones.map((it, i) =>
                            i === idx ? { ...it, value: e.target.value } : it
                          ),
                        }))
                      }
                      className="min-w-0 flex-1 rounded-md border border-slate-200 bg-white px-3 py-1.5 text-sm tabular-nums dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100"
                    />
                    <button
                      type="button"
                      onClick={() =>
                        setForm((f) => ({ ...f, phones: f.phones.filter((_, i) => i !== idx) }))
                      }
                      className="rounded p-1 text-slate-400 hover:text-red-600"
                      aria-label="Telefon entfernen"
                    >
                      <X className="h-4 w-4" />
                    </button>
                  </div>
                ))}
              </div>

              {/* Adressen */}
              <div className="space-y-2 border-t border-slate-200 pt-4 dark:border-slate-800">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-semibold uppercase tracking-wide text-slate-500 dark:text-slate-400">
                    Adressen
                  </span>
                  <button
                    type="button"
                    onClick={() =>
                      setForm((f) => ({
                        ...f,
                        addresses: [
                          ...f.addresses,
                          { type: 'home', street: '', postalCode: '', city: '', country: '' },
                        ],
                      }))
                    }
                    className="inline-flex items-center gap-1 text-xs font-medium text-[#1E8E5A] hover:underline"
                  >
                    <Plus className="h-3.5 w-3.5" /> Hinzufügen
                  </button>
                </div>
                {form.addresses.map((ad, idx) => (
                  <div
                    key={idx}
                    className="grid grid-cols-1 gap-2 border-b border-slate-100 pb-3 sm:grid-cols-12 dark:border-slate-800"
                  >
                    <select
                      value={ad.type}
                      onChange={(e) =>
                        setForm((f) => ({
                          ...f,
                          addresses: f.addresses.map((it, i) =>
                            i === idx ? { ...it, type: e.target.value as ContactAddress['type'] } : it
                          ),
                        }))
                      }
                      className="rounded-md border border-slate-200 bg-white px-2 py-1.5 text-xs sm:col-span-3 dark:border-slate-700 dark:bg-slate-950 dark:text-slate-200"
                    >
                      <option value="home">Privat</option>
                      <option value="work">Geschäftlich</option>
                      <option value="other">Sonstige</option>
                    </select>
                    <input
                      type="text"
                      value={ad.street}
                      placeholder="Straße & Nr."
                      onChange={(e) =>
                        setForm((f) => ({
                          ...f,
                          addresses: f.addresses.map((it, i) =>
                            i === idx ? { ...it, street: e.target.value } : it
                          ),
                        }))
                      }
                      className="rounded-md border border-slate-200 bg-white px-2.5 py-1.5 text-xs sm:col-span-8 dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100"
                    />
                    <button
                      type="button"
                      onClick={() =>
                        setForm((f) => ({ ...f, addresses: f.addresses.filter((_, i) => i !== idx) }))
                      }
                      className="flex items-center justify-center rounded p-1 text-slate-400 hover:text-red-600 sm:col-span-1"
                      aria-label="Adresse entfernen"
                    >
                      <X className="h-4 w-4" />
                    </button>
                    <input
                      type="text"
                      value={ad.postalCode}
                      placeholder="PLZ"
                      onChange={(e) =>
                        setForm((f) => ({
                          ...f,
                          addresses: f.addresses.map((it, i) =>
                            i === idx ? { ...it, postalCode: e.target.value } : it
                          ),
                        }))
                      }
                      className="rounded-md border border-slate-200 bg-white px-2.5 py-1.5 text-xs tabular-nums sm:col-span-3 dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100"
                    />
                    <input
                      type="text"
                      value={ad.city}
                      placeholder="Ort"
                      onChange={(e) =>
                        setForm((f) => ({
                          ...f,
                          addresses: f.addresses.map((it, i) =>
                            i === idx ? { ...it, city: e.target.value } : it
                          ),
                        }))
                      }
                      className="rounded-md border border-slate-200 bg-white px-2.5 py-1.5 text-xs sm:col-span-5 dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100"
                    />
                    <input
                      type="text"
                      value={ad.country}
                      placeholder="Land"
                      onChange={(e) =>
                        setForm((f) => ({
                          ...f,
                          addresses: f.addresses.map((it, i) =>
                            i === idx ? { ...it, country: e.target.value } : it
                          ),
                        }))
                      }
                      className="rounded-md border border-slate-200 bg-white px-2.5 py-1.5 text-xs sm:col-span-4 dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100"
                    />
                  </div>
                ))}
              </div>

              {/* Notizen + Favorit */}
              <div className="space-y-3 border-t border-slate-200 pt-4 dark:border-slate-800">
                <label className="block">
                  <span className="mb-1 block text-xs font-medium text-slate-600 dark:text-slate-400">
                    Notizen
                  </span>
                  <textarea
                    rows={3}
                    value={form.notes}
                    onChange={(e) => setForm((f) => ({ ...f, notes: e.target.value }))}
                    className="w-full rounded-md border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 focus:border-[#1E8E5A] focus:outline-none dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100"
                  />
                </label>

                <label className="inline-flex cursor-pointer items-center gap-2 text-xs text-slate-700 dark:text-slate-300">
                  <input
                    type="checkbox"
                    checked={form.favorite}
                    onChange={(e) => setForm((f) => ({ ...f, favorite: e.target.checked }))}
                    className="rounded border-slate-300 text-[#1E8E5A] focus:ring-[#1E8E5A]"
                  />
                  Als Favorit markieren
                </label>
              </div>
            </form>
          ) : !activeContact ? (
            <div className="mx-auto flex max-w-md flex-col items-center justify-center rounded-lg border border-slate-200 bg-white px-6 py-14 text-center dark:border-slate-800 dark:bg-slate-900">
              <UserPlus className="mb-3 h-8 w-8 text-slate-400" />
              <h3 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
                Kein Kontakt ausgewählt
              </h3>
              <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">
                Legen Sie einen neuen Kontakt an oder importieren Sie eine vCard-Datei (.vcf).
              </p>
              <button
                type="button"
                onClick={handleStartNew}
                className="mt-4 inline-flex items-center gap-1.5 rounded-md bg-[#1E8E5A] px-3.5 py-1.5 text-xs font-medium text-white hover:bg-[#18754A]"
              >
                <UserPlus className="h-3.5 w-3.5" />
                Ersten Kontakt anlegen
              </button>
            </div>
          ) : (
            <div className="mx-auto max-w-2xl rounded-lg border border-slate-200 bg-white p-6 dark:border-slate-800 dark:bg-slate-900">
              {/* Header */}
              <div className="flex flex-wrap items-start justify-between gap-4 border-b border-slate-200 pb-5 dark:border-slate-800">
                <div className="flex items-center gap-4">
                  <div className="flex h-14 w-14 shrink-0 items-center justify-center rounded-full bg-emerald-600/12 text-lg font-semibold text-[#1E8E5A] dark:bg-emerald-500/20 dark:text-emerald-300">
                    {getInitials(activeContact)}
                  </div>
                  <div>
                    <h3 className="text-lg font-semibold text-slate-900 dark:text-slate-100">
                      {activeContact.displayName}
                    </h3>
                    {(activeContact.jobTitle || activeContact.organization) && (
                      <p className="text-sm text-slate-600 dark:text-slate-300">
                        {[activeContact.jobTitle, activeContact.organization]
                          .filter(Boolean)
                          .join(' · ')}
                      </p>
                    )}
                    <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">
                      {[activeSourceName, ...activeContact.groups].filter(Boolean).join(' · ')}
                    </p>
                  </div>
                </div>

                <div className="flex items-center gap-1.5">
                  <button
                    type="button"
                    onClick={() => onToggleFavorite(activeContact.id)}
                    title="Favorit umschalten"
                    className="rounded-md border border-slate-200 p-1.5 text-slate-500 hover:bg-slate-50 dark:border-slate-700 dark:text-slate-300 dark:hover:bg-slate-800"
                  >
                    <Star
                      className={`h-4 w-4 ${
                        activeContact.favorite ? 'fill-amber-400 text-amber-500' : ''
                      }`}
                    />
                  </button>
                  <button
                    type="button"
                    onClick={() => handleStartEdit(activeContact)}
                    className="inline-flex items-center gap-1.5 rounded-md bg-[#1E8E5A] px-3 py-1.5 text-xs font-medium text-white hover:bg-[#18754A]"
                  >
                    <Pencil className="h-3.5 w-3.5" />
                    Bearbeiten
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      const slug =
                        activeContact.displayName
                          .toLowerCase()
                          .replace(/[^a-z0-9]+/g, '-')
                          .replace(/^-|-$/g, '') || 'kontakt';
                      downloadTextFile(`${slug}.vcf`, exportContactVcard(activeContact));
                      setStatusMessage(`„${activeContact.displayName}“ als .vcf exportiert.`);
                    }}
                    className="inline-flex items-center gap-1 rounded-md border border-slate-200 px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 dark:border-slate-700 dark:text-slate-200 dark:hover:bg-slate-800"
                  >
                    <Download className="h-3.5 w-3.5" />
                    vCard
                  </button>
                  <button
                    type="button"
                    onClick={() => setConfirmDeleteId(activeContact.id)}
                    className="rounded-md border border-slate-200 p-1.5 text-slate-500 hover:border-red-300 hover:text-red-600 dark:border-slate-700 dark:text-slate-400 dark:hover:text-red-400"
                    title="Kontakt löschen"
                  >
                    <Trash2 className="h-4 w-4" />
                  </button>
                </div>
              </div>

              {confirmDeleteId === activeContact.id && (
                <div className="mt-4 flex items-center justify-between gap-3 rounded-md border border-red-200 bg-red-50 px-3.5 py-2.5 text-xs text-red-900 dark:border-red-900/60 dark:bg-red-950/40 dark:text-red-200">
                  <span>Kontakt „{activeContact.displayName}“ wirklich löschen?</span>
                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      onClick={() => setConfirmDeleteId(null)}
                      className="rounded border border-red-200 bg-white px-2.5 py-1 text-xs font-medium text-slate-700 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-200"
                    >
                      Abbrechen
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        onDeleteContact(activeContact.id);
                        setConfirmDeleteId(null);
                        setSelectedId(null);
                        setStatusMessage('Kontakt gelöscht.');
                      }}
                      className="rounded bg-red-600 px-2.5 py-1 text-xs font-medium text-white hover:bg-red-700"
                    >
                      Löschen
                    </button>
                  </div>
                </div>
              )}

              {/* Detailzeilen */}
              <dl className="mt-5 divide-y divide-slate-100 text-sm dark:divide-slate-800/80">
                {activeContact.emails.map((em, idx) => {
                  const key = `email-${idx}`;
                  return (
                    <div key={key} className="flex items-center justify-between gap-4 py-3">
                      <dt className="w-36 shrink-0 text-xs text-slate-500 dark:text-slate-400">
                        E-Mail · {EMAIL_TYPE_LABELS[em.type]}
                      </dt>
                      <dd className="min-w-0 flex-1 truncate text-slate-900 dark:text-slate-100">
                        <a
                          href={`mailto:${em.value}`}
                          className="hover:text-[#1E8E5A] hover:underline"
                        >
                          {em.value}
                        </a>
                      </dd>
                      <button
                        type="button"
                        onClick={() => handleCopy(key, em.value)}
                        className="inline-flex items-center gap-1 rounded px-2 py-1 text-xs text-slate-500 hover:bg-slate-100 hover:text-slate-800 dark:text-slate-400 dark:hover:bg-slate-800 dark:hover:text-slate-200"
                      >
                        {copiedKey === key ? (
                          <>
                            <Check className="h-3.5 w-3.5 text-[#1E8E5A]" /> Kopiert
                          </>
                        ) : (
                          <>
                            <Copy className="h-3.5 w-3.5" /> Kopieren
                          </>
                        )}
                      </button>
                    </div>
                  );
                })}

                {activeContact.phones.map((ph, idx) => {
                  const key = `phone-${idx}`;
                  return (
                    <div key={key} className="flex items-center justify-between gap-4 py-3">
                      <dt className="w-36 shrink-0 text-xs text-slate-500 dark:text-slate-400">
                        Telefon · {PHONE_TYPE_LABELS[ph.type]}
                      </dt>
                      <dd className="min-w-0 flex-1 font-mono text-sm tabular-nums text-slate-900 dark:text-slate-100">
                        {ph.value}
                      </dd>
                      <button
                        type="button"
                        onClick={() => handleCopy(key, ph.value)}
                        className="inline-flex items-center gap-1 rounded px-2 py-1 text-xs text-slate-500 hover:bg-slate-100 hover:text-slate-800 dark:text-slate-400 dark:hover:bg-slate-800 dark:hover:text-slate-200"
                      >
                        {copiedKey === key ? (
                          <>
                            <Check className="h-3.5 w-3.5 text-[#1E8E5A]" /> Kopiert
                          </>
                        ) : (
                          <>
                            <Copy className="h-3.5 w-3.5" /> Kopieren
                          </>
                        )}
                      </button>
                    </div>
                  );
                })}

                {activeContact.addresses.map((ad, idx) => {
                  const key = `addr-${idx}`;
                  const formatted = [
                    ad.street,
                    `${ad.postalCode} ${ad.city}`.trim(),
                    ad.country,
                  ]
                    .filter(Boolean)
                    .join(', ');
                  return (
                    <div key={key} className="flex items-center justify-between gap-4 py-3">
                      <dt className="w-36 shrink-0 text-xs text-slate-500 dark:text-slate-400">
                        Adresse · {ADDR_TYPE_LABELS[ad.type]}
                      </dt>
                      <dd className="min-w-0 flex-1 text-slate-900 dark:text-slate-100">
                        {formatted}
                      </dd>
                      <button
                        type="button"
                        onClick={() => handleCopy(key, formatted)}
                        className="inline-flex items-center gap-1 rounded px-2 py-1 text-xs text-slate-500 hover:bg-slate-100 hover:text-slate-800 dark:text-slate-400 dark:hover:bg-slate-800 dark:hover:text-slate-200"
                      >
                        {copiedKey === key ? (
                          <>
                            <Check className="h-3.5 w-3.5 text-[#1E8E5A]" /> Kopiert
                          </>
                        ) : (
                          <>
                            <Copy className="h-3.5 w-3.5" /> Kopieren
                          </>
                        )}
                      </button>
                    </div>
                  );
                })}

                {activeContact.birthday && (
                  <div className="flex items-center justify-between gap-4 py-3">
                    <dt className="w-36 shrink-0 text-xs text-slate-500 dark:text-slate-400">
                      Geburtstag
                    </dt>
                    <dd className="min-w-0 flex-1 tabular-nums text-slate-900 dark:text-slate-100">
                      {formatBirthdayGerman(activeContact.birthday)}
                    </dd>
                    <button
                      type="button"
                      onClick={() => handleCopy('birthday', formatBirthdayGerman(activeContact.birthday))}
                      className="inline-flex items-center gap-1 rounded px-2 py-1 text-xs text-slate-500 hover:bg-slate-100 hover:text-slate-800 dark:text-slate-400 dark:hover:bg-slate-800 dark:hover:text-slate-200"
                    >
                      {copiedKey === 'birthday' ? (
                        <>
                          <Check className="h-3.5 w-3.5 text-[#1E8E5A]" /> Kopiert
                        </>
                      ) : (
                        <>
                          <Copy className="h-3.5 w-3.5" /> Kopieren
                        </>
                      )}
                    </button>
                  </div>
                )}

                {safeWebsite && (
                  <div className="flex items-center justify-between gap-4 py-3">
                    <dt className="w-36 shrink-0 text-xs text-slate-500 dark:text-slate-400">
                      Webseite
                    </dt>
                    <dd className="min-w-0 flex-1 truncate">
                      <a
                        href={safeWebsite}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="inline-flex items-center gap-1 text-[#1E8E5A] hover:underline"
                      >
                        {safeWebsite}
                        <ExternalLink className="h-3.5 w-3.5 shrink-0" />
                      </a>
                    </dd>
                    <button
                      type="button"
                      onClick={() => handleCopy('website', safeWebsite)}
                      className="inline-flex items-center gap-1 rounded px-2 py-1 text-xs text-slate-500 hover:bg-slate-100 hover:text-slate-800 dark:text-slate-400 dark:hover:bg-slate-800 dark:hover:text-slate-200"
                    >
                      {copiedKey === 'website' ? (
                        <>
                          <Check className="h-3.5 w-3.5 text-[#1E8E5A]" /> Kopiert
                        </>
                      ) : (
                        <>
                          <Copy className="h-3.5 w-3.5" /> Kopieren
                        </>
                      )}
                    </button>
                  </div>
                )}

                {activeContact.notes && (
                  <div className="py-3">
                    <dt className="mb-1 text-xs text-slate-500 dark:text-slate-400">Notizen</dt>
                    <dd className="whitespace-pre-wrap text-sm leading-relaxed text-slate-700 dark:text-slate-300">
                      {activeContact.notes}
                    </dd>
                  </div>
                )}
              </dl>
            </div>
          )}
        </div>
      </div>
    </div>
  );
});

ContactsWorkspace.displayName = 'ContactsWorkspace';
