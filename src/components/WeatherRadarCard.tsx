import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  Crosshair,
  Loader2,
  Minus,
  Pause,
  Play,
  Plus,
  Radar,
  RefreshCw,
} from 'lucide-react';
import { pad2 } from '../utils/dateUtils';

interface RainViewerFrame {
  time: number;
  path: string;
  isNowcast?: boolean;
}

interface RainViewerMeta {
  host: string;
  fetchedAt: number;
  frames: RainViewerFrame[];
}

interface WeatherRadarCardProps {
  latitude: number;
  longitude: number;
  locationName: string;
  rowCols: number;
  dragHandle: React.ReactNode;
}

const MIN_ZOOM = 4;
const MAX_ZOOM = 10;
const DEFAULT_ZOOM = 7;
const MAX_RADAR_TILE_ZOOM = 7;
const TILE_SIZE = 256;
const META_CACHE_TTL_MS = 5 * 60 * 1000;
const MAX_CACHED_TILES = 240;
const TILE_RETRY_COOLDOWN_MS = 30 * 1000;
const MAX_META_RESPONSE_BYTES = 5 * 1024 * 1024;
const DEFAULT_RAINVIEWER_HOST = 'https://tilecache.rainviewer.com';
const SAFE_RAINVIEWER_PATH_RE = /^\/[A-Za-z0-9_./-]+$/;

type TileCacheEntry =
  | { status: 'loaded'; image: HTMLImageElement }
  | { status: 'loading' }
  | { status: 'error'; failedAt: number };

let cachedMeta: RainViewerMeta | null = null;
const tileImageCache = new Map<string, TileCacheEntry>();

function clampLat(lat: number): number {
  return Math.max(-85.0511, Math.min(85.0511, lat));
}

function wrapLon(lon: number): number {
  return ((((lon + 180) % 360) + 360) % 360) - 180;
}

function latLonToWorldPx(lat: number, lon: number, zoom: number): { x: number; y: number } {
  const clamped = clampLat(lat);
  const sinLat = Math.sin((clamped * Math.PI) / 180);
  const worldSize = TILE_SIZE * Math.pow(2, zoom);
  const x = ((lon + 180) / 360) * worldSize;
  const y = (0.5 - Math.log((1 + sinLat) / (1 - sinLat)) / (4 * Math.PI)) * worldSize;
  return { x, y };
}

function worldPxToLatLon(wx: number, wy: number, zoom: number): { lat: number; lon: number } {
  const worldSize = TILE_SIZE * Math.pow(2, zoom);
  const lon = wrapLon((wx / worldSize) * 360 - 180);
  const n = Math.PI - (2 * Math.PI * wy) / worldSize;
  const lat = clampLat((180 / Math.PI) * Math.atan(0.5 * (Math.exp(n) - Math.exp(-n))));
  return { lat, lon };
}

function formatFrameTime(unixSec: number): string {
  const d = new Date(unixSec * 1000);
  return `${pad2(d.getHours())}:${pad2(d.getMinutes())} Uhr`;
}

function formatRelativeAge(unixSec: number, isNowcast?: boolean): string {
  const diffMin = Math.round((unixSec * 1000 - Date.now()) / 60000);
  if (isNowcast && diffMin > 2) return `+${diffMin} Min.`;
  if (Math.abs(diffMin) <= 12) return 'Aktuell';
  if (diffMin < 0) return `${diffMin} Min.`;
  return `+${diffMin} Min.`;
}

function getBasemapUrl(z: number, x: number, y: number, isDark: boolean): string {
  if (isDark) {
    return `https://services.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Base/MapServer/tile/${z}/${y}/${x}`;
  }
  return `https://tile.openstreetmap.de/${z}/${x}/${y}.png`;
}

function getDarkReferenceUrl(z: number, x: number, y: number): string {
  return `https://services.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Reference/MapServer/tile/${z}/${y}/${x}`;
}

