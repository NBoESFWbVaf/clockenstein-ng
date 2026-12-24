import React, { useState } from 'react';
import { Plus, Users, X } from 'lucide-react';
import {
  AttendeePartstat,
  CalendarSource,
  EventAttendee,
  EventOrganizer,
} from '../types/clockenstein';
import { findSelfAttendeeIndex, parsePersonInput } from '../utils/icsUtils';

interface InvitationEditorProps {
  organizer?: EventOrganizer;
  attendees: EventAttendee[];
  source?: CalendarSource;
  disabled?: boolean;
  onChangeOrganizer: (organizer?: EventOrganizer) => void;
  onChangeAttendees: (attendees: EventAttendee[]) => void;
}

const PARTSTAT_OPTIONS: Array<{ value: AttendeePartstat; label: string }> = [
  { value: 'NEEDS-ACTION', label: 'Ausstehend' },
  { value: 'ACCEPTED', label: 'Zugesagt' },
  { value: 'TENTATIVE', label: 'Vielleicht' },
  { value: 'DECLINED', label: 'Abgelehnt' },
];

const QUICK_SELF_OPTIONS: Array<{ value: AttendeePartstat; label: string }> = [
  { value: 'ACCEPTED', label: 'Zusagen' },
  { value: 'TENTATIVE', label: 'Vielleicht' },
  { value: 'DECLINED', label: 'Ablehnen' },
];

function formatPersonValue(person?: EventOrganizer): string {
  if (!person) return '';
  if (person.cn && person.email) return `${person.cn} <${person.email}>`;
  return person.email || person.cn || '';
}

