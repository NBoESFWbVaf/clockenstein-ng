import type {
  WeatherAirQuality,
  WeatherAlert,
  WeatherAlertSeverity,
  WeatherCurrent,
  WeatherDailyForecast,
  WeatherHourlyPoint,
  WeatherLocation,
  WeatherPollenItem,
  WeatherSnapshot,
  WeatherUnit,
} from '../types/clockenstein';

export type WeatherIconKey =
  | 'sun'
  | 'moon'
  | 'partly_cloudy_day'
  | 'partly_cloudy_night'
  | 'cloud'
  | 'fog'
  | 'drizzle'
  | 'rain'
  | 'heavy_rain'
  | 'sleet'
  | 'snow'
  | 'thunder';

export interface WeatherGeocodingResult {
  id: string;
  name: string;
  admin1?: string;
  country: string;
  countryCode?: string;
  latitude: number;
  longitude: number;
  timeZone?: string;
}

export function getWmoWeatherMeta(
  code: number,
  isDay = true
): { label: string; iconKey: WeatherIconKey } {
  switch (code) {
    case 0:
      return { label: isDay ? 'Klarer Himmel' : 'Klare Nacht', iconKey: isDay ? 'sun' : 'moon' };
    case 1:
      return {
        label: 'Überwiegend klar',
        iconKey: isDay ? 'partly_cloudy_day' : 'partly_cloudy_night',
      };
    case 2:
      return {
        label: 'Teilweise bewölkt',
        iconKey: isDay ? 'partly_cloudy_day' : 'partly_cloudy_night',
      };
    case 3:
      return { label: 'Bedeckt', iconKey: 'cloud' };
    case 45:
      return { label: 'Nebel', iconKey: 'fog' };
    case 48:
      return { label: 'Reifnebel', iconKey: 'fog' };
    case 51:
      return { label: 'Leichter Nieselregen', iconKey: 'drizzle' };
    case 53:
      return { label: 'Mäßiger Nieselregen', iconKey: 'drizzle' };
    case 55:
      return { label: 'Starker Nieselregen', iconKey: 'drizzle' };
    case 56:
    case 57:
      return { label: 'Gefrierender Nieselregen', iconKey: 'sleet' };
    case 61:
      return { label: 'Leichter Regen', iconKey: 'rain' };
    case 63:
      return { label: 'Mäßiger Regen', iconKey: 'rain' };
    case 65:
      return { label: 'Starker Regen', iconKey: 'heavy_rain' };
    case 66:
    case 67:
      return { label: 'Gefrierender Regen', iconKey: 'sleet' };
    case 71:
      return { label: 'Leichter Schneefall', iconKey: 'snow' };
    case 73:
      return { label: 'Mäßiger Schneefall', iconKey: 'snow' };
    case 75:
      return { label: 'Starker Schneefall', iconKey: 'snow' };
    case 77:
      return { label: 'Schneegriesel', iconKey: 'snow' };
    case 80:
      return { label: 'Leichte Regenschauer', iconKey: 'rain' };
    case 81:
      return { label: 'Mäßige Regenschauer', iconKey: 'rain' };
    case 82:
      return { label: 'Starke Regenschauer', iconKey: 'heavy_rain' };
    case 85:
    case 86:
      return { label: 'Schneeschauer', iconKey: 'snow' };
    case 95:
      return { label: 'Gewitter', iconKey: 'thunder' };
    case 96:
    case 99:
      return { label: 'Gewitter mit Hagel', iconKey: 'thunder' };
    default:
      return { label: 'Wechselhaft', iconKey: 'cloud' };
  }
}

export function convertTemp(tempC: number, unit: WeatherUnit): number {
  return unit === 'fahrenheit' ? (tempC * 9) / 5 + 32 : tempC;
}

export function formatTemp(tempC: number, unit: WeatherUnit, withUnit = true): string {
  const val = Math.round(convertTemp(tempC, unit));
  return withUnit ? `${val}°${unit === 'fahrenheit' ? 'F' : 'C'}` : `${val}°`;
}