function sanitizeRainViewerHost(raw: unknown): string {
  if (typeof raw !== 'string') return DEFAULT_RAINVIEWER_HOST;
  const candidate = raw.trim().replace(/\/+$/, '');
  if (!candidate) return DEFAULT_RAINVIEWER_HOST;
  try {
    const parsed = new URL(candidate);
    const hostname = parsed.hostname.toLowerCase();
    if (
      parsed.protocol !== 'https:' ||
      !hostname ||
      parsed.username ||
      parsed.password ||
      (parsed.pathname !== '' && parsed.pathname !== '/') ||
      parsed.search ||
      parsed.hash ||
      (parsed.port !== '' && parsed.port !== '443')
    ) {
      return DEFAULT_RAINVIEWER_HOST;
    }
    if (hostname !== 'rainviewer.com' && !hostname.endsWith('.rainviewer.com')) {
      return DEFAULT_RAINVIEWER_HOST;
    }
    return `https://${hostname}`;
  } catch {
    return DEFAULT_RAINVIEWER_HOST;
  }
}

function sanitizeRainViewerPath(raw: unknown): string | null {
  if (typeof raw !== 'string') return null;
  const cleaned = raw.trim();
  if (
    !cleaned ||
    cleaned.length > 256 ||
    cleaned.includes('..') ||
    cleaned.includes('//') ||
    !SAFE_RAINVIEWER_PATH_RE.test(cleaned)
  ) {
    return null;
  }
  return cleaned;
}

function getRadarTileUrl(host: string, path: string, z: number, x: number, y: number): string {
  const safeHost = sanitizeRainViewerHost(host);
  const safePath = sanitizeRainViewerPath(path);
  if (!safePath) return '';
  return `${safeHost}${safePath}/${TILE_SIZE}/${z}/${x}/${y}/2/1_1.png`;
}

function trimTileCache(now = Date.now()): void {
  if (tileImageCache.size > MAX_CACHED_TILES) {
    for (const [key, entry] of tileImageCache) {
      if (entry.status === 'error' && now - entry.failedAt >= TILE_RETRY_COOLDOWN_MS) {
        tileImageCache.delete(key);
      }
    }
  }
  while (tileImageCache.size > MAX_CACHED_TILES) {
    const oldestKey = tileImageCache.keys().next().value;
    if (!oldestKey) break;
    tileImageCache.delete(oldestKey);
  }
}

function clearFailedRadarTiles(): void {
  for (const [key, entry] of tileImageCache) {
    if (entry.status === 'error') {
      tileImageCache.delete(key);
    }
  }
}

async function fetchRainViewerMeta(force = false): Promise<RainViewerMeta> {
  if (!force && cachedMeta && Date.now() - cachedMeta.fetchedAt < META_CACHE_TTL_MS) {
    return cachedMeta;
  }
  const res = await fetch('https://api.rainviewer.com/public/weather-maps.json');
  if (!res.ok) {
    throw new Error(`RainViewer HTTP ${res.status}`);
  }
  const contentLength = res.headers.get('content-length');
  if (contentLength && Number(contentLength) > MAX_META_RESPONSE_BYTES) {
    throw new Error('RainViewer Antwort überschreitet Größenlimit');
  }
  const rawText = await res.text();
  if (rawText.length > MAX_META_RESPONSE_BYTES) {
    throw new Error('RainViewer Antwort überschreitet Größenlimit');
  }
  const json = JSON.parse(rawText);
  const host: string = sanitizeRainViewerHost(json?.host);
  const past: RainViewerFrame[] = Array.isArray(json?.radar?.past)
    ? json.radar.past
        .map((f: unknown): RainViewerFrame | null => {
          if (!f || typeof f !== 'object') return null;
          const rec = f as { time?: unknown; path?: unknown };
          const safePath = sanitizeRainViewerPath(rec.path);
          if (!safePath) return null;
          return {
            time: Number(rec.time ?? 0),
            path: safePath,
            isNowcast: false,
          };
        })
        .filter((f: RainViewerFrame | null): f is RainViewerFrame => f !== null)
    : [];
  const nowcast: RainViewerFrame[] = Array.isArray(json?.radar?.nowcast)
    ? json.radar.nowcast
        .map((f: unknown): RainViewerFrame | null => {
          if (!f || typeof f !== 'object') return null;
          const rec = f as { time?: unknown; path?: unknown };
          const safePath = sanitizeRainViewerPath(rec.path);
          if (!safePath) return null;
          return {
            time: Number(rec.time ?? 0),
            path: safePath,
            isNowcast: true,
          };
        })
        .filter((f: RainViewerFrame | null): f is RainViewerFrame => f !== null)
    : [];

  const meta: RainViewerMeta = {
    host,
    fetchedAt: Date.now(),
    frames: [...past, ...nowcast],
  };
  cachedMeta = meta;
  return meta;
}

