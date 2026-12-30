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