export function formatWindDirection(degrees: number): string {
  const dirs = ['N', 'NO', 'O', 'SO', 'S', 'SW', 'W', 'NW'];
  const idx = Math.round((((degrees % 360) + 360) % 360) / 45) % 8;
  return dirs[idx];
}

export function getUvRiskMeta(uv: number): {
  label: string;
  advice: string;
  tone: 'emerald' | 'amber' | 'orange' | 'rose';
} {
  if (uv < 3) {
    return {
      label: 'Niedrig',
      advice: 'Kein besonderer Sonnenschutz erforderlich.',
      tone: 'emerald',
    };
  }
  if (uv < 6) {
    return {
      label: 'Mäßig',
      advice: 'Mittags Schatten suchen, Sonnenbrille und Sonnenschutz empfohlen.',
      tone: 'amber',
    };
  }
  if (uv < 8) {
    return {
      label: 'Hoch',
      advice: 'Schutz erforderlich: LSF 30+, Kopfbedeckung und Schatten zwischen 11–15 Uhr.',
      tone: 'orange',
    };
  }
  return {
    label: uv >= 11 ? 'Extrem' : 'Sehr hoch',
    advice: 'Direkte Sonne meiden; hoher Lichtschutz und schützende Kleidung nötig.',
    tone: 'rose',
  };
}

export function getEaqiMeta(eaqi: number | null): {
  label: string;
  description: string;
  tone: 'emerald' | 'amber' | 'orange' | 'rose' | 'slate';
} {
  if (eaqi === null || Number.isNaN(eaqi)) {
    return {
      label: 'Keine Daten',
      description: 'Für diesen Standort liegen aktuell keine EAQI-Werte vor.',
      tone: 'slate',
    };
  }
  if (eaqi <= 20) {
    return {
      label: 'Sehr gut',
      description: 'Ideale Luftqualität für alle Aktivitäten im Freien.',
      tone: 'emerald',
    };
  }
  if (eaqi <= 40) {
    return {
      label: 'Gut',
      description: 'Geringe Belastung, gute Bedingungen für Outdoor-Aktivitäten.',
      tone: 'emerald',
    };
  }
  if (eaqi <= 60) {
    return {
      label: 'Mäßig',
      description: 'Für die meisten unbedenklich; empfindliche Personen ggf. leicht belastet.',
      tone: 'amber',
    };
  }
  if (eaqi <= 80) {
    return {
      label: 'Schlecht',
      description: 'Intensive Belastungen im Freien bei Empfindlichkeit reduzieren.',
      tone: 'orange',
    };
  }
  return {
    label: eaqi > 100 ? 'Extrem schlecht' : 'Sehr schlecht',
    description: 'Hohe Schadstoffbelastung – Aufenthalte im Freien möglichst einschränken.',
    tone: 'rose',
  };
}

export function getPollenLevelMeta(value: number | null): {
  label: string;
  tone: 'slate' | 'emerald' | 'amber' | 'rose';
} {
  if (value === null || Number.isNaN(value) || value < 1) {
    return { label: 'Keine', tone: 'slate' };
  }
  if (value < 15) {
    return { label: 'Gering', tone: 'emerald' };
  }
  if (value < 60) {
    return { label: 'Mäßig', tone: 'amber' };
  }
  return { label: 'Hoch', tone: 'rose' };
}

export const ALERT_SEVERITY_RANK: Record<WeatherAlertSeverity, number> = {
  minor: 1,
  moderate: 2,
  severe: 3,
  extreme: 4,
};

export function getAlertSeverityMeta(severity: WeatherAlertSeverity): {
  label: string;
  tone: 'amber' | 'orange' | 'rose';
} {
  switch (severity) {
    case 'minor':
      return { label: 'Wetterwarnung', tone: 'amber' };
    case 'moderate':
      return { label: 'Markantes Wetter', tone: 'orange' };
    case 'severe':
      return { label: 'Unwetter', tone: 'rose' };
    case 'extreme':
      return { label: 'Extremes Unwetter', tone: 'rose' };
  }
}

