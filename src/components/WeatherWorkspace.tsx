import React, { useEffect, useMemo, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import {
  AlertTriangle,
  ChevronDown,
  ChevronUp,
  Compass,
  Droplets,
  Flower2,
  Gauge,
  GripVertical,
  Loader2,
  MapPin,
  Plus,
  RefreshCw,
  RotateCcw,
  Search,
  Star,
  Sun,
  Sunrise,
  Sunset,
  Wind,
  X,
} from 'lucide-react';
import type {
  WeatherLocation,
  WeatherSnapshot,
  WeatherUnit,
} from '../types/clockenstein';
import { GERMAN_WEEKDAYS_FULL, pad2, toDateKey } from '../utils/dateUtils';
import {
  formatTemp,
  formatWindDirection,
  getAlertSeverityMeta,
  getEaqiMeta,
  getMoonPhaseInfo,
  getPollenLevelMeta,
  getUvRiskMeta,
  getWmoWeatherMeta,
  searchWeatherLocations,
  type WeatherGeocodingResult,
} from '../utils/weatherService';
import { MoonPhaseIcon, WeatherIcon } from './WeatherIcon';
import { WeatherRadarCard } from './WeatherRadarCard';

const WEATHER_ABBR_HELP: Record<string, string> = {
  EAQI: 'EAQI (Europäischer Luftqualitätsindex): Einheitliche EU-Skala von 0 (Sehr gut) bis 100+ (Sehr schlecht), berechnet aus Feinstaub, Ozon und Stickstoffdioxid.',
  'PM2.5':
    'PM2.5 (Feinstaub ≤ 2,5 µm): Sehr feine Partikel (z. B. aus Verkehr, Heizung, Industrie), die tief in die Lunge gelangen können. Einheit: µg/m³ (Mikrogramm pro Kubikmeter Luft).',
  PM10:
    'PM10 (Feinstaub ≤ 10 µm): Schwebstaubpartikel (z. B. Straßenabrieb, Pollen, Rauch), die bis in die oberen Atemwege eindringen können. Einheit: µg/m³.',
  'O₃':
    'O₃ (Bodennahes Ozon): Reizgas, das besonders bei starker Sonneneinstrahlung entsteht und in höheren Konzentrationen Atemwege und Augen reizen kann. Einheit: µg/m³.',
  'NO₂':
    'NO₂ (Stickstoffdioxid): Verbrennungsabgas (vor allem aus Straßenverkehr und Heizungen), das die Atemwege belasten kann. Einheit: µg/m³.',
  UV: 'UV-Index (Ultraviolett-Index): Maß für die sonnenbrandwirksame UV-Strahlung (0–2 niedrig, 3–5 mäßig, 6–7 hoch, 8–10 sehr hoch, 11+ extrem).',
  HPA: 'hPa (Hektopascal): Einheit für den Luftdruck auf Meereshöhe. Normaldruck liegt bei ca. 1013 hPa; steigender Druck deutet meist auf ruhigeres, fallender auf wechselhafteres Wetter hin.',
  HT: 'H / T: Prognostizierte Tageshöchst- (H) und Tagestiefsttemperatur (T).',
  MM: 'mm (Millimeter Niederschlag): Entspricht 1 Liter Regen pro Quadratmeter Bodenfläche.',
  WIND: 'Windgeschwindigkeit in km/h (Kilometer pro Stunde), Windrichtung (N = Nord, NO = Nordost, O = Ost, SO = Südost, S = Süd, SW = Südwest, W = West, NW = Nordwest) und maximale Windböen.',
  MODEL:
    'DWD ICON (Icosahedral Nonhydrostatic): Hochauflösendes Wettervorhersagemodell des Deutschen Wetterdienstes (DWD), bereitgestellt über Open-Meteo.',
  POLLEN:
    'Pollenkonzentration in der Luft (Pollenkörner pro Kubikmeter): Keine (< 1), Gering (1–14), Mäßig (15–59), Hoch (≥ 60).',
};

type WeatherWidgetId = 'current' | 'sun_uv' | 'air_quality' | 'hourly' | 'radar' | 'daily';

type WeatherColumn = WeatherWidgetId[];
type WeatherRow = WeatherColumn[];
type WeatherLayout = WeatherRow[];

type WeatherDropTarget =
  | { kind: 'row'; rowIndex: number }
  | { kind: 'col'; rowIndex: number; colIndex: number }
  | { kind: 'stack'; rowIndex: number; colIndex: number; itemIndex: number };

const WEATHER_LAYOUT_STORAGE_KEY = 'clockenstein_ng_weather_layout_v1';

const ALL_WEATHER_WIDGET_IDS: WeatherWidgetId[] = [
  'current',
  'sun_uv',
  'air_quality',
  'hourly',
  'radar',
  'daily',
];

const DEFAULT_WEATHER_LAYOUT: WeatherLayout = [
  [['current'], ['sun_uv'], ['air_quality']],
  [['hourly']],
  [['radar']],
  [['daily']],
];

function cloneWeatherLayout(layout: WeatherLayout): WeatherLayout {
  return layout.map((row) => row.map((col) => [...col]));
}

function normalizeWeatherLayout(raw: unknown): WeatherLayout {
  const validSet = new Set<string>(ALL_WEATHER_WIDGET_IDS);
  const seen = new Set<WeatherWidgetId>();
  const rows: WeatherLayout = [];

  if (Array.isArray(raw)) {
    for (const row of raw) {
      if (!Array.isArray(row)) continue;
      const cleanRow: WeatherRow = [];
      for (const entry of row) {
        if (typeof entry === 'string' && validSet.has(entry)) {
          // Legacy 2D row format: ["current", "sun_uv"] -> each becomes a 1-item column
          const id = entry as WeatherWidgetId;
          if (!seen.has(id)) {
            seen.add(id);
            cleanRow.push([id]);
          }
        } else if (Array.isArray(entry)) {
          // 3D column stack format: [["current", "sun_uv"], ["radar"]]
          const cleanCol: WeatherColumn = [];
          for (const item of entry) {
            if (typeof item === 'string' && validSet.has(item)) {
              const id = item as WeatherWidgetId;
              if (!seen.has(id)) {
                seen.add(id);
                cleanCol.push(id);
              }
            }
          }
          if (cleanCol.length > 0) {
            cleanRow.push(cleanCol);
          }
        }
      }
      if (cleanRow.length > 0) {
        rows.push(cleanRow);
      }
    }
  }

  for (const id of ALL_WEATHER_WIDGET_IDS) {
    if (!seen.has(id)) {
      rows.push([[id]]);
    }
  }

  return rows.length > 0 ? rows : cloneWeatherLayout(DEFAULT_WEATHER_LAYOUT);
}

function isDefaultWeatherLayout(layout: WeatherLayout): boolean {
  if (layout.length !== DEFAULT_WEATHER_LAYOUT.length) return false;
  return layout.every(
    (row, rIdx) =>
      row.length === DEFAULT_WEATHER_LAYOUT[rIdx].length &&
      row.every(
        (col, cIdx) =>
          col.length === DEFAULT_WEATHER_LAYOUT[rIdx][cIdx].length &&
          col.every((id, iIdx) => id === DEFAULT_WEATHER_LAYOUT[rIdx][cIdx][iIdx])
      )
  );
}

function findWeatherWidgetPos(
  layout: WeatherLayout,
  widgetId: WeatherWidgetId
): { row: number; col: number; item: number } | null {
  for (let r = 0; r < layout.length; r++) {
    for (let c = 0; c < layout[r].length; c++) {
      const i = layout[r][c].indexOf(widgetId);
      if (i !== -1) {
        return { row: r, col: c, item: i };
      }
    }
  }
  return null;
}

function isNoOpWeatherMove(
  layout: WeatherLayout,
  widgetId: WeatherWidgetId,
  target: WeatherDropTarget
): boolean {
  const pos = findWeatherWidgetPos(layout, widgetId);
  if (!pos) return true;
  const rowLen = layout[pos.row].length;
  const colLen = layout[pos.row][pos.col].length;

  if (target.kind === 'row') {
    return (
      rowLen === 1 &&
      colLen === 1 &&
      (target.rowIndex === pos.row || target.rowIndex === pos.row + 1)
    );
  }
  if (target.kind === 'col') {
    return (
      target.rowIndex === pos.row &&
      colLen === 1 &&
      (target.colIndex === pos.col || target.colIndex === pos.col + 1)
    );
  }
  // target.kind === 'stack'
  return (
    target.rowIndex === pos.row &&
    target.colIndex === pos.col &&
    (target.itemIndex === pos.item || target.itemIndex === pos.item + 1)
  );
}

function moveWeatherWidget(
  layout: WeatherLayout,
  widgetId: WeatherWidgetId,
  target: WeatherDropTarget
): WeatherLayout {
  const pos = findWeatherWidgetPos(layout, widgetId);
  if (!pos || isNoOpWeatherMove(layout, widgetId, target)) return layout;

  const next = cloneWeatherLayout(layout);
  next[pos.row][pos.col].splice(pos.item, 1);

  const colEmptied = next[pos.row][pos.col].length === 0;
  if (colEmptied) {
    next[pos.row].splice(pos.col, 1);
  }
  const rowEmptied = next[pos.row].length === 0;
  if (rowEmptied) {
    next.splice(pos.row, 1);
  }

  if (target.kind === 'row') {
    let insertRow = target.rowIndex;
    if (rowEmptied && pos.row < insertRow) insertRow -= 1;
    insertRow = Math.max(0, Math.min(next.length, insertRow));
    next.splice(insertRow, 0, [[widgetId]]);
    return next;
  }

  if (target.kind === 'col') {
    let targetRow = target.rowIndex;
    if (rowEmptied && pos.row === targetRow) {
      const insertRow = Math.max(0, Math.min(next.length, targetRow));
      next.splice(insertRow, 0, [[widgetId]]);
      return next;
    }
    if (rowEmptied && pos.row < targetRow) targetRow -= 1;
    targetRow = Math.max(0, Math.min(next.length - 1, targetRow));

    let targetCol = target.colIndex;
    if (!rowEmptied && pos.row === target.rowIndex && colEmptied && pos.col < targetCol) {
      targetCol -= 1;
    }
    targetCol = Math.max(0, Math.min(next[targetRow].length, targetCol));
    next[targetRow].splice(targetCol, 0, [widgetId]);
    return next;
  }

  // target.kind === 'stack'
  let targetRow = target.rowIndex;
  if (rowEmptied && pos.row < targetRow) targetRow -= 1;
  targetRow = Math.max(0, Math.min(next.length - 1, targetRow));

  let targetCol = target.colIndex;
  if (!rowEmptied && pos.row === target.rowIndex && colEmptied && pos.col < targetCol) {
    targetCol -= 1;
  }
  targetCol = Math.max(0, Math.min(next[targetRow].length - 1, targetCol));

  let targetItem = target.itemIndex;
  if (
    !colEmptied &&
    pos.row === target.rowIndex &&
    pos.col === target.colIndex &&
    pos.item < targetItem
  ) {
    targetItem -= 1;
  }
  targetItem = Math.max(0, Math.min(next[targetRow][targetCol].length, targetItem));
  next[targetRow][targetCol].splice(targetItem, 0, widgetId);
  return next;
}

interface WeatherWorkspaceProps {
  locations: WeatherLocation[];
  snapshots: Record<string, WeatherSnapshot>;
  loadingIds: Record<string, boolean>;
  errors: Record<string, string | null>;
  unit: WeatherUnit;
  focusDate: string | null;
  onClearFocusDate: () => void;
  onRefreshLocation: (location: WeatherLocation) => void;
  onAddLocation: (loc: Omit<WeatherLocation, 'isDefault'>) => void;
  onRemoveLocation: (locationId: string) => void;
  onSetDefaultLocation: (locationId: string) => void;
  sidebarPortalTarget?: HTMLDivElement | null;
  onCloseMobileSidebar?: () => void;
}

function formatClockHHMM(iso: string | undefined): string {
  if (!iso) return '—';
  const match = iso.match(/T(\d{2}:\d{2})/);
  if (match) return match[1];
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '—';
  return `${pad2(d.getHours())}:${pad2(d.getMinutes())}`;
}

function formatShortDateGerman(dateKey: string): string {
  const parts = dateKey.split('-').map(Number);
  if (parts.length !== 3 || parts.some(Number.isNaN)) return dateKey;
  return `${pad2(parts[2])}.${pad2(parts[1])}.`;
}

function getFullGermanWeekday(dateKey: string): string {
  const parts = dateKey.split('-').map(Number);
  if (parts.length !== 3 || parts.some(Number.isNaN)) return dateKey;
  const d = new Date(parts[0], parts[1] - 1, parts[2]);
  return GERMAN_WEEKDAYS_FULL[(d.getDay() + 6) % 7];
}

function formatDaylightDuration(
  sunriseIso: string,
  sunsetIso: string,
  currentLocationIso?: string
): {
  label: string;
  progress: number;
} {
  const sr = Date.parse(sunriseIso);
  const ss = Date.parse(sunsetIso);
  if (Number.isNaN(sr) || Number.isNaN(ss) || ss <= sr) {
    return { label: '—', progress: 0 };
  }
  const diffMin = Math.round((ss - sr) / 60000);
  const h = Math.floor(diffMin / 60);
  const m = diffMin % 60;
  const parsedNow = currentLocationIso ? Date.parse(currentLocationIso) : Number.NaN;
  const now = Number.isNaN(parsedNow) ? Date.now() : parsedNow;
  const progress = Math.max(0, Math.min(1, (now - sr) / (ss - sr)));
  return { label: `${h} Std. ${pad2(m)} Min.`, progress };
}

function formatAlertWindow(onset?: string, expires?: string): string {
  const fmt = (iso?: string) => {
    if (!iso) return '';
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return '';
    return `${pad2(d.getDate())}.${pad2(d.getMonth() + 1)}. ${pad2(d.getHours())}:${pad2(d.getMinutes())} Uhr`;
  };
  const a = fmt(onset);
  const b = fmt(expires);
  if (a && b) return `${a} – ${b}`;
  if (b) return `bis ${b}`;
  if (a) return `ab ${a}`;
  return '';
}

export const WeatherWorkspace: React.FC<WeatherWorkspaceProps> = ({
  locations,
  snapshots,
  loadingIds,
  errors,
  unit,
  focusDate,
  onClearFocusDate,
  onRefreshLocation,
  onAddLocation,
  onRemoveLocation,
  onSetDefaultLocation,
  sidebarPortalTarget,
  onCloseMobileSidebar,
}) => {
  const defaultLocation = useMemo(
    () => locations.find((l) => l.isDefault) || locations[0] || null,
    [locations]
  );

  const [activeLocationId, setActiveLocationId] = useState<string>(
    () => defaultLocation?.id || ''
  );
  const [selectedDayDate, setSelectedDayDate] = useState<string | null>(focusDate);
  const [expandedAlertIds, setExpandedAlertIds] = useState<Record<string, boolean>>({});

  // Draggable row/column/stack grid layout state (persisted locally)
  const [widgetLayout, setWidgetLayout] = useState<WeatherLayout>(() => {
    try {
      const saved = window.localStorage.getItem(WEATHER_LAYOUT_STORAGE_KEY);
      if (saved) return normalizeWeatherLayout(JSON.parse(saved));
    } catch {
      // ignore storage errors
    }
    return cloneWeatherLayout(DEFAULT_WEATHER_LAYOUT);
  });
  const [draggingWidgetId, setDraggingWidgetId] = useState<WeatherWidgetId | null>(null);
  const [dropTarget, setDropTarget] = useState<WeatherDropTarget | null>(null);

  useEffect(() => {
    try {
      window.localStorage.setItem(WEATHER_LAYOUT_STORAGE_KEY, JSON.stringify(widgetLayout));
    } catch {
      // ignore storage errors
    }
  }, [widgetLayout]);

  const isCustomLayout = useMemo(() => !isDefaultWeatherLayout(widgetLayout), [widgetLayout]);

  const handleWidgetDragStart = (
    e: React.DragEvent<HTMLElement>,
    widgetId: WeatherWidgetId
  ) => {
    const targetEl = e.target as HTMLElement | null;
    if (targetEl?.closest('[data-no-widget-drag="true"]')) {
      e.preventDefault();
      return;
    }
    e.dataTransfer.effectAllowed = 'move';
    e.dataTransfer.setData('text/plain', widgetId);
    setDraggingWidgetId(widgetId);
    setDropTarget(null);
  };

  const handleWidgetDragEnd = () => {
    setDraggingWidgetId(null);
    setDropTarget(null);
  };

  const handleDropOnTarget = (e: React.DragEvent<HTMLElement>, target: WeatherDropTarget) => {
    e.preventDefault();
    e.stopPropagation();
    const rawId = (e.dataTransfer.getData('text/plain') || draggingWidgetId || '') as WeatherWidgetId;
    if (ALL_WEATHER_WIDGET_IDS.includes(rawId)) {
      setWidgetLayout((prev) => moveWeatherWidget(prev, rawId, target));
    }
    setDraggingWidgetId(null);
    setDropTarget(null);
  };

  const isSameDropTarget = (a: WeatherDropTarget | null, b: WeatherDropTarget): boolean => {
    if (!a || a.kind !== b.kind) return false;
    if (a.kind === 'row' && b.kind === 'row') return a.rowIndex === b.rowIndex;
    if (a.kind === 'col' && b.kind === 'col') {
      return a.rowIndex === b.rowIndex && a.colIndex === b.colIndex;
    }
    if (a.kind === 'stack' && b.kind === 'stack') {
      return (
        a.rowIndex === b.rowIndex &&
        a.colIndex === b.colIndex &&
        a.itemIndex === b.itemIndex
      );
    }
    return false;
  };

  // Inline location search state
  const [searchOpen, setSearchOpen] = useState(false);
  const [searchQuery, setSearchQuery] = useState('');
  const [searchResults, setSearchResults] = useState<WeatherGeocodingResult[]>([]);
  const [searchLoading, setSearchLoading] = useState(false);
  const [searchError, setSearchError] = useState<string | null>(null);
  const searchInputRef = useRef<HTMLInputElement | null>(null);

  // Keep activeLocationId valid when locations change
  useEffect(() => {
    if (!locations.some((l) => l.id === activeLocationId)) {
      setActiveLocationId(defaultLocation?.id || '');
    }
  }, [locations, activeLocationId, defaultLocation]);

  // Apply external focusDate (from Calendar click) and jump to default location
  useEffect(() => {
    if (focusDate) {
      if (defaultLocation) {
        setActiveLocationId(defaultLocation.id);
      }
      setSelectedDayDate(focusDate);
    }
  }, [focusDate, defaultLocation]);

  const activeLocation = useMemo(
    () => locations.find((l) => l.id === activeLocationId) || defaultLocation,
    [locations, activeLocationId, defaultLocation]
  );

  // Fetch active location on switch if missing or pre-v2 cached snapshot (without global UV)
  useEffect(() => {
    if (!activeLocation) return;
    const snap = snapshots[activeLocation.id];
    const needsRefresh = !snap || (snap.schemaVersion ?? 0) < 2;
    if (needsRefresh && !loadingIds[activeLocation.id]) {
      onRefreshLocation(activeLocation);
    }
  }, [activeLocation, snapshots, loadingIds, onRefreshLocation]);

  // Debounced Open-Meteo Geocoding search
  useEffect(() => {
    if (!searchOpen) return;
    const q = searchQuery.trim();
    if (q.length < 2) {
      setSearchResults([]);
      setSearchError(null);
      setSearchLoading(false);
      return;
    }
    const ctrl = new AbortController();
    setSearchLoading(true);
    setSearchError(null);
    const timer = window.setTimeout(async () => {
      try {
        const results = await searchWeatherLocations(q, ctrl.signal);
        setSearchResults(results);
      } catch (err) {
        if ((err as Error).name !== 'AbortError') {
          setSearchError(err instanceof Error ? err.message : 'Ortssuche fehlgeschlagen.');
        }
      } finally {
        setSearchLoading(false);
      }
    }, 300);
    return () => {
      window.clearTimeout(timer);
      ctrl.abort();
    };
  }, [searchOpen, searchQuery]);

  useEffect(() => {
    if (searchOpen) {
      window.setTimeout(() => {
        searchInputRef.current?.scrollIntoView({ block: 'nearest' });
        searchInputRef.current?.focus();
      }, 30);
    }
  }, [searchOpen]);

  const snapshot = activeLocation ? snapshots[activeLocation.id] : undefined;
  const isLoading = activeLocation ? Boolean(loadingIds[activeLocation.id]) : false;
  const errorMessage = activeLocation ? errors[activeLocation.id] : null;

  const todayKey = snapshot?.current.time?.slice(0, 10) || toDateKey(new Date());

  // Determine which 24 hourly points to display
  const hourlyDisplay = useMemo(() => {
    if (!snapshot) return { title: 'Stündliche Vorhersage', points: [], isFilteredDay: false };
    if (selectedDayDate) {
      const forDay = snapshot.hourly.filter((h) => h.time.startsWith(selectedDayDate));
      if (forDay.length > 0) {
        const weekday = getFullGermanWeekday(selectedDayDate);
        return {
          title: `Stündlich · ${weekday}, ${formatShortDateGerman(selectedDayDate)}`,
          points: forDay,
          isFilteredDay: true,
        };
      }
    }
    // Next 24 hours starting at current local hour
    const nowHourPrefix = snapshot.current.time.slice(0, 13);
    const startIdx = Math.max(
      0,
      snapshot.hourly.findIndex((h) => h.time.slice(0, 13) >= nowHourPrefix)
    );
    return {
      title: 'Nächste 24 Stunden',
      points: snapshot.hourly.slice(startIdx, startIdx + 24),
      isFilteredDay: false,
    };
  }, [snapshot, selectedDayDate]);

  // Weekly min/max bounds for proportional temperature bar
  const weekBounds = useMemo(() => {
    if (!snapshot || snapshot.daily.length === 0) return { min: 0, max: 20 };
    const min = Math.min(...snapshot.daily.map((d) => d.tempMin));
    const max = Math.max(...snapshot.daily.map((d) => d.tempMax));
    return { min, max: Math.max(min + 1, max) };
  }, [snapshot]);

  const todayForecast = useMemo(() => {
    if (!snapshot || snapshot.daily.length === 0) return null;
    if (selectedDayDate) {
      return snapshot.daily.find((d) => d.date === selectedDayDate) || snapshot.daily[0];
    }
    return snapshot.daily.find((d) => d.date === todayKey) || snapshot.daily[0];
  }, [snapshot, selectedDayDate, todayKey]);

  const handleSelectGeocodingResult = (res: WeatherGeocodingResult) => {
    onAddLocation({
      id: res.id,
      name: res.name,
      admin1: res.admin1,
      country: res.country,
      countryCode: res.countryCode,
      latitude: res.latitude,
      longitude: res.longitude,
      timeZone: res.timeZone,
    });
    setActiveLocationId(res.id);
    setSelectedDayDate(null);
    onClearFocusDate();
    setSearchOpen(false);
    setSearchQuery('');
    setSearchResults([]);
  };

  const fetchedTimeLabel = useMemo(() => {
    if (!snapshot?.fetchedAt) return null;
    const d = new Date(snapshot.fetchedAt);
    if (Number.isNaN(d.getTime())) return null;
    return `${pad2(d.getHours())}:${pad2(d.getMinutes())} Uhr`;
  }, [snapshot?.fetchedAt]);

  const sidebarLocationsPanel = (
    <div className="flex-1 min-h-0 flex flex-col overflow-hidden">
      {/* Sidebar Header: ORTE + Aktualisieren + Stand */}
      <div className="px-3.5 pt-3.5 pb-2.5 border-b border-slate-200/80 dark:border-slate-800 space-y-1.5 shrink-0">
        <div className="flex items-center justify-between gap-2">
          <span className="text-[11px] font-semibold uppercase tracking-wide text-slate-500 dark:text-slate-400">
            Orte
          </span>
          {activeLocation && (
            <button
              type="button"
              disabled={isLoading}
              onClick={() => onRefreshLocation(activeLocation)}
              className="inline-flex items-center gap-1 px-2 py-1 rounded-md border border-slate-200 dark:border-slate-700 text-[11px] font-medium text-slate-700 dark:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800 disabled:opacity-50 transition-colors cursor-pointer"
            >
              <RefreshCw className={`w-3 h-3 ${isLoading ? 'animate-spin' : ''}`} />
              <span>Aktualisieren</span>
            </button>
          )}
        </div>
        {fetchedTimeLabel && (
          <div className="text-[11px] font-mono tabular-nums text-slate-500 dark:text-slate-400">
            Stand {fetchedTimeLabel}
          </div>
        )}
      </div>

      {/* Scrollable Locations List + Add Location & Inline Search */}
      <div className="flex-1 min-h-0 overflow-y-auto p-3 space-y-2.5">
        <div className="space-y-1.5">
          {locations.map((loc) => {
            const isActive = activeLocation?.id === loc.id;
            const locSnap = snapshots[loc.id];
            const hasAlerts = (locSnap?.alerts.length || 0) > 0;
            return (
              <div
                key={loc.id}
                className={`flex items-center gap-1 rounded-lg border text-xs transition-colors ${
                  isActive
                    ? 'border-emerald-600/60 bg-emerald-50 dark:bg-emerald-950/50 text-emerald-950 dark:text-emerald-100'
                    : 'border-slate-200/80 dark:border-slate-800 bg-slate-50/60 dark:bg-[#0D131B] text-slate-700 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800/80'
                }`}
              >
                <button
                  type="button"
                  onClick={() => {
                    setActiveLocationId(loc.id);
                    setSelectedDayDate(null);
                    onClearFocusDate();
                    onCloseMobileSidebar?.();
                  }}
                  className="flex-1 min-w-0 flex items-center justify-between gap-2 px-2.5 py-2 text-left cursor-pointer"
                >
                  <span className="flex items-center gap-1.5 min-w-0">
                    <span className="font-medium truncate">{loc.name}</span>
                  </span>
                  <span className="flex items-center gap-1 shrink-0">
                    {hasAlerts && (
                      <AlertTriangle className="w-3.5 h-3.5 text-amber-600 dark:text-amber-400 shrink-0" />
                    )}
                    {locSnap && (
                      <span className="font-mono tabular-nums text-[11px] text-slate-500 dark:text-slate-400">
                        {formatTemp(locSnap.current.temperature, unit, false)}
                      </span>
                    )}
                  </span>
                </button>

                <button
                  type="button"
                  title={
                    loc.isDefault
                      ? `${loc.name} ist dein Standard-Standort`
                      : 'Als Standard-Standort festlegen'
                  }
                  aria-label={
                    loc.isDefault
                      ? `${loc.name} ist Standard-Standort`
                      : `${loc.name} als Standard-Standort festlegen`
                  }
                  onClick={() => {
                    if (!loc.isDefault) onSetDefaultLocation(loc.id);
                  }}
                  className={`p-1 transition-colors shrink-0 ${
                    loc.isDefault
                      ? 'text-amber-500 cursor-default'
                      : 'text-slate-400 hover:text-amber-500 cursor-pointer'
                  } ${locations.length <= 1 ? 'pr-2' : ''}`}
                >
                  <Star
                    className={`w-3.5 h-3.5 ${loc.isDefault ? 'fill-amber-500 text-amber-500' : ''}`}
                  />
                </button>

                {locations.length > 1 && (
                  <button
                    type="button"
                    title="Standort entfernen"
                    aria-label={`${loc.name} entfernen`}
                    onClick={() => onRemoveLocation(loc.id)}
                    className="p-1 pr-2 text-slate-400 hover:text-rose-600 dark:hover:text-rose-400 transition-colors cursor-pointer shrink-0"
                  >
                    <X className="w-3 h-3" />
                  </button>
                )}
              </div>
            );
          })}
        </div>

        <button
          type="button"
          onClick={() => setSearchOpen((v) => !v)}
          className="w-full inline-flex items-center justify-center gap-1.5 px-2.5 py-2 rounded-lg border border-dashed border-slate-300 dark:border-slate-700 text-xs font-medium text-slate-600 dark:text-slate-300 hover:border-emerald-600 hover:text-emerald-700 dark:hover:text-emerald-400 transition-colors cursor-pointer"
        >
          <Plus className="w-3.5 h-3.5" />
          <span>Ort hinzufügen</span>
        </button>

        {isCustomLayout && (
          <button
            type="button"
            onClick={() => setWidgetLayout(cloneWeatherLayout(DEFAULT_WEATHER_LAYOUT))}
            title="Spalten-Anordnung auf Standard zurücksetzen"
            className="w-full inline-flex items-center justify-center gap-1.5 px-2.5 py-1.5 rounded-lg border border-slate-200 dark:border-slate-700 text-[11px] font-medium text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors cursor-pointer"
          >
            <RotateCcw className="w-3 h-3" />
            <span>Standard-Anordnung</span>
          </button>
        )}

        {/* Inline Open-Meteo Geocoding Search inside Sidebar */}
        {searchOpen && (
          <div className="pt-2 border-t border-slate-200 dark:border-slate-800 space-y-2">
            <div className="relative">
              <Search className="w-3.5 h-3.5 text-slate-400 absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none" />
              <input
                ref={searchInputRef}
                type="text"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                placeholder="Ort suchen…"
                className="w-full pl-8 pr-7 py-1.5 rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-[#0D131B] text-xs text-slate-900 dark:text-slate-100 placeholder:text-slate-400 focus:outline-none focus:border-emerald-600"
              />
              <button
                type="button"
                aria-label="Suche schließen"
                onClick={() => {
                  setSearchOpen(false);
                  setSearchQuery('');
                  setSearchResults([]);
                }}
                className="absolute right-1.5 top-1/2 -translate-y-1/2 p-1 text-slate-400 hover:text-slate-700 dark:hover:text-slate-200 cursor-pointer"
              >
                <X className="w-3.5 h-3.5" />
              </button>
            </div>

            {searchLoading && (
              <div className="flex items-center gap-1.5 px-1 py-1 text-[11px] text-slate-500 dark:text-slate-400">
                <Loader2 className="w-3 h-3 animate-spin" />
                <span>Suche Orte…</span>
              </div>
            )}

            {searchError && (
              <div className="px-1 py-1 text-[11px] text-rose-600 dark:text-rose-400">
                {searchError}
              </div>
            )}

            {!searchLoading && searchResults.length > 0 && (
              <div className="divide-y divide-slate-200/80 dark:divide-slate-800 rounded-lg border border-slate-200 dark:border-slate-800 overflow-hidden bg-white dark:bg-[#0D131B]">
                {searchResults.slice(0, 6).map((res) => {
                  const alreadyAdded = locations.some((l) => l.id === res.id);
                  return (
                    <button
                      key={res.id}
                      type="button"
                      onClick={() => {
                        handleSelectGeocodingResult(res);
                        onCloseMobileSidebar?.();
                      }}
                      className="w-full px-2.5 py-2 text-left flex items-start justify-between gap-2 hover:bg-slate-50 dark:hover:bg-slate-800/70 transition-colors cursor-pointer"
                    >
                      <div className="min-w-0">
                        <div className="text-xs font-medium text-slate-900 dark:text-slate-100 truncate">
                          {res.name}
                        </div>
                        <div className="text-[10px] text-slate-500 dark:text-slate-400 truncate">
                          {[res.admin1, res.country].filter(Boolean).join(' · ')}
                        </div>
                      </div>
                      <span className="text-[10px] text-emerald-700 dark:text-emerald-400 font-medium shrink-0 mt-0.5">
                        {alreadyAdded ? 'Aktiv' : '+'}
                      </span>
                    </button>
                  );
                })}
              </div>
            )}

            {!searchLoading &&
              !searchError &&
              searchQuery.trim().length >= 2 &&
              searchResults.length === 0 && (
                <div className="px-1 py-1 text-[11px] text-slate-500 dark:text-slate-400">
                  Keine passenden Orte gefunden.
                </div>
              )}
          </div>
        )}
      </div>
    </div>
  );

  return (
    <div className="h-full overflow-y-auto bg-slate-50 dark:bg-[#0B1117]">
      {sidebarPortalTarget && createPortal(sidebarLocationsPanel, sidebarPortalTarget)}
      <div className="max-w-7xl mx-auto p-4 lg:p-6 space-y-5">
        {/* Fallback bar only if sidebar portal is unavailable */}
        {!sidebarPortalTarget && (
          <section className="rounded-xl bg-white dark:bg-[#111821] border border-slate-200 dark:border-slate-800 overflow-hidden">
            {sidebarLocationsPanel}
          </section>
        )}

        {/* Empty State (if no locations exist) */}
        {!activeLocation && (
          <section className="rounded-xl bg-white dark:bg-[#111821] border border-slate-200 dark:border-slate-800 p-8 text-center space-y-3">
            <MapPin className="w-7 h-7 mx-auto text-slate-400" />
            <div className="space-y-1">
              <h2 className="text-base font-semibold text-slate-900 dark:text-slate-100">
                Kein Standort hinterlegt
              </h2>
              <p className="text-sm text-slate-500 dark:text-slate-400">
                Füge einen Ort hinzu, um aktuelles Wetter, 7-Tage-Prognose, Pollenflug und Warnungen zu sehen.
              </p>
            </div>
            <button
              type="button"
              onClick={() => setSearchOpen(true)}
              className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-emerald-700 hover:bg-emerald-800 dark:bg-emerald-600 dark:hover:bg-emerald-500 text-white text-xs font-medium cursor-pointer"
            >
              <Plus className="w-4 h-4" />
              <span>Ersten Standort suchen</span>
            </button>
          </section>
        )}

        {/* Error notice (inline if cached snapshot exists, full card if no snapshot) */}
        {activeLocation && errorMessage && !snapshot && !isLoading && (
          <section className="rounded-xl bg-white dark:bg-[#111821] border border-rose-200 dark:border-rose-900/60 p-6 space-y-3">
            <div className="flex items-start gap-3">
              <AlertTriangle className="w-5 h-5 text-rose-600 dark:text-rose-400 shrink-0 mt-0.5" />
              <div className="space-y-1">
                <h2 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
                  Wetterdaten für {activeLocation.name} nicht abrufbar
                </h2>
                <p className="text-xs text-slate-600 dark:text-slate-400">{errorMessage}</p>
              </div>
            </div>
            <button
              type="button"
              onClick={() => onRefreshLocation(activeLocation)}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-700 hover:bg-emerald-800 dark:bg-emerald-600 dark:hover:bg-emerald-500 text-white text-xs font-medium cursor-pointer"
            >
              <RefreshCw className="w-3.5 h-3.5" />
              <span>Erneut versuchen</span>
            </button>
          </section>
        )}

        {/* Initial Loading Skeleton */}
        {activeLocation && !snapshot && isLoading && (
          <section className="space-y-4 animate-pulse">
            <div className="grid grid-cols-1 lg:grid-cols-[minmax(0,1.25fr)_minmax(0,0.9fr)_minmax(0,1.05fr)] gap-4">
              <div className="h-60 rounded-xl bg-white dark:bg-[#111821] border border-slate-200 dark:border-slate-800 p-5 flex flex-col justify-between">
                <div className="h-5 w-44 rounded bg-slate-200 dark:bg-slate-800" />
                <div className="h-12 w-32 rounded bg-slate-200 dark:bg-slate-800" />
                <div className="grid grid-cols-2 gap-3">
                  <div className="h-8 rounded bg-slate-200/80 dark:bg-slate-800" />
                  <div className="h-8 rounded bg-slate-200/80 dark:bg-slate-800" />
                  <div className="h-8 rounded bg-slate-200/80 dark:bg-slate-800" />
                  <div className="h-8 rounded bg-slate-200/80 dark:bg-slate-800" />
                </div>
              </div>
              <div className="h-60 rounded-xl bg-white dark:bg-[#111821] border border-slate-200 dark:border-slate-800" />
              <div className="h-60 rounded-xl bg-white dark:bg-[#111821] border border-slate-200 dark:border-slate-800" />
            </div>
            <div className="h-36 rounded-xl bg-white dark:bg-[#111821] border border-slate-200 dark:border-slate-800" />
            <div className="h-64 rounded-xl bg-white dark:bg-[#111821] border border-slate-200 dark:border-slate-800" />
          </section>
        )}

        {/* Main Weather Content */}
        {activeLocation && snapshot && (
          <>
            {errorMessage && (
              <div className="rounded-lg border border-amber-200 dark:border-amber-800/70 bg-amber-50/70 dark:bg-amber-950/30 px-3.5 py-2 text-xs text-amber-900 dark:text-amber-200 flex items-center justify-between gap-3">
                <span>
                  Offline-Ansicht (zwischengespeicherte Daten vom {fetchedTimeLabel}) · {errorMessage}
                </span>
                <button
                  type="button"
                  onClick={() => onRefreshLocation(activeLocation)}
                  className="font-medium underline hover:no-underline cursor-pointer shrink-0"
                >
                  Erneut laden
                </button>
              </div>
            )}

            {/* Active Severe Weather Alerts */}
            {snapshot.alerts.length > 0 && (
              <section aria-label="Aktive Wetterwarnungen" className="space-y-2">
                {snapshot.alerts.map((alert) => {
                  const meta = getAlertSeverityMeta(alert.severity);
                  const expanded = Boolean(expandedAlertIds[alert.id]);
                  const windowLabel = formatAlertWindow(alert.onset, alert.expires);
                  const toneClasses =
                    meta.tone === 'rose'
                      ? 'border-rose-300 dark:border-rose-800/80 bg-rose-50/70 dark:bg-rose-950/30'
                      : meta.tone === 'orange'
                      ? 'border-orange-300 dark:border-orange-800/80 bg-orange-50/70 dark:bg-orange-950/30'
                      : 'border-amber-300 dark:border-amber-800/80 bg-amber-50/70 dark:bg-amber-950/30';
                  const iconColor =
                    meta.tone === 'rose'
                      ? 'text-rose-700 dark:text-rose-400'
                      : meta.tone === 'orange'
                      ? 'text-orange-700 dark:text-orange-400'
                      : 'text-amber-700 dark:text-amber-400';

                  return (
                    <div
                      key={alert.id}
                      className={`rounded-xl border p-3.5 transition-colors ${toneClasses}`}
                    >
                      <button
                        type="button"
                        onClick={() =>
                          setExpandedAlertIds((prev) => ({
                            ...prev,
                            [alert.id]: !prev[alert.id],
                          }))
                        }
                        className="w-full flex items-start justify-between gap-3 text-left cursor-pointer"
                      >
                        <div className="flex items-start gap-2.5 min-w-0">
                          <AlertTriangle className={`w-4 h-4 shrink-0 mt-0.5 ${iconColor}`} />
                          <div className="min-w-0">
                            <div className="text-xs font-semibold text-slate-900 dark:text-slate-100">
                              {alert.headline}
                            </div>
                            <div className="text-[11px] text-slate-600 dark:text-slate-300 mt-0.5">
                              {meta.label}
                              {windowLabel ? ` · ${windowLabel}` : ''}
                              {alert.source === 'dwd_brightsky' ? ' · DWD' : ' · Modell-Hinweis'}
                            </div>
                          </div>
                        </div>
                        <span className="text-slate-500 dark:text-slate-400 shrink-0 mt-0.5">
                          {expanded ? (
                            <ChevronUp className="w-4 h-4" />
                          ) : (
                            <ChevronDown className="w-4 h-4" />
                          )}
                        </span>
                      </button>

                      {expanded && (
                        <div className="mt-2.5 pt-2.5 border-t border-slate-300/60 dark:border-slate-700/60 text-xs text-slate-700 dark:text-slate-300 space-y-1.5">
                          {alert.description && <p className="leading-relaxed">{alert.description}</p>}
                          {alert.instruction && (
                            <p className="font-medium text-slate-900 dark:text-slate-100">
                              Handlungsempfehlung: {alert.instruction}
                            </p>
                          )}
                        </div>
                      )}
                    </div>
                  );
                })}
              </section>
            )}

            {/* Rearrangeable Row/Column Grid with explicit row-gaps and column-gaps */}
            {(() => {
              const renderDragHandle = (title: string) => (
                <span
                  title={`${title} mit der Maus verschieben`}
                  aria-label={`${title} verschieben`}
                  className="inline-flex items-center justify-center p-1 -mr-1 rounded text-slate-400 hover:text-slate-700 dark:text-slate-500 dark:hover:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800 cursor-grab active:cursor-grabbing shrink-0 transition-colors"
                >
                  <GripVertical className="w-3.5 h-3.5" />
                </span>
              );

              const renderWidgetCard = (widgetId: WeatherWidgetId, rowCols: number) => {
                if (widgetId === 'current') {
                  const curMeta = getWmoWeatherMeta(snapshot.current.weatherCode, snapshot.current.isDay);
                  const firstDay = snapshot.daily[0];
                  return (
                    <div className="flex-1 flex flex-col justify-between gap-4">
                      <div className="space-y-3">
                        <div className="flex items-start justify-between gap-2">
                          <div className="space-y-1 min-w-0">
                            <div className="flex items-center gap-1.5 text-[11px] text-slate-500 dark:text-slate-400">
                              <MapPin className="w-3.5 h-3.5 text-emerald-700 dark:text-emerald-400 shrink-0" />
                              <span className="truncate">
                                {[activeLocation.admin1, activeLocation.country].filter(Boolean).join(' · ') ||
                                  activeLocation.country}
                              </span>
                            </div>
                            <div className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5">
                              <h2 className="text-xl font-semibold text-slate-900 dark:text-slate-100 truncate">
                                {activeLocation.name}
                              </h2>
                              {activeLocation.isDefault && (
                                <span className="text-[11px] font-medium text-emerald-700 dark:text-emerald-400">
                                  Standard
                                </span>
                              )}
                            </div>
                            <div
                              title={WEATHER_ABBR_HELP.MODEL}
                              className="text-[11px] text-slate-400 dark:text-slate-500 truncate cursor-help"
                            >
                              {snapshot.modelLabel}
                            </div>
                          </div>

                          <div className="flex items-start gap-2 shrink-0">
                            <div className="flex items-center gap-2.5">
                              <WeatherIcon iconKey={curMeta.iconKey} className="w-14 h-14 shrink-0" />
                              <div className="font-mono tabular-nums text-3xl font-semibold tracking-tight text-slate-900 dark:text-slate-100">
                                {formatTemp(snapshot.current.temperature, unit)}
                              </div>
                            </div>
                            {renderDragHandle('Aktuelles Wetter')}
                          </div>
                        </div>

                        <p className="text-xs text-slate-600 dark:text-slate-300">
                          <span className="font-medium text-slate-800 dark:text-slate-200">{curMeta.label}</span>
                          {' · '}Gefühlt{' '}
                          <span className="font-mono tabular-nums font-medium text-slate-900 dark:text-slate-100">
                            {formatTemp(snapshot.current.apparentTemperature, unit)}
                          </span>
                          {firstDay && (
                            <span title={WEATHER_ABBR_HELP.HT} className="cursor-help">
                              {' · '}
                              <span className="underline decoration-dotted decoration-slate-400/70 underline-offset-2">
                                H
                              </span>{' '}
                              <span className="font-mono tabular-nums">
                                {formatTemp(firstDay.tempMax, unit, false)}
                              </span>{' '}
                              /{' '}
                              <span className="underline decoration-dotted decoration-slate-400/70 underline-offset-2">
                                T
                              </span>{' '}
                              <span className="font-mono tabular-nums">
                                {formatTemp(firstDay.tempMin, unit, false)}
                              </span>
                            </span>
                          )}
                        </p>
                      </div>

                      {/* Key Metrics Strip (adapts 4 cols in full-width row, 2x2 in multi-column row) */}
                      <div
                        className={`grid gap-3 pt-3 border-t border-slate-200 dark:border-slate-800 ${
                          rowCols === 1 ? 'grid-cols-2 sm:grid-cols-4' : 'grid-cols-2'
                        }`}
                      >
                        <div className="space-y-0.5 cursor-help" title={WEATHER_ABBR_HELP.MM}>
                          <div className="flex items-center gap-1.5 text-[11px] font-medium text-slate-500 dark:text-slate-400">
                            <Droplets className="w-3.5 h-3.5 text-sky-600 dark:text-sky-400" />
                            <span>Niederschlag</span>
                          </div>
                          <div className="font-mono tabular-nums text-xs font-semibold text-slate-900 dark:text-slate-100">
                            {snapshot.current.precipitation.toFixed(1)} mm
                            {firstDay && (
                              <span className="font-normal text-slate-500 dark:text-slate-400">
                                {' '}· {Math.round(firstDay.precipitationProbabilityMax)}%
                              </span>
                            )}
                          </div>
                        </div>

                        <div className="space-y-0.5 cursor-help" title={WEATHER_ABBR_HELP.WIND}>
                          <div className="flex items-center gap-1.5 text-[11px] font-medium text-slate-500 dark:text-slate-400">
                            <Wind className="w-3.5 h-3.5 text-slate-500 dark:text-slate-400" />
                            <span>Wind & Böen</span>
                          </div>
                          <div className="font-mono tabular-nums text-xs font-semibold text-slate-900 dark:text-slate-100">
                            {Math.round(snapshot.current.windSpeed)} km/h{' '}
                            <span className="font-normal text-slate-500 dark:text-slate-400">
                              {formatWindDirection(snapshot.current.windDirection)} · {Math.round(snapshot.current.windGusts)}
                            </span>
                          </div>
                        </div>

                        <div className="space-y-0.5">
                          <div className="flex items-center gap-1.5 text-[11px] font-medium text-slate-500 dark:text-slate-400">
                            <Compass className="w-3.5 h-3.5 text-slate-500 dark:text-slate-400" />
                            <span>Luftfeuchtigkeit</span>
                          </div>
                          <div className="font-mono tabular-nums text-xs font-semibold text-slate-900 dark:text-slate-100">
                            {Math.round(snapshot.current.humidity)}%{' '}
                            <span className="font-normal text-slate-500 dark:text-slate-400">
                              · Wolken {Math.round(snapshot.current.cloudCover)}%
                            </span>
                          </div>
                        </div>

                        <div className="space-y-0.5 cursor-help" title={WEATHER_ABBR_HELP.HPA}>
                          <div className="flex items-center gap-1.5 text-[11px] font-medium text-slate-500 dark:text-slate-400">
                            <Gauge className="w-3.5 h-3.5 text-slate-500 dark:text-slate-400" />
                            <span>Luftdruck</span>
                          </div>
                          <div className="font-mono tabular-nums text-xs font-semibold text-slate-900 dark:text-slate-100">
                            {Math.round(snapshot.current.pressure)}{' '}
                            <span className="underline decoration-dotted decoration-slate-400/70 underline-offset-2">
                              hPa
                            </span>
                          </div>
                        </div>
                      </div>
                    </div>
                  );
                }

                if (widgetId === 'sun_uv') {
                  return (
                    <div className="flex-1 flex flex-col justify-between gap-4">
                      <div className="flex items-center justify-between gap-2">
                        <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-500 dark:text-slate-400 truncate">
                          Sonne & UV-Index
                        </h3>
                        {renderDragHandle('Sonne & UV-Index')}
                      </div>

                      {todayForecast && (() => {
                        const activeDay =
                          (selectedDayDate
                            ? snapshot.daily.find((d) => d.date === selectedDayDate)
                            : null) || todayForecast;
                        const daylight = formatDaylightDuration(
                          activeDay.sunrise,
                          activeDay.sunset,
                          snapshot.current.time
                        );
                        const nowHourPrefix = snapshot.current.time.slice(0, 13);
                        const hourlyUvNow =
                          snapshot.hourly.find((h) => h.time.slice(0, 13) === nowHourPrefix)
                            ?.uvIndex ?? null;
                        const currentUv = snapshot.airQuality?.uvIndex ?? hourlyUvNow;
                        const isFutureDay = Boolean(selectedDayDate && selectedDayDate !== todayKey);
                        const rawMaxUv = activeDay.uvIndexMax;
                        const maxUv =
                          !isFutureDay && currentUv !== null
                            ? Math.max(rawMaxUv, currentUv)
                            : rawMaxUv;
                        const uvMeta = getUvRiskMeta(currentUv !== null ? Math.max(currentUv, maxUv) : maxUv);
                        const moon = getMoonPhaseInfo(activeDay.date, {
                          latitude: activeLocation.latitude,
                          utcOffsetSeconds: snapshot.utcOffsetSeconds,
                          isToday: !isFutureDay,
                        });
                        const uvToneClass =
                          uvMeta.tone === 'rose'
                            ? 'text-rose-700 dark:text-rose-400'
                            : uvMeta.tone === 'orange'
                            ? 'text-orange-700 dark:text-orange-400'
                            : uvMeta.tone === 'amber'
                            ? 'text-amber-700 dark:text-amber-400'
                            : 'text-emerald-700 dark:text-emerald-400';
                        const uvDisplayVal = isFutureDay
                          ? maxUv
                          : currentUv !== null
                          ? currentUv
                          : maxUv;
                        const uvScalePct = Math.max(0, Math.min(100, (uvDisplayVal / 11) * 100));
                        const uvMaxPct = Math.max(0, Math.min(100, (maxUv / 11) * 100));
                        const uvDotColor =
                          uvDisplayVal < 3
                            ? '#10B981'
                            : uvDisplayVal < 6
                            ? '#EAB308'
                            : uvDisplayVal < 8
                            ? '#F97316'
                            : uvDisplayVal < 11
                            ? '#DC2626'
                            : '#7C3AED';
                        const showPeakTick = !isFutureDay && maxUv > uvDisplayVal + 0.35;

                        return (
                          <div className="flex-1 flex flex-col justify-between gap-3.5">
                            {/* Sunrise / Sunset + Daylight bar */}
                            <div className="space-y-2">
                              <div className="flex items-center justify-between gap-2 text-xs">
                                <span className="inline-flex items-center gap-1.5 text-slate-700 dark:text-slate-200">
                                  <Sunrise className="w-5 h-5 text-amber-500 shrink-0" />
                                  <span className="font-mono tabular-nums font-semibold">
                                    {formatClockHHMM(activeDay.sunrise)}
                                  </span>
                                </span>
                                <span className="inline-flex items-center gap-1.5 text-slate-700 dark:text-slate-200">
                                  <Sunset className="w-5 h-5 text-orange-500 shrink-0" />
                                  <span className="font-mono tabular-nums font-semibold">
                                    {formatClockHHMM(activeDay.sunset)}
                                  </span>
                                </span>
                              </div>

                              <div className="h-2 w-full rounded-full bg-slate-200 dark:bg-slate-800 overflow-hidden">
                                <div
                                  className="h-full rounded-full bg-amber-500 dark:bg-amber-400"
                                  style={{ width: `${Math.round(daylight.progress * 100)}%` }}
                                />
                              </div>
                              <div className="text-[11px] text-slate-500 dark:text-slate-400 flex items-center justify-between">
                                <span>Tageslänge</span>
                                <span className="font-mono tabular-nums">{daylight.label}</span>
                              </div>
                            </div>

                            {/* Moon Phase */}
                            <div
                              className="pt-3 border-t border-slate-200 dark:border-slate-800 flex items-center gap-3 cursor-help"
                              title={`${moon.label} (${moon.illumination}% beleuchtet · Mondalter ${moon.ageDays.toFixed(1)} Tage) — ${
                                moon.southernHemisphere
                                  ? 'Ansicht Südhalbkugel: Die beleuchtete Seite erscheint gegenüber Europa gespiegelt.'
                                  : 'Ansicht Nordhalbkugel (zunehmend rechts, abnehmend links beleuchtet).'
                              }`}
                            >
                              <MoonPhaseIcon
                                phase={moon.phase}
                                illumination={moon.illumination}
                                southernHemisphere={moon.southernHemisphere}
                                className="w-10 h-10 shrink-0"
                              />
                              <div className="min-w-0 flex-1 space-y-0.5">
                                <div className="flex items-center justify-between gap-2">
                                  <span className="text-xs font-semibold text-slate-900 dark:text-slate-100 truncate">
                                    {moon.label}
                                  </span>
                                  <span className="font-mono tabular-nums text-[11px] font-medium text-slate-600 dark:text-slate-300 shrink-0">
                                    {moon.illumination}%
                                  </span>
                                </div>
                                <div className="text-[11px] text-slate-500 dark:text-slate-400 truncate">
                                  {moon.hemisphereLabel} · {moon.nextMilestone}
                                </div>
                              </div>
                            </div>

                            {/* UV Index + Color Scale */}
                            <div
                              className="pt-3 border-t border-slate-200 dark:border-slate-800 space-y-2"
                              title={WEATHER_ABBR_HELP.UV}
                            >
                              <div className="flex items-center justify-between">
                                <span className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-700 dark:text-slate-200 cursor-help">
                                  <Sun className="w-5 h-5 text-amber-500" />
                                  <span className="underline decoration-dotted decoration-slate-400/70 underline-offset-2">
                                    UV-Index
                                  </span>
                                </span>
                                <span className={`text-xs font-semibold ${uvToneClass}`}>
                                  {uvMeta.label}
                                </span>
                              </div>

                              <div className="flex flex-wrap items-baseline gap-x-4 gap-y-1 font-mono tabular-nums">
                                {currentUv !== null && (
                                  <div className="text-xs text-slate-600 dark:text-slate-300">
                                    Aktuell:{' '}
                                    <span className="text-base font-semibold text-slate-900 dark:text-slate-100">
                                      {currentUv.toFixed(1)}
                                    </span>
                                  </div>
                                )}
                                <div className="text-xs text-slate-600 dark:text-slate-300">
                                  Max:{' '}
                                  <span className="text-base font-semibold text-slate-900 dark:text-slate-100">
                                    {maxUv.toFixed(1)}
                                  </span>
                                </div>
                              </div>

                              <div
                                className="space-y-1 cursor-help"
                                title={`UV-Index: Aktuell ${currentUv !== null ? currentUv.toFixed(1) : '—'} · Tagesmaximum ${maxUv.toFixed(1)} (${uvMeta.label}) · Skala: 0–2 Niedrig · 3–5 Mäßig · 6–7 Hoch · 8–10 Sehr hoch · 11+ Extrem`}
                              >
                                <div className="relative h-4 flex items-center">
                                  <div
                                    className="w-full h-2 rounded-full shadow-inner"
                                    style={{
                                      background:
                                        'linear-gradient(90deg, #10B981 0%, #EAB308 27%, #F97316 55%, #DC2626 78%, #7C3AED 100%)',
                                    }}
                                  />
                                  {showPeakTick && (
                                    <span
                                      aria-hidden="true"
                                      className="absolute top-1/2 -translate-y-1/2 -translate-x-1/2 w-0.5 h-3.5 rounded-full bg-slate-900/70 dark:bg-white/80"
                                      style={{ left: `${uvMaxPct}%` }}
                                    />
                                  )}
                                  <span
                                    className="absolute top-1/2 -translate-y-1/2 -translate-x-1/2 w-3.5 h-3.5 rounded-full border-2 border-white dark:border-[#111821] shadow-md transition-all duration-300"
                                    style={{
                                      left: `${uvScalePct}%`,
                                      backgroundColor: uvDotColor,
                                    }}
                                  />
                                </div>
                                <div className="flex items-center justify-between text-[10px] text-slate-500 dark:text-slate-400">
                                  <span>Niedrig</span>
                                  <span>Hoch</span>
                                  <span>Extrem</span>
                                </div>
                              </div>

                              <p className="text-[11px] text-slate-500 dark:text-slate-400 leading-relaxed">
                                {uvMeta.advice}
                              </p>
                            </div>
                          </div>
                        );
                      })()}
                    </div>
                  );
                }

                if (widgetId === 'air_quality') {
                  return (
                    <div className="flex-1 flex flex-col justify-between gap-3">
                      <div className="flex items-center justify-between gap-2">
                        <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-500 dark:text-slate-400 truncate">
                          Luftqualität & Pollenflug
                        </h3>
                        {renderDragHandle('Luftqualität & Pollenflug')}
                      </div>

                      {snapshot.airQuality ? (() => {
                        const aq = snapshot.airQuality;
                        const eaqiMeta = getEaqiMeta(aq.europeanAqi);
                        const eaqiColor =
                          eaqiMeta.tone === 'rose'
                            ? 'text-rose-700 dark:text-rose-400'
                            : eaqiMeta.tone === 'orange'
                            ? 'text-orange-700 dark:text-orange-400'
                            : eaqiMeta.tone === 'amber'
                            ? 'text-amber-700 dark:text-amber-400'
                            : eaqiMeta.tone === 'emerald'
                            ? 'text-emerald-700 dark:text-emerald-400'
                            : 'text-slate-500 dark:text-slate-400';

                        const eaqiScalePct =
                          aq.europeanAqi !== null
                            ? Math.max(0, Math.min(100, (aq.europeanAqi / 100) * 100))
                            : null;
                        const eaqiDotColor =
                          aq.europeanAqi === null
                            ? '#94A3B8'
                            : aq.europeanAqi <= 20
                            ? '#10B981'
                            : aq.europeanAqi <= 40
                            ? '#84CC16'
                            : aq.europeanAqi <= 60
                            ? '#F59E0B'
                            : aq.europeanAqi <= 80
                            ? '#F97316'
                            : '#DC2626';

                        return (
                          <div className="flex-1 flex flex-col justify-between gap-3">
                            <div className="space-y-2.5">
                              <div
                                className="flex items-baseline justify-between gap-2 cursor-help"
                                title={WEATHER_ABBR_HELP.EAQI}
                              >
                                <div className="flex items-baseline gap-1.5">
                                  <span className="font-mono tabular-nums text-2xl font-semibold text-slate-900 dark:text-slate-100">
                                    {aq.europeanAqi !== null ? Math.round(aq.europeanAqi) : '—'}
                                  </span>
                                  <span className="text-[11px] text-slate-500 dark:text-slate-400 underline decoration-dotted decoration-slate-400/70 underline-offset-2">
                                    EAQI
                                  </span>
                                </div>
                                <span className={`text-xs font-semibold ${eaqiColor}`}>
                                  {eaqiMeta.label}
                                </span>
                              </div>

                              <div
                                className="space-y-1 cursor-help"
                                title={`Aktueller Wert: ${aq.europeanAqi !== null ? Math.round(aq.europeanAqi) : '—'} EAQI (${eaqiMeta.label}) · Skala: 0–20 Sehr gut · 21–40 Gut · 41–60 Mäßig · 61–80 Schlecht · 81–100+ Sehr schlecht`}
                              >
                                <div className="relative h-4 flex items-center">
                                  <div
                                    className="w-full h-2 rounded-full shadow-inner"
                                    style={{
                                      background:
                                        'linear-gradient(90deg, #10B981 0%, #84CC16 25%, #F59E0B 50%, #F97316 75%, #DC2626 100%)',
                                    }}
                                  />
                                  {eaqiScalePct !== null && (
                                    <span
                                      className="absolute top-1/2 -translate-y-1/2 -translate-x-1/2 w-3.5 h-3.5 rounded-full border-2 border-white dark:border-[#111821] shadow-md transition-all duration-300"
                                      style={{
                                        left: `${eaqiScalePct}%`,
                                        backgroundColor: eaqiDotColor,
                                      }}
                                    />
                                  )}
                                </div>
                                <div className="flex items-center justify-between text-[10px] text-slate-500 dark:text-slate-400">
                                  <span>Sehr gut</span>
                                  <span>Mäßig</span>
                                  <span>Sehr schlecht</span>
                                </div>
                              </div>

                              <div className="grid grid-cols-4 gap-1.5 text-center">
                                {(
                                  [
                                    ['PM2.5', aq.pm25],
                                    ['PM10', aq.pm10],
                                    ['O₃', aq.ozone],
                                    ['NO₂', aq.nitrogenDioxide],
                                  ] as [string, number | null][]
                                ).map(([label, val]) => (
                                  <div
                                    key={label}
                                    title={`${WEATHER_ABBR_HELP[label] || label}${typeof val === 'number' ? ` Aktuell: ${val.toFixed(1)} µg/m³.` : ''}`}
                                    className="rounded-lg border border-slate-200/80 dark:border-slate-800 bg-slate-50/50 dark:bg-[#0D131B] px-1.5 py-1.5 cursor-help hover:border-slate-300 dark:hover:border-slate-700 transition-colors"
                                  >
                                    <div className="text-[10px] font-medium text-slate-500 dark:text-slate-400 underline decoration-dotted decoration-slate-400/60 underline-offset-2">
                                      {label}
                                    </div>
                                    <div className="font-mono tabular-nums text-xs font-semibold text-slate-900 dark:text-slate-100 mt-0.5">
                                      {typeof val === 'number' ? val.toFixed(0) : '—'}
                                    </div>
                                  </div>
                                ))}
                              </div>
                            </div>

                            <div className="pt-3 border-t border-slate-200 dark:border-slate-800 space-y-1.5">
                              <div
                                className="flex items-center gap-1.5 text-[11px] font-medium text-slate-700 dark:text-slate-200 cursor-help"
                                title={WEATHER_ABBR_HELP.POLLEN}
                              >
                                <Flower2 className="w-3.5 h-3.5 text-emerald-700 dark:text-emerald-400" />
                                <span>Pollenflug (Europa)</span>
                              </div>
                              <div
                                className={`grid gap-x-3 gap-y-1 ${
                                  rowCols === 1 ? 'grid-cols-2 sm:grid-cols-3' : 'grid-cols-2'
                                }`}
                              >
                                {aq.pollen.map((item) => {
                                  const pMeta = getPollenLevelMeta(item.value);
                                  const pTone =
                                    pMeta.tone === 'rose'
                                      ? 'text-rose-700 dark:text-rose-400'
                                      : pMeta.tone === 'amber'
                                      ? 'text-amber-700 dark:text-amber-400'
                                      : pMeta.tone === 'emerald'
                                      ? 'text-emerald-700 dark:text-emerald-400'
                                      : 'text-slate-400 dark:text-slate-500';
                                  return (
                                    <div
                                      key={item.key}
                                      title={`${item.label}: ${pMeta.label}${item.value !== null ? ` (${item.value.toFixed(1)} Körner/m³)` : ''} · ${WEATHER_ABBR_HELP.POLLEN}`}
                                      className="flex items-center justify-between text-[11px] py-0.5 border-b border-slate-100 dark:border-slate-800/70 cursor-help"
                                    >
                                      <span className="text-slate-700 dark:text-slate-300 truncate">
                                        {item.label}
                                      </span>
                                      <span className={`font-medium shrink-0 ml-1 ${pTone}`}>{pMeta.label}</span>
                                    </div>
                                  );
                                })}
                              </div>
                            </div>
                          </div>
                        );
                      })() : (
                        <p className="text-xs text-slate-500 dark:text-slate-400">
                          Luftqualitäts- und Pollenflugdaten sind für diesen Standort derzeit nicht verfügbar.
                        </p>
                      )}
                    </div>
                  );
                }

                if (widgetId === 'hourly') {
                  return (
                    <div className="flex-1 flex flex-col justify-between gap-3 min-w-0">
                      <div className="flex items-center justify-between gap-2">
                        <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-500 dark:text-slate-400 truncate">
                          {hourlyDisplay.title}
                        </h3>
                        <div className="flex items-center gap-2 shrink-0">
                          {hourlyDisplay.isFilteredDay && (
                            <button
                              type="button"
                              onClick={() => {
                                setSelectedDayDate(null);
                                onClearFocusDate();
                              }}
                              className="text-xs font-medium text-emerald-700 dark:text-emerald-400 hover:underline cursor-pointer"
                            >
                              Zurück zu den nächsten 24 Std.
                            </button>
                          )}
                          {renderDragHandle('Stündliche Vorhersage')}
                        </div>
                      </div>

                      <div className="flex items-stretch gap-2 overflow-x-auto pb-5 [scrollbar-gutter:stable]">
                        {hourlyDisplay.points.map((pt, idx) => {
                          const meta = getWmoWeatherMeta(pt.weatherCode, pt.isDay);
                          const hourLabel = formatClockHHMM(pt.time);
                          const rainProb = Math.max(0, Math.min(100, Math.round(pt.precipitationProbability)));
                          const isNow = !hourlyDisplay.isFilteredDay && idx === 0;
                          return (
                            <div
                              key={pt.time}
                              title={`${hourLabel} Uhr · ${meta.label} · Wind ${Math.round(pt.windSpeed)} km/h`}
                              className={`w-[80px] shrink-0 rounded-lg border px-2 py-2.5 flex flex-col items-center justify-between gap-1.5 text-center ${
                                isNow
                                  ? 'border-emerald-600/50 bg-emerald-50/50 dark:bg-emerald-950/30'
                                  : 'border-slate-200/80 dark:border-slate-800 bg-slate-50/40 dark:bg-[#0D131B]'
                              }`}
                            >
                              <span
                                className={`text-[11px] font-mono tabular-nums ${
                                  isNow
                                    ? 'font-semibold text-emerald-800 dark:text-emerald-300'
                                    : 'text-slate-500 dark:text-slate-400'
                                }`}
                              >
                                {isNow ? 'Jetzt' : hourLabel}
                              </span>

                              <WeatherIcon iconKey={meta.iconKey} className="w-8 h-8" />

                              <span className="font-mono tabular-nums text-sm font-semibold text-slate-900 dark:text-slate-100">
                                {formatTemp(pt.temperature, unit, false)}
                              </span>

                              <div className="w-full space-y-1">
                                <div className="h-1 w-full rounded-full bg-slate-200 dark:bg-slate-800 overflow-hidden">
                                  <div
                                    className="h-full bg-sky-500 dark:bg-sky-400 rounded-full"
                                    style={{ width: `${rainProb}%` }}
                                  />
                                </div>
                                <div className="text-[10px] font-mono tabular-nums text-sky-700 dark:text-sky-400 leading-none">
                                  {rainProb}%
                                  {pt.precipitation >= 0.1 ? ` · ${pt.precipitation.toFixed(1)}` : ''}
                                </div>
                              </div>

                              <span className="text-[10px] font-mono tabular-nums text-slate-400 dark:text-slate-500">
                                {Math.round(pt.windSpeed)} km/h
                              </span>
                            </div>
                          );
                        })}
                      </div>
                    </div>
                  );
                }

                if (widgetId === 'radar') {
                  return (
                    <WeatherRadarCard
                      latitude={activeLocation.latitude}
                      longitude={activeLocation.longitude}
                      locationName={activeLocation.name}
                      rowCols={rowCols}
                      dragHandle={renderDragHandle('Niederschlagsradar')}
                    />
                  );
                }

                // widgetId === 'daily'
                const gridColsClass =
                  rowCols === 1
                    ? 'grid-cols-[minmax(120px,1.2fr)_42px_minmax(70px,0.8fr)_minmax(76px,0.8fr)_minmax(130px,1.4fr)]'
                    : rowCols === 2
                    ? 'grid-cols-[minmax(90px,1.1fr)_36px_minmax(46px,0.55fr)_minmax(100px,1.2fr)]'
                    : 'grid-cols-[minmax(70px,1fr)_32px_minmax(64px,0.85fr)]';

                return (
                  <div className="flex-1 flex flex-col justify-between gap-3 min-w-0">
                    <div className="flex items-center justify-between gap-2">
                      <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-500 dark:text-slate-400 truncate">
                        7-Tage-Vorhersage
                      </h3>
                      <div className="flex items-center gap-2 shrink-0">
                        {rowCols === 1 && (
                          <span className="hidden sm:inline text-[11px] text-slate-500 dark:text-slate-400">
                            Tag anklicken für stündliche Details
                          </span>
                        )}
                        {renderDragHandle('7-Tage-Vorhersage')}
                      </div>
                    </div>

                    <div className="divide-y divide-slate-200/80 dark:divide-slate-800">
                      {snapshot.daily.map((day) => {
                        const meta = getWmoWeatherMeta(day.weatherCode, true);
                        const isToday = day.date === todayKey;
                        const isSelected = selectedDayDate === day.date;
                        const weekday = getFullGermanWeekday(day.date);
                        const span = Math.max(1, weekBounds.max - weekBounds.min);
                        const leftPct = ((day.tempMin - weekBounds.min) / span) * 100;
                        const widthPct = Math.max(6, ((day.tempMax - day.tempMin) / span) * 100);

                        return (
                          <button
                            key={day.date}
                            type="button"
                            onClick={() =>
                              setSelectedDayDate((prev) => (prev === day.date ? null : day.date))
                            }
                            className={`w-full py-2 px-2 -mx-2 rounded-lg grid ${gridColsClass} items-center gap-2 text-left transition-colors cursor-pointer ${
                              isSelected
                                ? 'bg-emerald-50/70 dark:bg-emerald-950/35'
                                : 'hover:bg-slate-50 dark:hover:bg-slate-800/50'
                            }`}
                          >
                            <div className="min-w-0">
                              <div className="text-sm font-medium text-slate-900 dark:text-slate-100 truncate">
                                {isToday ? (rowCols >= 3 ? 'Heute' : `Heute (${weekday})`) : weekday}
                              </div>
                              <div className="text-[11px] text-slate-500 dark:text-slate-400 truncate">
                                {formatShortDateGerman(day.date)}
                                {rowCols < 3 ? ` · ${meta.label}` : ''}
                              </div>
                            </div>

                            <div className="flex items-center justify-center">
                              <WeatherIcon iconKey={meta.iconKey} className="w-7 h-7" />
                            </div>

                            {rowCols <= 2 && (
                              <div className="font-mono tabular-nums text-xs text-sky-700 dark:text-sky-400 truncate">
                                {Math.round(day.precipitationProbabilityMax)}%
                                {rowCols === 1 && day.precipitationSum >= 0.1 && (
                                  <span className="text-slate-500 dark:text-slate-400">
                                    {' '}· {day.precipitationSum.toFixed(1)} mm
                                  </span>
                                )}
                              </div>
                            )}

                            {rowCols === 1 && (
                              <div className="hidden sm:flex items-center gap-1 font-mono tabular-nums text-xs text-slate-500 dark:text-slate-400">
                                <Wind className="w-3 h-3 shrink-0" />
                                <span>{Math.round(day.windGustsMax)} km/h</span>
                              </div>
                            )}

                            <div className="flex items-center gap-1.5 min-w-0">
                              <span className="font-mono tabular-nums text-xs text-slate-500 dark:text-slate-400 w-7 text-right shrink-0">
                                {formatTemp(day.tempMin, unit, false)}
                              </span>
                              {rowCols <= 2 && (
                                <div className="flex-1 h-1.5 rounded-full bg-slate-200 dark:bg-slate-800 relative overflow-hidden min-w-[28px]">
                                  <div
                                    className="absolute inset-y-0 rounded-full bg-emerald-600 dark:bg-emerald-500"
                                    style={{ left: `${leftPct}%`, width: `${widthPct}%` }}
                                  />
                                </div>
                              )}
                              <span className="font-mono tabular-nums text-xs font-semibold text-slate-900 dark:text-slate-100 w-7 shrink-0">
                                {formatTemp(day.tempMax, unit, false)}
                              </span>
                            </div>
                          </button>
                        );
                      })}
                    </div>
                  </div>
                );
              };

              const setValidDropTarget = (candidate: WeatherDropTarget | null) => {
                if (!candidate || !draggingWidgetId) {
                  if (dropTarget !== null) setDropTarget(null);
                  return;
                }
                if (isNoOpWeatherMove(widgetLayout, draggingWidgetId, candidate)) {
                  if (dropTarget !== null) setDropTarget(null);
                  return;
                }
                if (!isSameDropTarget(dropTarget, candidate)) {
                  setDropTarget(candidate);
                }
              };

              const renderRowGap = (rowIndex: number, isEdge: boolean) => {
                const target: WeatherDropTarget = { kind: 'row', rowIndex };
                const active =
                  draggingWidgetId !== null &&
                  isSameDropTarget(dropTarget, target) &&
                  !isNoOpWeatherMove(widgetLayout, draggingWidgetId, target);

                return (
                  <div
                    key={`row-gap-${rowIndex}`}
                    onDragOver={(e) => {
                      if (!draggingWidgetId) return;
                      e.preventDefault();
                      e.dataTransfer.dropEffect = 'move';
                      setValidDropTarget(target);
                    }}
                    onDrop={(e) => handleDropOnTarget(e, target)}
                    className={`w-full flex items-center justify-center transition-all duration-150 ${
                      active
                        ? 'h-14 my-2 rounded-xl border-2 border-dashed border-emerald-600 dark:border-emerald-500 bg-emerald-600/12 dark:bg-emerald-500/15'
                        : isEdge
                        ? draggingWidgetId
                          ? 'h-3'
                          : 'h-0'
                        : 'h-4'
                    }`}
                  >
                    {active && (
                      <span className="text-xs font-medium text-emerald-700 dark:text-emerald-300 pointer-events-none">
                        Als eigene Zeile hier platzieren
                      </span>
                    )}
                  </div>
                );
              };

              const renderColPlaceholder = (rowIndex: number, colIndex: number) => {
                const target: WeatherDropTarget = { kind: 'col', rowIndex, colIndex };
                const active =
                  draggingWidgetId !== null &&
                  isSameDropTarget(dropTarget, target) &&
                  !isNoOpWeatherMove(widgetLayout, draggingWidgetId, target);
                if (!active) return null;

                return (
                  <div
                    key={`col-placeholder-${rowIndex}-${colIndex}`}
                    onDragOver={(e) => {
                      if (!draggingWidgetId) return;
                      e.preventDefault();
                      e.stopPropagation();
                      e.dataTransfer.dropEffect = 'move';
                      setValidDropTarget(target);
                    }}
                    onDrop={(e) => handleDropOnTarget(e, target)}
                    className="hidden lg:flex w-20 shrink-0 rounded-xl border-2 border-dashed border-emerald-600 dark:border-emerald-500 bg-emerald-600/12 dark:bg-emerald-500/15 items-center justify-center transition-all duration-150"
                    aria-hidden="true"
                  />
                );
              };

              const renderStackPlaceholder = (
                rowIndex: number,
                colIndex: number,
                itemIndex: number
              ) => {
                const target: WeatherDropTarget = {
                  kind: 'stack',
                  rowIndex,
                  colIndex,
                  itemIndex,
                };
                const active =
                  draggingWidgetId !== null &&
                  isSameDropTarget(dropTarget, target) &&
                  !isNoOpWeatherMove(widgetLayout, draggingWidgetId, target);
                if (!active) return null;

                return (
                  <div
                    key={`stack-placeholder-${rowIndex}-${colIndex}-${itemIndex}`}
                    onDragOver={(e) => {
                      if (!draggingWidgetId) return;
                      e.preventDefault();
                      e.stopPropagation();
                      e.dataTransfer.dropEffect = 'move';
                      setValidDropTarget(target);
                    }}
                    onDrop={(e) => handleDropOnTarget(e, target)}
                    className="w-full h-16 shrink-0 rounded-xl border-2 border-dashed border-emerald-600 dark:border-emerald-500 bg-emerald-600/12 dark:bg-emerald-500/15 flex items-center justify-center transition-all duration-150"
                  >
                    <span className="text-xs font-medium text-emerald-700 dark:text-emerald-300 pointer-events-none">
                      In dieser Spalte platzieren
                    </span>
                  </div>
                );
              };

              const computeCardDropTarget = (
                rect: DOMRect,
                clientX: number,
                clientY: number,
                rowIndex: number,
                colIndex: number,
                itemIndex: number,
                colLength: number
              ): WeatherDropTarget => {
                const relY = (clientY - rect.top) / Math.max(1, rect.height);
                const relX = (clientX - rect.left) / Math.max(1, rect.width);
                if (relX < 0.22) {
                  return { kind: 'col', rowIndex, colIndex };
                }
                if (relX > 0.78) {
                  return { kind: 'col', rowIndex, colIndex: colIndex + 1 };
                }
                if (itemIndex === 0 && relY < 0.14) {
                  return { kind: 'row', rowIndex };
                }
                if (itemIndex === colLength - 1 && relY > 0.86) {
                  return { kind: 'row', rowIndex: rowIndex + 1 };
                }
                if (relY < 0.5) {
                  return { kind: 'stack', rowIndex, colIndex, itemIndex };
                }
                return { kind: 'stack', rowIndex, colIndex, itemIndex: itemIndex + 1 };
              };

              return (
                <div className="flex flex-col">
                  {renderRowGap(0, true)}
                  {widgetLayout.map((row, rowIndex) => (
                    <React.Fragment
                      key={`weather-row-${rowIndex}-${row.map((c) => c.join('-')).join('_')}`}
                    >
                      <div
                        onDragOver={(e) => {
                          if (!draggingWidgetId) return;
                          e.preventDefault();
                          e.dataTransfer.dropEffect = 'move';
                          if (e.target === e.currentTarget) {
                            const rect = e.currentTarget.getBoundingClientRect();
                            const relX = Math.max(
                              0,
                              Math.min(1, (e.clientX - rect.left) / Math.max(1, rect.width))
                            );
                            const approxCol = Math.round(relX * row.length);
                            setValidDropTarget({ kind: 'col', rowIndex, colIndex: approxCol });
                          }
                        }}
                        onDrop={(e) => {
                          if (!draggingWidgetId) return;
                          if (dropTarget) {
                            handleDropOnTarget(e, dropTarget);
                          }
                        }}
                        className="flex flex-col lg:flex-row items-stretch gap-4"
                      >
                        {renderColPlaceholder(rowIndex, 0)}
                        {row.map((col, colIndex) => (
                          <React.Fragment
                            key={`weather-col-${rowIndex}-${colIndex}-${col.join('_')}`}
                          >
                            <div
                              onDragOver={(e) => {
                                if (!draggingWidgetId) return;
                                if (e.target === e.currentTarget) {
                                  e.preventDefault();
                                  e.stopPropagation();
                                  e.dataTransfer.dropEffect = 'move';
                                  const rect = e.currentTarget.getBoundingClientRect();
                                  const relY = Math.max(
                                    0,
                                    Math.min(1, (e.clientY - rect.top) / Math.max(1, rect.height))
                                  );
                                  const approxItem = Math.round(relY * col.length);
                                  setValidDropTarget({
                                    kind: 'stack',
                                    rowIndex,
                                    colIndex,
                                    itemIndex: approxItem,
                                  });
                                }
                              }}
                              onDrop={(e) => {
                                if (!draggingWidgetId) return;
                                if (e.target === e.currentTarget && dropTarget) {
                                  handleDropOnTarget(e, dropTarget);
                                }
                              }}
                              className="flex-1 min-w-0 flex flex-col gap-4"
                            >
                              {renderStackPlaceholder(rowIndex, colIndex, 0)}
                              {col.map((widgetId, itemIndex) => {
                                const isBeingDragged = draggingWidgetId === widgetId;
                                return (
                                  <React.Fragment key={widgetId}>
                                    <section
                                      draggable
                                      onDragStart={(e) => handleWidgetDragStart(e, widgetId)}
                                      onDragEnd={handleWidgetDragEnd}
                                      onDragOver={(e) => {
                                        if (!draggingWidgetId) return;
                                        e.preventDefault();
                                        e.stopPropagation();
                                        e.dataTransfer.dropEffect = 'move';
                                        if (draggingWidgetId === widgetId) {
                                          setValidDropTarget(null);
                                          return;
                                        }
                                        const rect = e.currentTarget.getBoundingClientRect();
                                        const nextTarget = computeCardDropTarget(
                                          rect,
                                          e.clientX,
                                          e.clientY,
                                          rowIndex,
                                          colIndex,
                                          itemIndex,
                                          col.length
                                        );
                                        setValidDropTarget(nextTarget);
                                      }}
                                      onDrop={(e) => {
                                        if (!draggingWidgetId) return;
                                        e.preventDefault();
                                        e.stopPropagation();
                                        if (dropTarget) {
                                          handleDropOnTarget(e, dropTarget);
                                          return;
                                        }
                                        if (draggingWidgetId === widgetId) return;
                                        const rect = e.currentTarget.getBoundingClientRect();
                                        const finalTarget = computeCardDropTarget(
                                          rect,
                                          e.clientX,
                                          e.clientY,
                                          rowIndex,
                                          colIndex,
                                          itemIndex,
                                          col.length
                                        );
                                        handleDropOnTarget(e, finalTarget);
                                      }}
                                      className={`flex-1 min-w-0 rounded-xl bg-white dark:bg-[#111821] border p-4 flex flex-col justify-between transition-all ${
                                        isBeingDragged
                                          ? 'opacity-50 border-emerald-500 ring-2 ring-emerald-500/25'
                                          : 'border-slate-200 dark:border-slate-800 hover:border-slate-300 dark:hover:border-slate-700'
                                      }`}
                                    >
                                      {renderWidgetCard(widgetId, row.length)}
                                    </section>
                                    {renderStackPlaceholder(rowIndex, colIndex, itemIndex + 1)}
                                  </React.Fragment>
                                );
                              })}
                            </div>
                            {renderColPlaceholder(rowIndex, colIndex + 1)}
                          </React.Fragment>
                        ))}
                      </div>
                      {renderRowGap(rowIndex + 1, rowIndex === widgetLayout.length - 1)}
                    </React.Fragment>
                  ))}
                </div>
              );
            })()}
          </>
        )}
      </div>
    </div>
  );
};