export const WeatherRadarCard: React.FC<WeatherRadarCardProps> = ({
  latitude,
  longitude,
  locationName,
  rowCols,
  dragHandle,
}) => {
  const [center, setCenter] = useState<{ lat: number; lon: number }>({
    lat: latitude,
    lon: longitude,
  });
  const [zoom, setZoom] = useState<number>(DEFAULT_ZOOM);
  const [meta, setMeta] = useState<RainViewerMeta | null>(cachedMeta);
  const [frameIndex, setFrameIndex] = useState<number>(() =>
    cachedMeta && cachedMeta.frames.length > 0 ? cachedMeta.frames.length - 1 : 0
  );
  const [isPlaying, setIsPlaying] = useState<boolean>(false);
  const [loading, setLoading] = useState<boolean>(!cachedMeta);
  const [error, setError] = useState<string | null>(null);
  const [isDark, setIsDark] = useState<boolean>(() =>
    typeof document !== 'undefined' && document.documentElement.classList.contains('dark')
  );
  const [isPanning, setIsPanning] = useState<boolean>(false);
  const [renderTick, setRenderTick] = useState<number>(0);

  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const viewportRef = useRef<HTMLDivElement | null>(null);
  const panStateRef = useRef<{
    pointerId: number;
    startX: number;
    startY: number;
    startCenterWx: number;
    startCenterWy: number;
  } | null>(null);
  const mountedRef = useRef<boolean>(true);
  const rafIdRef = useRef<number | null>(null);
  const retryTimerRef = useRef<number | null>(null);

  const scheduleRedraw = useCallback(() => {
    if (!mountedRef.current || rafIdRef.current !== null) return;
    if (typeof window !== 'undefined' && typeof window.requestAnimationFrame === 'function') {
      rafIdRef.current = window.requestAnimationFrame(() => {
        rafIdRef.current = null;
        if (mountedRef.current) {
          setRenderTick((t) => t + 1);
        }
      });
    } else {
      setRenderTick((t) => t + 1);
    }
  }, []);

  const scheduleRetryAfterCooldown = useCallback(
    (delayMs = TILE_RETRY_COOLDOWN_MS) => {
      if (!mountedRef.current || retryTimerRef.current !== null || typeof window === 'undefined') {
        return;
      }
      const waitMs = Math.max(50, Math.ceil(delayMs)) + 50;
      retryTimerRef.current = window.setTimeout(() => {
        retryTimerRef.current = null;
        scheduleRedraw();
      }, waitMs);
    },
    [scheduleRedraw]
  );

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      if (rafIdRef.current !== null && typeof window !== 'undefined') {
        window.cancelAnimationFrame(rafIdRef.current);
        rafIdRef.current = null;
      }
      if (retryTimerRef.current !== null && typeof window !== 'undefined') {
        window.clearTimeout(retryTimerRef.current);
        retryTimerRef.current = null;
      }
    };
  }, []);

  // Sync theme with document dark class
  useEffect(() => {
    if (typeof document === 'undefined') return;
    const updateTheme = () => {
      setIsDark(document.documentElement.classList.contains('dark'));
    };
    updateTheme();
    const obs = new MutationObserver(updateTheme);
    obs.observe(document.documentElement, { attributes: true, attributeFilter: ['class'] });
    return () => obs.disconnect();
  }, []);

  // Re-center when active location changes
  useEffect(() => {
    setCenter({ lat: latitude, lon: longitude });
    setZoom(DEFAULT_ZOOM);
  }, [latitude, longitude]);

  const loadMeta = useCallback(
    async (force = false) => {
      if (force) {
        clearFailedRadarTiles();
        scheduleRedraw();
      }
      setLoading(true);
      setError(null);
    try {
      const next = await fetchRainViewerMeta(force);
      if (!mountedRef.current) return;
      setMeta(next);
      setFrameIndex((prev) => {
        if (next.frames.length === 0) return 0;
        if (force || prev >= next.frames.length) {
          const lastPastIdx = next.frames.reduce(
            (acc, f, idx) => (!f.isNowcast ? idx : acc),
            next.frames.length - 1
          );
          return lastPastIdx;
        }
        return prev;
      });
    } catch {
      if (!mountedRef.current) return;
      setError('Radardaten konnten aktuell nicht geladen werden.');
    } finally {
      if (mountedRef.current) setLoading(false);
    }
    },
    [scheduleRedraw]
  );

  useEffect(() => {
    void loadMeta(false);
  }, [loadMeta]);

  const frames = meta?.frames ?? [];
  const activeFrame = frames[Math.min(frameIndex, Math.max(0, frames.length - 1))] ?? null;

  // Smooth timeline playback with a brief pause on the latest frame
  useEffect(() => {
    if (!isPlaying || frames.length <= 1) return;
    const atEnd = frameIndex >= frames.length - 1;
    const delay = atEnd ? 1300 : 650;
    const timer = window.setTimeout(() => {
      setFrameIndex((prev) => (prev + 1) % frames.length);
    }, delay);
    return () => window.clearTimeout(timer);
  }, [isPlaying, frameIndex, frames.length]);

  const requestTile = useCallback(
    (url: string): HTMLImageElement | null => {
      if (!url || !url.startsWith('https://')) {
        return null;
      }
      const now = Date.now();
      const existing = tileImageCache.get(url);
      if (existing) {
        if (existing.status === 'loaded') {
          return existing.image;
        }
        if (existing.status === 'loading') {
          return null;
        }
        const elapsed = now - existing.failedAt;
        if (elapsed < TILE_RETRY_COOLDOWN_MS) {
          scheduleRetryAfterCooldown(TILE_RETRY_COOLDOWN_MS - elapsed);
          return null;
        }
        tileImageCache.delete(url);
      }
      tileImageCache.set(url, { status: 'loading' });
      trimTileCache(now);
      const img = new Image();
      img.crossOrigin = 'anonymous';
      img.onload = () => {
        tileImageCache.set(url, { status: 'loaded', image: img });
        trimTileCache();
        scheduleRedraw();
      };
      img.onerror = () => {
        tileImageCache.set(url, { status: 'error', failedAt: Date.now() });
        trimTileCache();
        scheduleRetryAfterCooldown();
      };
      img.src = url;
      return null;
    },
    [scheduleRedraw, scheduleRetryAfterCooldown]
  );

  // ResizeObserver for crisp HiDPI rendering
  useEffect(() => {
    const el = viewportRef.current;
    if (!el || typeof ResizeObserver === 'undefined') return;
    const ro = new ResizeObserver(() => {
      scheduleRedraw();
    });
    ro.observe(el);
    return () => ro.disconnect();
  }, [scheduleRedraw]);

  // Draw basemap + radar overlay + location pin on canvas
  useEffect(() => {
    const canvas = canvasRef.current;
    const container = viewportRef.current;
    if (!canvas || !container) return;

    const width = Math.max(1, Math.floor(container.clientWidth));
    const height = Math.max(1, Math.floor(container.clientHeight));
    const dpr = Math.min(2, window.devicePixelRatio || 1);

    if (canvas.width !== Math.round(width * dpr) || canvas.height !== Math.round(height * dpr)) {
      canvas.width = Math.round(width * dpr);
      canvas.height = Math.round(height * dpr);
    }

    const ctx = canvas.getContext('2d');
    if (!ctx) return;
    ctx.save();
    ctx.scale(dpr, dpr);

    // Background fill matching basemap tone while tiles load
    ctx.fillStyle = isDark ? '#0e141b' : '#e8eff5';
    ctx.fillRect(0, 0, width, height);

    const centerWorld = latLonToWorldPx(center.lat, center.lon, zoom);
    const originX = centerWorld.x - width / 2;
    const originY = centerWorld.y - height / 2;

    const numTiles = Math.pow(2, zoom);
    const minTileX = Math.floor(originX / TILE_SIZE);
    const maxTileX = Math.floor((originX + width) / TILE_SIZE);
    const minTileY = Math.max(0, Math.floor(originY / TILE_SIZE));
    const maxTileY = Math.min(numTiles - 1, Math.floor((originY + height) / TILE_SIZE));

    // 1. Basemap tiles
    for (let ty = minTileY; ty <= maxTileY; ty++) {
      for (let tx = minTileX; tx <= maxTileX; tx++) {
        const wrappedX = ((tx % numTiles) + numTiles) % numTiles;
        const dx = Math.floor(tx * TILE_SIZE - originX);
        const dy = Math.floor(ty * TILE_SIZE - originY);
        const url = getBasemapUrl(zoom, wrappedX, ty, isDark);
        const img = requestTile(url);
        if (img) {
          ctx.drawImage(img, dx, dy, TILE_SIZE + 0.5, TILE_SIZE + 0.5);
        } else {
          ctx.strokeStyle = isDark ? 'rgba(148,163,184,0.08)' : 'rgba(100,116,139,0.12)';
          ctx.strokeRect(dx, dy, TILE_SIZE, TILE_SIZE);
        }
      }
    }

    // 2. RainViewer precipitation overlay (overzoom cleanly above z=7)
    if (meta && activeFrame) {
      const radarZoom = Math.min(zoom, MAX_RADAR_TILE_ZOOM);
      const zoomDiff = zoom - radarZoom;
      const scaleFactor = Math.pow(2, zoomDiff);
      const radarTileSpanPx = TILE_SIZE * scaleFactor;
      const radarNumTiles = Math.pow(2, radarZoom);

      const minRx = Math.floor(originX / radarTileSpanPx);
      const maxRx = Math.floor((originX + width) / radarTileSpanPx);
      const minRy = Math.max(0, Math.floor(originY / radarTileSpanPx));
      const maxRy = Math.min(radarNumTiles - 1, Math.floor((originY + height) / radarTileSpanPx));

      ctx.save();
      ctx.globalAlpha = 0.72;
      ctx.imageSmoothingEnabled = true;

      for (let ry = minRy; ry <= maxRy; ry++) {
        for (let rx = minRx; rx <= maxRx; rx++) {
          const wrappedRx = ((rx % radarNumTiles) + radarNumTiles) % radarNumTiles;
          const dx = rx * radarTileSpanPx - originX;
          const dy = ry * radarTileSpanPx - originY;
          const rUrl = getRadarTileUrl(meta.host, activeFrame.path, radarZoom, wrappedRx, ry);
          const rImg = requestTile(rUrl);
          if (rImg) {
            ctx.drawImage(rImg, dx, dy, radarTileSpanPx, radarTileSpanPx);
          }
        }
      }
      ctx.restore();

      // Silently warm adjacent frames for smooth playback
      if (frames.length > 1) {
        const nextFrame = frames[(frameIndex + 1) % frames.length];
        if (nextFrame && nextFrame.path !== activeFrame.path) {
          for (let ry = minRy; ry <= maxRy; ry++) {
            for (let rx = minRx; rx <= maxRx; rx++) {
              const wrappedRx = ((rx % radarNumTiles) + radarNumTiles) % radarNumTiles;
              requestTile(getRadarTileUrl(meta.host, nextFrame.path, radarZoom, wrappedRx, ry));
            }
          }
        }
      }
    }

    // 2b. Dark-mode reference city/border labels above radar for crisp readability
    if (isDark) {
      for (let ty = minTileY; ty <= maxTileY; ty++) {
        for (let tx = minTileX; tx <= maxTileX; tx++) {
          const wrappedX = ((tx % numTiles) + numTiles) % numTiles;
          const dx = Math.floor(tx * TILE_SIZE - originX);
          const dy = Math.floor(ty * TILE_SIZE - originY);
          const refImg = requestTile(getDarkReferenceUrl(zoom, wrappedX, ty));
          if (refImg) {
            ctx.drawImage(refImg, dx, dy, TILE_SIZE + 0.5, TILE_SIZE + 0.5);
          }
        }
      }
    }

    // 3. Active weather location pin
    const locWorld = latLonToWorldPx(latitude, longitude, zoom);
    const pinX = locWorld.x - originX;
    const pinY = locWorld.y - originY;

    if (pinX >= -40 && pinX <= width + 40 && pinY >= -40 && pinY <= height + 40) {
      // Soft emerald halo
      ctx.beginPath();
      ctx.arc(pinX, pinY, 13, 0, Math.PI * 2);
      ctx.fillStyle = 'rgba(16, 185, 129, 0.22)';
      ctx.fill();

      // Crisp border ring
      ctx.beginPath();
      ctx.arc(pinX, pinY, 6.5, 0, Math.PI * 2);
      ctx.fillStyle = isDark ? '#0f172a' : '#ffffff';
      ctx.fill();

      // Emerald center dot
      ctx.beginPath();
      ctx.arc(pinX, pinY, 4.5, 0, Math.PI * 2);
      ctx.fillStyle = isDark ? '#34d399' : '#1e8e5a';
      ctx.fill();

      // Compact city label pill beside pin
      if (locationName) {
        ctx.font = '600 11px Inter, system-ui, -apple-system, sans-serif';
        const textW = ctx.measureText(locationName).width;
        const padX = 7;
        const boxW = textW + padX * 2;
        const boxH = 20;
        const boxX = Math.min(width - boxW - 8, Math.max(8, pinX + 12));
        const boxY = Math.min(height - boxH - 8, Math.max(8, pinY - boxH / 2));

        ctx.beginPath();
        ctx.roundRect(boxX, boxY, boxW, boxH, 6);
        ctx.fillStyle = isDark ? 'rgba(15, 23, 42, 0.86)' : 'rgba(255, 255, 255, 0.92)';
        ctx.fill();
        ctx.strokeStyle = isDark ? 'rgba(148, 163, 184, 0.28)' : 'rgba(15, 23, 42, 0.14)';
        ctx.lineWidth = 1;
        ctx.stroke();

        ctx.fillStyle = isDark ? '#f1f5f9' : '#0f172a';
        ctx.textBaseline = 'middle';
        ctx.fillText(locationName, boxX + padX, boxY + boxH / 2 + 0.5);
      }
    }

    ctx.restore();
  }, [
    activeFrame,
    center.lat,
    center.lon,
    frameIndex,
    frames,
    isDark,
    latitude,
    locationName,
    longitude,
    meta,
    renderTick,
    requestTile,
    zoom,
  ]);

  const handlePointerDown = (e: React.PointerEvent<HTMLDivElement>) => {
    if (e.button !== 0) return;
    e.stopPropagation();
    const cw = latLonToWorldPx(center.lat, center.lon, zoom);
    panStateRef.current = {
      pointerId: e.pointerId,
      startX: e.clientX,
      startY: e.clientY,
      startCenterWx: cw.x,
      startCenterWy: cw.y,
    };
    setIsPanning(true);
    try {
      e.currentTarget.setPointerCapture(e.pointerId);
    } catch {
      // ignore if capture unavailable
    }
  };

  const handlePointerMove = (e: React.PointerEvent<HTMLDivElement>) => {
    const pan = panStateRef.current;
    if (!pan || pan.pointerId !== e.pointerId) return;
    e.stopPropagation();
    const dx = e.clientX - pan.startX;
    const dy = e.clientY - pan.startY;
    const next = worldPxToLatLon(pan.startCenterWx - dx, pan.startCenterWy - dy, zoom);
    setCenter(next);
  };

  const handlePointerUp = (e: React.PointerEvent<HTMLDivElement>) => {
    const pan = panStateRef.current;
    if (!pan || pan.pointerId !== e.pointerId) return;
    panStateRef.current = null;
    setIsPanning(false);
    try {
      e.currentTarget.releasePointerCapture(e.pointerId);
    } catch {
      // ignore
    }
  };

  const mapHeightClass = useMemo(() => {
    if (rowCols === 1) return 'flex-1 min-h-[340px]';
    if (rowCols === 2) return 'flex-1 min-h-[300px]';
    return 'flex-1 min-h-[260px]';
  }, [rowCols]);

  const firstFrameLabel = frames[0] ? formatFrameTime(frames[0].time) : '−2 Std.';
  const lastFrameLabel = frames[frames.length - 1]
    ? formatFrameTime(frames[frames.length - 1].time)
    : 'Aktuell';

  return (
    <div className="flex-1 min-h-0 flex flex-col justify-between gap-3">
      {/* Header Row */}
      <div className="flex items-center justify-between gap-2 flex-wrap">
        <div className="flex items-center gap-2 min-w-0">
          <Radar className="w-3.5 h-3.5 text-emerald-600 dark:text-emerald-400 shrink-0" />
          <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-500 dark:text-slate-400 truncate">
            Niederschlagsradar
          </h3>
          {activeFrame && (
            <span className="font-mono tabular-nums text-[11px] font-medium px-1.5 py-0.5 rounded bg-emerald-600/10 dark:bg-emerald-500/15 text-emerald-700 dark:text-emerald-300 shrink-0">
              {formatFrameTime(activeFrame.time)} ·{' '}
              {formatRelativeAge(activeFrame.time, activeFrame.isNowcast)}
            </span>
          )}
        </div>

        <div className="flex items-center gap-1 shrink-0">
          <div className="flex items-center gap-1" data-no-widget-drag="true">
            <button
              type="button"
              onClick={() => setZoom((z) => Math.max(MIN_ZOOM, z - 1))}
              disabled={zoom <= MIN_ZOOM}
              title="Herauszoomen"
              aria-label="Herauszoomen"
              className="p-1.5 rounded-md border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800/70 text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800 disabled:opacity-40 transition-colors cursor-pointer"
            >
              <Minus className="w-3.5 h-3.5" />
            </button>
            <button
              type="button"
              onClick={() => setZoom((z) => Math.min(MAX_ZOOM, z + 1))}
              disabled={zoom >= MAX_ZOOM}
              title="Hineinzoomen"
              aria-label="Hineinzoomen"
              className="p-1.5 rounded-md border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800/70 text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800 disabled:opacity-40 transition-colors cursor-pointer"
            >
              <Plus className="w-3.5 h-3.5" />
            </button>
            <button
              type="button"
              onClick={() => {
                setCenter({ lat: latitude, lon: longitude });
                setZoom(DEFAULT_ZOOM);
              }}
              title={`Auf ${locationName} zentrieren`}
              aria-label={`Auf ${locationName} zentrieren`}
              className="p-1.5 rounded-md border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800/70 text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors cursor-pointer"
            >
              <Crosshair className="w-3.5 h-3.5" />
            </button>
            <button
              type="button"
              onClick={() => void loadMeta(true)}
              disabled={loading}
              title="Radardaten aktualisieren"
              aria-label="Radardaten aktualisieren"
              className="p-1.5 rounded-md border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800/70 text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800 disabled:opacity-50 transition-colors cursor-pointer"
            >
              {loading ? (
                <Loader2 className="w-3.5 h-3.5 animate-spin" />
              ) : (
                <RefreshCw className="w-3.5 h-3.5" />
              )}
            </button>
          </div>
          {dragHandle}
        </div>
      </div>

      {/* Interactive Radar Map Viewport */}
      <div
        ref={viewportRef}
        data-no-widget-drag="true"
        draggable
        onDragStart={(e) => {
          e.preventDefault();
          e.stopPropagation();
        }}
        onPointerDown={handlePointerDown}
        onPointerMove={handlePointerMove}
        onPointerUp={handlePointerUp}
        onPointerCancel={handlePointerUp}
        onDoubleClick={(e) => {
          e.stopPropagation();
          setZoom((z) => Math.min(MAX_ZOOM, z + 1));
        }}
        className={`relative w-full ${mapHeightClass} rounded-lg overflow-hidden border border-slate-200 dark:border-slate-800 select-none touch-none ${
          isPanning ? 'cursor-grabbing' : 'cursor-grab'
        }`}
      >
        <canvas ref={canvasRef} className="block w-full h-full" />

        {error && (
          <div className="absolute inset-0 flex items-center justify-center bg-slate-900/50 backdrop-blur-[1px] p-4 text-center">
            <div className="rounded-lg bg-white dark:bg-[#111821] border border-slate-200 dark:border-slate-700 px-3.5 py-2.5 text-xs text-slate-700 dark:text-slate-200 shadow-sm space-y-2">
              <p>{error}</p>
              <button
                type="button"
                onClick={() => void loadMeta(true)}
                className="px-2.5 py-1 rounded bg-emerald-600 text-white text-xs font-medium hover:bg-emerald-700 cursor-pointer"
              >
                Erneut laden
              </button>
            </div>
          </div>
        )}

        {/* Attribution */}
        <div className="pointer-events-none absolute bottom-1.5 right-2 rounded px-1.5 py-0.5 text-[10px] bg-white/80 dark:bg-slate-950/75 text-slate-600 dark:text-slate-400">
          {isDark ? '© Esri · RainViewer' : '© OpenStreetMap · RainViewer'}
        </div>
      </div>

      {/* Timeline Playback + Rain Intensity Legend */}
      <div
        data-no-widget-drag="true"
        draggable
        onDragStart={(e) => {
          e.preventDefault();
          e.stopPropagation();
        }}
        className="flex flex-col gap-2.5"
      >
        <div className="flex items-center gap-3">
          <button
            type="button"
            disabled={frames.length <= 1}
            onClick={() => setIsPlaying((p) => !p)}
            className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs font-medium bg-emerald-600 hover:bg-emerald-700 text-white disabled:opacity-40 transition-colors shrink-0 cursor-pointer"
          >
            {isPlaying ? <Pause className="w-3.5 h-3.5" /> : <Play className="w-3.5 h-3.5" />}
            <span>{isPlaying ? 'Pause' : 'Abspielen'}</span>
          </button>

          <div className="flex-1 flex flex-col gap-0.5 min-w-0">
            <input
              type="range"
              min={0}
              max={Math.max(0, frames.length - 1)}
              value={Math.min(frameIndex, Math.max(0, frames.length - 1))}
              disabled={frames.length <= 1}
              onChange={(e) => {
                setIsPlaying(false);
                setFrameIndex(Number(e.target.value));
              }}
              aria-label="Radar-Zeitpunkt wählen"
              className="w-full h-1.5 accent-emerald-600 cursor-pointer"
            />
            <div className="flex items-center justify-between text-[10px] font-mono tabular-nums text-slate-500 dark:text-slate-400">
              <span>{firstFrameLabel}</span>
              <span>{lastFrameLabel}</span>
            </div>
          </div>
        </div>

        {/* Intensity Scale Legend */}
        <div className="flex items-center justify-between gap-3 flex-wrap text-[10px] text-slate-500 dark:text-slate-400">
          <div className="flex items-center gap-2 min-w-0">
            <span className="shrink-0 font-medium">Niederschlag:</span>
            <span>Leicht</span>
            <span
              aria-hidden="true"
              className="inline-block w-28 sm:w-36 h-2 rounded-full"
              style={{
                background:
                  'linear-gradient(90deg, #7dd3fc 0%, #0ea5e9 25%, #2563eb 48%, #facc15 68%, #f97316 84%, #dc2626 94%, #9333ea 100%)',
              }}
            />
            <span>Stark / Hagel</span>
          </div>
          <span className="text-[10px] text-slate-400 dark:text-slate-500">
            Karte ziehen zum Verschieben · Doppelklick zum Zoomen
          </span>
        </div>
      </div>
    </div>
  );
};