export function alertMeetsMinSeverity(
  severity: WeatherAlertSeverity,
  minSeverity: WeatherAlertSeverity
): boolean {
  return ALERT_SEVERITY_RANK[severity] >= ALERT_SEVERITY_RANK[minSeverity];
}

export interface MoonPhaseInfo {
  phase: number; // 0 = Neumond, 0.25 = Erstes Viertel, 0.5 = Vollmond, 0.75 = Letztes Viertel
  ageDays: number;
  illumination: number; // 0..100
  label: string;
  nextMilestone: string;
  southernHemisphere: boolean;
  hemisphereLabel: 'Nordhalbkugel' | 'Südhalbkugel';
}

const SYNODIC_MONTH_DAYS = 29.530588853;
const NEW_MOON_EPOCH_MS = Date.UTC(2000, 0, 6, 18, 14, 0);

export function getMoonPhaseInfo(
  dateIso?: string,
  options?: { latitude?: number; utcOffsetSeconds?: number; isToday?: boolean }
): MoonPhaseInfo {
  const isToday = options?.isToday ?? true;
  const utcOffsetSec = options?.utcOffsetSeconds ?? 0;
  let targetMs: number;
  if (isToday) {
    targetMs = Date.now();
  } else if (dateIso && /^\d{4}-\d{2}-\d{2}$/.test(dateIso)) {
    const [y, m, d] = dateIso.split('-').map(Number);
    targetMs = Date.UTC(y, m - 1, d, 12, 0, 0) - utcOffsetSec * 1000;
  } else {
    targetMs = Date.now();
  }

  const daysSinceNew = (targetMs - NEW_MOON_EPOCH_MS) / 86_400_000;
  const ageDays =
    ((daysSinceNew % SYNODIC_MONTH_DAYS) + SYNODIC_MONTH_DAYS) % SYNODIC_MONTH_DAYS;
  const phase = ageDays / SYNODIC_MONTH_DAYS;
  const illumination = Math.round(((1 - Math.cos(2 * Math.PI * phase)) / 2) * 100);

  let label: string;
  if (phase < 0.035 || phase >= 0.965) {
    label = 'Neumond';
  } else if (phase < 0.215) {
    label = 'Zunehmende Sichel';
  } else if (phase < 0.285) {
    label = 'Erstes Viertel';
  } else if (phase < 0.465) {
    label = 'Zunehmender Mond';
  } else if (phase < 0.535) {
    label = 'Vollmond';
  } else if (phase < 0.715) {
    label = 'Abnehmender Mond';
  } else if (phase < 0.785) {
    label = 'Letztes Viertel';
  } else {
    label = 'Abnehmende Sichel';
  }

  const daysToFull = Math.max(
    1,
    Math.round((((0.5 - phase + 1) % 1) * SYNODIC_MONTH_DAYS))
  );
  const daysToNew = Math.max(
    1,
    Math.round((((1 - phase) % 1) * SYNODIC_MONTH_DAYS))
  );

  let nextMilestone: string;
  if (phase >= 0.465 && phase <= 0.535) {
    nextMilestone = 'Heute Vollmond';
  } else if (phase < 0.035 || phase >= 0.965) {
    nextMilestone = 'Heute Neumond';
  } else if (daysToFull <= daysToNew) {
    nextMilestone = `Vollmond in ${daysToFull} ${daysToFull === 1 ? 'Tag' : 'Tagen'}`;
  } else {
    nextMilestone = `Neumond in ${daysToNew} ${daysToNew === 1 ? 'Tag' : 'Tagen'}`;
  }

  const southernHemisphere =
    typeof options?.latitude === 'number' && options.latitude < 0;
  const hemisphereLabel = southernHemisphere ? 'Südhalbkugel' : 'Nordhalbkugel';

  return {
    phase,
    ageDays,
    illumination,
    label,
    nextMilestone,
    southernHemisphere,
    hemisphereLabel,
  };
}

