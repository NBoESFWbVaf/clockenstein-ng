import React from 'react';
import {
  Cloud,
  CloudDrizzle,
  CloudFog,
  CloudLightning,
  CloudMoon,
  CloudRain,
  CloudRainWind,
  CloudSnow,
  CloudSun,
  Moon,
  Snowflake,
  Sun,
} from 'lucide-react';
import type { WeatherIconKey } from '../utils/weatherService';

interface WeatherIconProps {
  iconKey: WeatherIconKey;
  className?: string;
}

export const WeatherIcon: React.FC<WeatherIconProps> = ({ iconKey, className = 'w-5 h-5' }) => {
  switch (iconKey) {
    case 'sun':
      return <Sun className={`${className} text-amber-500 dark:text-amber-400`} />;
    case 'moon':
      return <Moon className={`${className} text-slate-500 dark:text-slate-300`} />;
    case 'partly_cloudy_day':
      return <CloudSun className={`${className} text-amber-500 dark:text-amber-400`} />;
    case 'partly_cloudy_night':
      return <CloudMoon className={`${className} text-slate-500 dark:text-slate-300`} />;
    case 'cloud':
      return <Cloud className={`${className} text-slate-500 dark:text-slate-400`} />;
    case 'fog':
      return <CloudFog className={`${className} text-slate-400 dark:text-slate-400`} />;
    case 'drizzle':
      return <CloudDrizzle className={`${className} text-sky-600 dark:text-sky-400`} />;
    case 'rain':
      return <CloudRain className={`${className} text-sky-600 dark:text-sky-400`} />;
    case 'heavy_rain':
      return <CloudRainWind className={`${className} text-sky-700 dark:text-sky-400`} />;
    case 'sleet':
      return <CloudSnow className={`${className} text-sky-600 dark:text-sky-300`} />;
    case 'snow':
      return <Snowflake className={`${className} text-sky-500 dark:text-sky-300`} />;
    case 'thunder':
      return <CloudLightning className={`${className} text-amber-600 dark:text-amber-400`} />;
  }
};

interface MoonPhaseIconProps {
  phase: number;
  illumination: number;
  southernHemisphere?: boolean;
  className?: string;
}

export const MoonPhaseIcon: React.FC<MoonPhaseIconProps> = ({
  phase,
  illumination,
  southernHemisphere = false,
  className = 'w-9 h-9',
}) => {
  const r = 14;
  const cx = 18;
  const cy = 18;
  const topY = cy - r;
  const botY = cy + r;
  const rx = Math.max(0.01, Math.abs(Math.cos(2 * Math.PI * phase)) * r);
  const isWaxing = phase < 0.5;
  const isGibbous = phase >= 0.25 && phase < 0.75;
  const litOnRight = southernHemisphere ? !isWaxing : isWaxing;

  let litPath: string | null = null;
  if (illumination > 1 && illumination < 99) {
    if (litOnRight) {
      const termSweep = isGibbous ? 1 : 0;
      litPath = `M ${cx} ${topY} A ${r} ${r} 0 0 1 ${cx} ${botY} A ${rx.toFixed(2)} ${r} 0 0 ${termSweep} ${cx} ${topY} Z`;
    } else {
      const termSweep = isGibbous ? 0 : 1;
      litPath = `M ${cx} ${topY} A ${r} ${r} 0 0 0 ${cx} ${botY} A ${rx.toFixed(2)} ${r} 0 0 ${termSweep} ${cx} ${topY} Z`;
    }
  }

  return (
    <svg
      viewBox="0 0 36 36"
      className={className}
      aria-hidden="true"
    >
      {/* Shadowed moon disc */}
      <circle
        cx={cx}
        cy={cy}
        r={r}
        className="fill-slate-800 dark:fill-slate-900 stroke-slate-400/70 dark:stroke-slate-600"
        strokeWidth="1.25"
      />
      {/* Illuminated portion */}
      {illumination >= 99 ? (
        <circle cx={cx} cy={cy} r={r - 0.5} fill="#FDE68A" />
      ) : litPath ? (
        <path d={litPath} fill="#FDE68A" />
      ) : null}
      {/* Subtle outer rim */}
      <circle
        cx={cx}
        cy={cy}
        r={r}
        fill="none"
        className="stroke-slate-400/60 dark:stroke-slate-500/70"
        strokeWidth="1.1"
      />
    </svg>
  );
};
