import React from 'react';
import { AlarmClock, Bell, Clock, X } from 'lucide-react';
import { ActiveNotification } from '../types/clockenstein';

interface NotificationBannerProps {
  notifications: ActiveNotification[];
  onDismiss: (id: string) => void;
  onSnooze: (notification: ActiveNotification, minutes: number) => void;
}

export const NotificationBanner: React.FC<NotificationBannerProps> = ({
  notifications,
  onDismiss,
  onSnooze,
}) => {
  if (notifications.length === 0) return null;

  return (
    <div
      aria-live="assertive"
      className="fixed bottom-5 right-5 z-50 w-full max-w-sm space-y-2.5 px-4 sm:px-0"
    >
      {notifications.map((n) => (
        <div
          key={n.id}
          className="p-4 rounded-xl bg-white dark:bg-[#16202C] border border-slate-200 dark:border-slate-700 shadow-lg space-y-3"
        >
          <div className="flex items-start justify-between gap-3">
            <div className="flex items-start gap-2.5 min-w-0">
              <span className="mt-0.5 p-1.5 rounded-lg bg-emerald-50 dark:bg-emerald-950/60 text-emerald-700 dark:text-emerald-400 shrink-0">
                {n.kind === 'alarm' ? (
                  <AlarmClock className="w-4 h-4" />
                ) : n.kind === 'timer' ? (
                  <Clock className="w-4 h-4" />
                ) : (
                  <Bell className="w-4 h-4" />
                )}
              </span>
              <div className="min-w-0">
                <div className="text-sm font-semibold text-slate-900 dark:text-slate-100 truncate">
                  {n.title}
                </div>
                <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
                  {n.subtitle}
                </p>
              </div>
            </div>
            <button
              type="button"
              aria-label="Benachrichtigung schließen"
              onClick={() => onDismiss(n.id)}
              className="p-1 rounded text-slate-400 hover:text-slate-800 dark:hover:text-slate-100 cursor-pointer"
            >
              <X className="w-4 h-4" />
            </button>
          </div>

          <div className="flex items-center justify-end gap-2">
            {n.kind !== 'timer' && (
              <button
                type="button"
                onClick={() => onSnooze(n, n.snoozeMinutes)}
                className="px-3 py-1.5 rounded-lg border border-slate-200 dark:border-slate-700 text-xs font-medium text-slate-700 dark:text-slate-200 hover:bg-slate-50 dark:hover:bg-slate-800 transition-colors cursor-pointer whitespace-nowrap"
              >
                Schlummern ({n.snoozeMinutes} Min.)
              </button>
            )}
            <button
              type="button"
              onClick={() => onDismiss(n.id)}
              className="px-3 py-1.5 rounded-lg bg-emerald-700 hover:bg-emerald-800 dark:bg-emerald-600 dark:hover:bg-emerald-500 text-white text-xs font-medium transition-colors cursor-pointer whitespace-nowrap"
            >
              Bestätigen
            </button>
          </div>
        </div>
      ))}
    </div>
  );
};