function normalizeBrightSkySeverity(raw: string | undefined): WeatherAlertSeverity {
  const s = String(raw || '').toLowerCase();
  if (s === 'extreme') return 'extreme';
  if (s === 'severe') return 'severe';
  if (s === 'moderate') return 'moderate';
  return 'minor';
}

function deriveWmoFallbackAlerts(
  location: WeatherLocation,
  daily: WeatherDailyForecast[],
  hourly: WeatherHourlyPoint[]
): WeatherAlert[] {
  const alerts: WeatherAlert[] = [];
  const todayAndTomorrow = daily.slice(0, 2);

  for (const day of todayAndTomorrow) {
    const dayHours = hourly.filter((h) => h.time.startsWith(day.date));
    const maxGust = Math.max(day.windGustsMax, ...dayHours.map((h) => h.windGusts));
    const hasSevereThunder = dayHours.some((h) => h.weatherCode === 96 || h.weatherCode === 99);
    const hasThunder = dayHours.some((h) => h.weatherCode === 95);
    const hasFreezingRain = dayHours.some((h) => h.weatherCode === 66 || h.weatherCode === 67);
    const hasHeavySnow = dayHours.some((h) => h.weatherCode === 75);

    if (hasSevereThunder) {
      alerts.push({
        id: `wmo_${location.id}_${day.date}_hail`,
        severity: 'severe',
        event: 'Schweres Gewitter mit Hagel',
        headline: `Unwetterhinweis: Gewitter mit Hagel (${location.name})`,
        description: `Laut DWD-ICON-Prognose sind am ${day.date} kräftige Gewitter mit Hagel möglich.`,
        instruction: 'Aufenthalt im Freien vermeiden und lose Gegenstände sichern.',
        onset: `${day.date}T00:00`,
        expires: `${day.date}T23:59`,
        source: 'open_meteo_wmo',
      });
    } else if (hasThunder) {
      alerts.push({
        id: `wmo_${location.id}_${day.date}_thunder`,
        severity: 'moderate',
        event: 'Gewitter',
        headline: `Wetterhinweis: Gewitter möglich (${location.name})`,
        description: `Für ${day.date} werden Gewitter und örtlicher Starkregen erwartet.`,
        onset: `${day.date}T00:00`,
        expires: `${day.date}T23:59`,
        source: 'open_meteo_wmo',
      });
    }

    if (hasFreezingRain) {
      alerts.push({
        id: `wmo_${location.id}_${day.date}_ice`,
        severity: 'severe',
        event: 'Gefrierender Regen / Glatteis',
        headline: `Glatteiswarnung: Gefrierender Regen (${location.name})`,
        description: `Am ${day.date} besteht erhöhte Glatteisgefahr durch gefrierenden Regen.`,
        instruction: 'Vermeiden Sie unnötige Fahrten und passen Sie Ihre Geschwindigkeit an.',
        onset: `${day.date}T00:00`,
        expires: `${day.date}T23:59`,
        source: 'open_meteo_wmo',
      });
    }

    if (hasHeavySnow) {
      alerts.push({
        id: `wmo_${location.id}_${day.date}_snow`,
        severity: 'moderate',
        event: 'Starker Schneefall',
        headline: `Warnung vor starkem Schneefall (${location.name})`,
        description: `Für ${day.date} ist starker Schneefall mit möglichen Verkehrsbehinderungen gemeldet.`,
        onset: `${day.date}T00:00`,
        expires: `${day.date}T23:59`,
        source: 'open_meteo_wmo',
      });
    }

    if (maxGust >= 75) {
      alerts.push({
        id: `wmo_${location.id}_${day.date}_storm`,
        severity: maxGust >= 95 ? 'severe' : 'moderate',
        event: maxGust >= 95 ? 'Schwere Sturmböen' : 'Sturmböen',
        headline: `Windwarnung bis ${Math.round(maxGust)} km/h (${location.name})`,
        description: `Am ${day.date} werden Windböen bis ${Math.round(maxGust)} km/h prognostiziert.`,
        instruction: 'Lose Gegenstände im Freien sichern und Waldgebiete meiden.',
        onset: `${day.date}T00:00`,
        expires: `${day.date}T23:59`,
        source: 'open_meteo_wmo',
      });
    }
  }

  return alerts;
}

