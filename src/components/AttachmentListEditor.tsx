import React, { useState } from 'react';
import { ExternalLink, Paperclip, Plus, X } from 'lucide-react';
import { CalendarAttachment } from '../types/clockenstein';
import { deriveAttachmentLabel, isSafeHttpUrl } from '../utils/icsUtils';

interface AttachmentListEditorProps {
  attachments: CalendarAttachment[];
  onChange: (attachments: CalendarAttachment[]) => void;
  disabled?: boolean;
  compact?: boolean;
}

export const AttachmentListEditor: React.FC<AttachmentListEditorProps> = ({
  attachments,
  onChange,
  disabled = false,
  compact = false,
}) => {
  const [urlInput, setUrlInput] = useState('');
  const [nameInput, setNameInput] = useState('');

  const canAdd = !disabled && isSafeHttpUrl(urlInput);

  const handleAdd = () => {
    const cleanUrl = urlInput.trim();
    if (!isSafeHttpUrl(cleanUrl)) return;
    const cleanName = nameInput.trim();
    const nextItem: CalendarAttachment = {
      id: `att_${Date.now()}_${Math.random().toString(36).slice(2, 6)}`,
      uri: cleanUrl,
      filename: cleanName || undefined,
    };
    onChange([...attachments, nextItem]);
    setUrlInput('');
    setNameInput('');
  };

  const handleRemove = (id: string) => {
    onChange(attachments.filter((item) => item.id !== id));
  };

  return (
    <div className="space-y-2">
      <div className="flex items-center justify-between gap-2">
        <span className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-600 dark:text-slate-400">
          <Paperclip className="w-3.5 h-3.5" />
          <span>
            Anhänge
            {attachments.length > 0 && (
              <span className="ml-1.5 font-mono tabular-nums text-slate-400 dark:text-slate-500">
                · {attachments.length}
              </span>
            )}
          </span>
        </span>
      </div>

      {attachments.length > 0 && (
        <div className="space-y-1.5">
          {attachments.map((att) => {
            const label = deriveAttachmentLabel(att);
            const safeLink = !att.isBinary && isSafeHttpUrl(att.uri);
            return (
              <div
                key={att.id}
                className={`flex items-center justify-between gap-2 rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50/70 dark:bg-slate-900/60 ${
                  compact ? 'px-2.5 py-1.5' : 'px-3 py-2'
                }`}
              >
                <div className="min-w-0 flex items-center gap-2">
                  <Paperclip className="w-3.5 h-3.5 text-slate-400 shrink-0" />
                  <div className="min-w-0">
                    {safeLink ? (
                      <a
                        href={att.uri!.trim()}
                        target="_blank"
                        rel="noopener noreferrer"
                        title={att.uri}
                        className="inline-flex items-center gap-1 text-xs font-medium text-emerald-700 dark:text-emerald-400 hover:underline truncate max-w-full"
                      >
                        <span className="truncate">{label}</span>
                        <ExternalLink className="w-3 h-3 shrink-0" />
                      </a>
                    ) : (
                      <span
                        title={att.uri || label}
                        className="text-xs font-medium text-slate-700 dark:text-slate-200 truncate block"
                      >
                        {label}
                      </span>
                    )}
                    {(att.isBinary || att.fmttype) && (
                      <span className="text-[11px] text-slate-400 dark:text-slate-500 block">
                        {att.isBinary ? 'Eingebettete Datei' : ''}
                        {att.isBinary && att.fmttype ? ' · ' : ''}
                        {att.fmttype || ''}
                      </span>
                    )}
                  </div>
                </div>

                {!disabled && (
                  <button
                    type="button"
                    aria-label={`Anhang ${label} entfernen`}
                    onClick={() => handleRemove(att.id)}
                    className="p-1 rounded-md text-slate-400 hover:text-rose-600 dark:hover:text-rose-400 hover:bg-slate-200/70 dark:hover:bg-slate-800 transition-colors cursor-pointer shrink-0"
                  >
                    <X className="w-3.5 h-3.5" />
                  </button>
                )}
              </div>
            );
          })}
        </div>
      )}

      {!disabled && (
        <div className="flex flex-col sm:flex-row gap-2">
          <input
            type="url"
            aria-label="Anhang-URL hinzufügen"
            value={urlInput}
            onChange={(e) => setUrlInput(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && canAdd) {
                e.preventDefault();
                handleAdd();
              }
            }}
            placeholder="Dateilink (https://…)"
            className={`flex-1 min-w-0 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-900 dark:text-slate-100 placeholder:text-slate-400 focus:outline-none focus:border-emerald-600 ${
              compact ? 'px-2.5 py-1.5 text-xs' : 'px-3 py-1.5 text-xs'
            }`}
          />
          <input
            type="text"
            aria-label="Anhang-Name (optional)"
            value={nameInput}
            onChange={(e) => setNameInput(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && canAdd) {
                e.preventDefault();
                handleAdd();
              }
            }}
            placeholder="Name (optional)"
            className={`sm:w-28 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-900 dark:text-slate-100 placeholder:text-slate-400 focus:outline-none focus:border-emerald-600 ${
              compact ? 'px-2.5 py-1.5 text-xs' : 'px-3 py-1.5 text-xs'
            }`}
          />
          <button
            type="button"
            disabled={!canAdd}
            onClick={handleAdd}
            className="inline-flex items-center justify-center gap-1 px-2.5 py-1.5 rounded-lg border border-slate-200 dark:border-slate-700 text-xs font-medium text-slate-700 dark:text-slate-200 hover:border-emerald-600 hover:text-emerald-700 dark:hover:text-emerald-400 transition-colors disabled:opacity-40 cursor-pointer whitespace-nowrap"
          >
            <Plus className="w-3.5 h-3.5" />
            <span>Anhang</span>
          </button>
        </div>
      )}
    </div>
  );
};