export const InvitationEditor: React.FC<InvitationEditorProps> = ({
  organizer,
  attendees,
  source,
  disabled = false,
  onChangeOrganizer,
  onChangeAttendees,
}) => {
  const [organizerInput, setOrganizerInput] = useState(() => formatPersonValue(organizer));
  const [attendeeInput, setAttendeeInput] = useState('');

  const selfIdx = findSelfAttendeeIndex(attendees, source);
  const selfPartstat = selfIdx >= 0 ? attendees[selfIdx].partstat || 'NEEDS-ACTION' : undefined;

  const handleOrganizerBlur = () => {
    const trimmed = organizerInput.trim();
    if (!trimmed) {
      onChangeOrganizer(undefined);
      return;
    }
    const parsed = parsePersonInput(trimmed);
    if (!parsed) return;
    const preserveExtra =
      organizer && organizer.email.toLowerCase() === parsed.email.toLowerCase()
        ? organizer.extraParams
        : undefined;
    onChangeOrganizer({
      email: parsed.email,
      cn: parsed.cn || undefined,
      uri: `mailto:${parsed.email}`,
      extraParams: preserveExtra,
    });
  };

  const handleAddAttendee = () => {
    const parsed = parsePersonInput(attendeeInput);
    if (!parsed) return;
    if (attendees.some((a) => a.email.toLowerCase() === parsed.email.toLowerCase())) {
      setAttendeeInput('');
      return;
    }
    const next: EventAttendee = {
      email: parsed.email,
      cn: parsed.cn || undefined,
      uri: `mailto:${parsed.email}`,
      partstat: 'NEEDS-ACTION',
      role: 'REQ-PARTICIPANT',
      rsvp: true,
      cutype: 'INDIVIDUAL',
    };
    onChangeAttendees([...attendees, next]);
    setAttendeeInput('');
  };

  const handlePartstatChange = (idx: number, nextPartstat: AttendeePartstat) => {
    onChangeAttendees(
      attendees.map((att, i) => (i === idx ? { ...att, partstat: nextPartstat } : att))
    );
  };

  const handleRemoveAttendee = (idx: number) => {
    onChangeAttendees(attendees.filter((_, i) => i !== idx));
  };

  return (
    <div className="space-y-2.5">
      <div className="flex items-center justify-between gap-2">
        <span className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-600 dark:text-slate-400">
          <Users className="w-3.5 h-3.5" />
          <span>
            Einladung &amp; Teilnehmer
            {attendees.length > 0 && (
              <span className="ml-1.5 font-mono tabular-nums text-slate-400 dark:text-slate-500">
                · {attendees.length}
              </span>
            )}
          </span>
        </span>
      </div>

      {/* Organisator */}
      <input
        type="text"
        aria-label="Organisator"
        disabled={disabled}
        value={organizerInput}
        onChange={(e) => {
          setOrganizerInput(e.target.value);
          const trimmed = e.target.value.trim();
          if (!trimmed) {
            onChangeOrganizer(undefined);
          } else {
            const parsed = parsePersonInput(trimmed);
            if (parsed) {
              const preserveExtra =
                organizer && organizer.email.toLowerCase() === parsed.email.toLowerCase()
                  ? organizer.extraParams
                  : undefined;
              onChangeOrganizer({
                email: parsed.email,
                cn: parsed.cn || undefined,
                uri: `mailto:${parsed.email}`,
                extraParams: preserveExtra,
              });
            }
          }
        }}
        onBlur={handleOrganizerBlur}
        placeholder="Organisator: Name <email@beispiel.de> (optional)"
        className="w-full px-3 py-1.5 text-xs rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-900 dark:text-slate-100 placeholder:text-slate-400 focus:outline-none focus:border-emerald-600 disabled:opacity-60"
      />

      {/* Ein-Klick eigene Antwort (PARTSTAT) */}
      {selfIdx >= 0 && (
        <div className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 rounded-lg border border-emerald-200 dark:border-emerald-900/60 bg-emerald-50/60 dark:bg-emerald-950/30">
          <span className="text-xs font-medium text-emerald-900 dark:text-emerald-200">
            Eigene Antwort ({attendees[selfIdx].email}):
          </span>
          <div className="flex items-center gap-1.5">
            {QUICK_SELF_OPTIONS.map((opt) => {
              const active = selfPartstat === opt.value;
              return (
                <button
                  key={opt.value}
                  type="button"
                  disabled={disabled}
                  onClick={() => handlePartstatChange(selfIdx, opt.value)}
                  className={`px-2.5 py-1 rounded-md text-xs font-medium transition-colors cursor-pointer disabled:opacity-50 ${
                    active
                      ? 'bg-emerald-700 text-white dark:bg-emerald-600'
                      : 'border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-700 dark:text-slate-200 hover:border-emerald-600'
                  }`}
                >
                  {opt.label}
                </button>
              );
            })}
          </div>
        </div>
      )}

      {/* Teilnehmerliste */}
      {attendees.length > 0 && (
        <div className="space-y-1.5">
          {attendees.map((att, idx) => {
            const label =
              att.cn && att.cn.toLowerCase() !== att.email.toLowerCase()
                ? `${att.cn} (${att.email})`
                : att.email;
            const curPs = att.partstat || 'NEEDS-ACTION';
            return (
              <div
                key={`${att.email}-${idx}`}
                className="flex items-center justify-between gap-2 px-3 py-1.5 rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50/70 dark:bg-slate-900/60"
              >
                <span
                  title={label}
                  className="text-xs text-slate-800 dark:text-slate-200 truncate min-w-0 flex-1"
                >
                  {label}
                  {idx === selfIdx && (
                    <span className="ml-1.5 text-[11px] font-medium text-emerald-700 dark:text-emerald-400">
                      (Sie)
                    </span>
                  )}
                </span>

                <div className="flex items-center gap-1.5 shrink-0">
                  <select
                    aria-label={`Teilnahmestatus für ${att.email}`}
                    disabled={disabled}
                    value={curPs}
                    onChange={(e) =>
                      handlePartstatChange(idx, e.target.value as AttendeePartstat)
                    }
                    className="px-2 py-1 text-xs rounded-md border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-800 dark:text-slate-200 focus:outline-none focus:border-emerald-600 disabled:opacity-60"
                  >
                    {PARTSTAT_OPTIONS.map((opt) => (
                      <option key={opt.value} value={opt.value}>
                        {opt.label}
                      </option>
                    ))}
                    {curPs === 'DELEGATED' && <option value="DELEGATED">Delegiert</option>}
                  </select>

                  {!disabled && (
                    <button
                      type="button"
                      aria-label={`Teilnehmer ${att.email} entfernen`}
                      onClick={() => handleRemoveAttendee(idx)}
                      className="p-1 rounded-md text-slate-400 hover:text-rose-600 dark:hover:text-rose-400 hover:bg-slate-200/70 dark:hover:bg-slate-800 transition-colors cursor-pointer"
                    >
                      <X className="w-3.5 h-3.5" />
                    </button>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      )}

      {/* Teilnehmer hinzufügen */}
      {!disabled && (
        <div className="flex items-center gap-2">
          <input
            type="text"
            aria-label="Teilnehmer hinzufügen"
            value={attendeeInput}
            onChange={(e) => setAttendeeInput(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && parsePersonInput(attendeeInput)) {
                e.preventDefault();
                handleAddAttendee();
              }
            }}
            placeholder="Teilnehmer hinzufügen: email@beispiel.de oder Name <email>"
            className="flex-1 min-w-0 px-3 py-1.5 text-xs rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-900 dark:text-slate-100 placeholder:text-slate-400 focus:outline-none focus:border-emerald-600"
          />
          <button
            type="button"
            disabled={!parsePersonInput(attendeeInput)}
            onClick={handleAddAttendee}
            className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-slate-200 dark:border-slate-700 text-xs font-medium text-slate-700 dark:text-slate-200 hover:border-emerald-600 hover:text-emerald-700 dark:hover:text-emerald-400 transition-colors disabled:opacity-40 cursor-pointer whitespace-nowrap"
          >
            <Plus className="w-3.5 h-3.5" />
            <span>Hinzufügen</span>
          </button>
        </div>
      )}
    </div>
  );
};