export async function searchWeatherLocations(
  query: string,
  signal?: AbortSignal
): Promise<WeatherGeocodingResult[]> {
  const cleaned = query.trim();
  if (cleaned.length < 2) return [];
  const url =
    `https://geocoding-api.open-meteo.com/v1/search` +
    `?name=${encodeURIComponent(cleaned)}&count=6&language=de&format=json`;
  const resp = await fetch(url, { signal });
  if (!resp.ok) {
    throw new Error(`Ortssuche fehlgeschlagen (HTTP ${resp.status})`);
  }
  const data = await resp.json();
  const list = Array.isArray(data?.results) ? data.results : [];
  return list.map((item: Record<string, unknown>) => ({
    id: `wloc_${item.id ?? `${item.latitude}_${item.longitude}`}`,
    name: String(item.name ?? ''),
    admin1: item.admin1 ? String(item.admin1) : undefined,
    country: String(item.country ?? item.country_code ?? ''),
    countryCode: item.country_code ? String(item.country_code) : undefined,
    latitude: Number(item.latitude),
    longitude: Number(item.longitude),
    timeZone: item.timezone ? String(item.timezone) : undefined,
  }));
}

async function fetchForecastPayload(
  lat: number,
  lon: number,
  signal?: AbortSignal
): Promise<{ data: Record<string, unknown>; modelLabel: string }> {
  const baseParams =
    `latitude=${lat.toFixed(4)}&longitude=${lon.toFixed(4)}` +
    `&timezone=auto&forecast_days=7` +
    `&current=temperature_2m,relative_humidity_2m,apparent_temperature,is_day,precipitation,weather_code,cloud_cover,surface_pressure,wind_speed_10m,wind_direction_10m,wind_gusts_10m` +
    `&hourly=temperature_2m,apparent_temperature,precipitation_probability,precipitation,weather_code,wind_speed_10m,wind_gusts_10m,uv_index,is_day` +
    `&daily=weather_code,temperature_2m_max,temperature_2m_min,sunrise,sunset,uv_index_max,precipitation_sum,precipitation_probability_max,wind_speed_10m_max,wind_gusts_10m_max`;

  // Open-Meteo best_match automatically selects DWD ICON in Germany/Europe while providing
  // complete global uv_index and uv_index_max values (icon_seamless omits UV fields).
  const resp = await fetch(`https://api.open-meteo.com/v1/forecast?${baseParams}`, {
    signal,
  });
  if (!resp.ok) {
    throw new Error(`Wetterabruf fehlgeschlagen (HTTP ${resp.status})`);
  }
  const json = (await resp.json()) as Record<string, unknown>;
  return { data: json, modelLabel: 'Open-Meteo (best_match)' };
}

async function fetchAirQualityPayload(
  lat: number,
  lon: number,
  signal?: AbortSignal
): Promise<WeatherAirQuality | null> {
  const url =
    `https://air-quality-api.open-meteo.com/v1/air-quality` +
    `?latitude=${lat.toFixed(4)}&longitude=${lon.toFixed(4)}&timezone=auto` +
    `&current=european_aqi,pm10,pm2_5,nitrogen_dioxide,ozone,uv_index,alder_pollen,birch_pollen,grass_pollen,mugwort_pollen,olive_pollen,ragweed_pollen`;
  const resp = await fetch(url, { signal });
  if (!resp.ok) return null;
  const json = await resp.json();
  const cur = json?.current;
  if (!cur || typeof cur !== 'object') return null;

  const numOrNull = (v: unknown): number | null =>
    typeof v === 'number' && Number.isFinite(v) ? v : null;

  const pollen: WeatherPollenItem[] = [
    { key: 'alder', label: 'Erle', value: numOrNull(cur.alder_pollen) },
    { key: 'birch', label: 'Birke', value: numOrNull(cur.birch_pollen) },
    { key: 'grass', label: 'Gräser', value: numOrNull(cur.grass_pollen) },
    { key: 'mugwort', label: 'Beifuß', value: numOrNull(cur.mugwort_pollen) },
    { key: 'olive', label: 'Olive', value: numOrNull(cur.olive_pollen) },
    { key: 'ragweed', label: 'Ambrosia', value: numOrNull(cur.ragweed_pollen) },
  ];

  return {
    europeanAqi: numOrNull(cur.european_aqi),
    pm25: numOrNull(cur.pm2_5),
    pm10: numOrNull(cur.pm10),
    ozone: numOrNull(cur.ozone),
    nitrogenDioxide: numOrNull(cur.nitrogen_dioxide),
    uvIndex: numOrNull(cur.uv_index),
    pollen,
  };
}

async function fetchBrightSkyAlerts(
  lat: number,
  lon: number,
  signal?: AbortSignal
): Promise<WeatherAlert[]> {
  const url = `https://api.brightsky.dev/alerts?lat=${lat.toFixed(4)}&lon=${lon.toFixed(4)}`;
  const resp = await fetch(url, { signal });
  if (!resp.ok) return [];
  const json = await resp.json();
  const rawAlerts = Array.isArray(json?.alerts) ? json.alerts : [];
  const nowMs = Date.now();

  const parsed: WeatherAlert[] = [];
  for (const raw of rawAlerts) {
    if (!raw || typeof raw !== 'object') continue;
    const expires = raw.expires ? String(raw.expires) : undefined;
    if (expires) {
      const expMs = Date.parse(expires);
      if (!Number.isNaN(expMs) && expMs < nowMs) continue;
    }
    const id = String(raw.alert_id || raw.id || `${raw.event_de}_${raw.onset}`);
    parsed.push({
      id,
      severity: normalizeBrightSkySeverity(raw.severity),
      event: String(raw.event_de || raw.event_en || 'Wetterwarnung'),
      headline: String(raw.headline_de || raw.headline_en || raw.event_de || 'Amtliche Wetterwarnung'),
      description: String(raw.description_de || raw.description_en || ''),
      instruction: raw.instruction_de || raw.instruction_en
        ? String(raw.instruction_de || raw.instruction_en)
        : undefined,
      onset: raw.onset ? String(raw.onset) : undefined,
      expires,
      source: 'dwd_brightsky',
    });
  }

  return parsed.sort(
    (a, b) => ALERT_SEVERITY_RANK[b.severity] - ALERT_SEVERITY_RANK[a.severity]
  );
}

export async function fetchWeatherSnapshot(
  location: WeatherLocation,
  signal?: AbortSignal
): Promise<WeatherSnapshot> {
  const [forecastRes, airRes, alertsRes] = await Promise.allSettled([
    fetchForecastPayload(location.latitude, location.longitude, signal),
    fetchAirQualityPayload(location.latitude, location.longitude, signal),
    fetchBrightSkyAlerts(location.latitude, location.longitude, signal),
  ]);

  if (forecastRes.status === 'rejected') {
    throw forecastRes.reason instanceof Error
      ? forecastRes.reason
      : new Error('Wetterdaten konnten nicht geladen werden.');
  }

  const { data, modelLabel } = forecastRes.value;
  const cur = (data.current ?? {}) as Record<string, unknown>;
  const hourlyRaw = (data.hourly ?? {}) as Record<string, unknown[]>;
  const dailyRaw = (data.daily ?? {}) as Record<string, unknown[]>;

  const current: WeatherCurrent = {
    time: String(cur.time ?? new Date().toISOString()),
    temperature: Number(cur.temperature_2m ?? 0),
    apparentTemperature: Number(cur.apparent_temperature ?? cur.temperature_2m ?? 0),
    humidity: Number(cur.relative_humidity_2m ?? 0),
    pressure: Number(cur.surface_pressure ?? 1013),
    cloudCover: Number(cur.cloud_cover ?? 0),
    precipitation: Number(cur.precipitation ?? 0),
    weatherCode: Number(cur.weather_code ?? 0),
    isDay: Number(cur.is_day ?? 1) === 1,
    windSpeed: Number(cur.wind_speed_10m ?? 0),
    windGusts: Number(cur.wind_gusts_10m ?? cur.wind_speed_10m ?? 0),
    windDirection: Number(cur.wind_direction_10m ?? 0),
  };

  const hourlyTimes = Array.isArray(hourlyRaw.time) ? hourlyRaw.time : [];
  const hourly: WeatherHourlyPoint[] = hourlyTimes.map((t, i) => ({
    time: String(t),
    temperature: Number(hourlyRaw.temperature_2m?.[i] ?? 0),
    apparentTemperature: Number(hourlyRaw.apparent_temperature?.[i] ?? hourlyRaw.temperature_2m?.[i] ?? 0),
    precipitationProbability: Number(hourlyRaw.precipitation_probability?.[i] ?? 0),
    precipitation: Number(hourlyRaw.precipitation?.[i] ?? 0),
    weatherCode: Number(hourlyRaw.weather_code?.[i] ?? 0),
    windSpeed: Number(hourlyRaw.wind_speed_10m?.[i] ?? 0),
    windGusts: Number(hourlyRaw.wind_gusts_10m?.[i] ?? hourlyRaw.wind_speed_10m?.[i] ?? 0),
    uvIndex: Number(hourlyRaw.uv_index?.[i] ?? 0),
    isDay: Number(hourlyRaw.is_day?.[i] ?? 1) === 1,
  }));

  const dailyTimes = Array.isArray(dailyRaw.time) ? dailyRaw.time : [];
  const daily: WeatherDailyForecast[] = dailyTimes.map((d, i) => ({
    date: String(d),
    weatherCode: Number(dailyRaw.weather_code?.[i] ?? 0),
    tempMax: Number(dailyRaw.temperature_2m_max?.[i] ?? 0),
    tempMin: Number(dailyRaw.temperature_2m_min?.[i] ?? 0),
    sunrise: String(dailyRaw.sunrise?.[i] ?? ''),
    sunset: String(dailyRaw.sunset?.[i] ?? ''),
    uvIndexMax: Number(dailyRaw.uv_index_max?.[i] ?? 0),
    precipitationSum: Number(dailyRaw.precipitation_sum?.[i] ?? 0),
    precipitationProbabilityMax: Number(dailyRaw.precipitation_probability_max?.[i] ?? 0),
    windSpeedMax: Number(dailyRaw.wind_speed_10m_max?.[i] ?? 0),
    windGustsMax: Number(dailyRaw.wind_gusts_10m_max?.[i] ?? dailyRaw.wind_speed_10m_max?.[i] ?? 0),
  }));

  const airQuality = airRes.status === 'fulfilled' ? airRes.value : null;
  let alerts = alertsRes.status === 'fulfilled' ? alertsRes.value : [];
  if (alerts.length === 0) {
    alerts = deriveWmoFallbackAlerts(location, daily, hourly);
  }

  return {
    schemaVersion: 2,
    locationId: location.id,
    fetchedAt: new Date().toISOString(),
    timeZone: String(data.timezone ?? location.timeZone ?? 'Europe/Berlin'),
    utcOffsetSeconds:
      typeof data.utc_offset_seconds === 'number' ? data.utc_offset_seconds : undefined,
    modelLabel,
    current,
    hourly,
    daily,
    airQuality,
    alerts,
  };
}
