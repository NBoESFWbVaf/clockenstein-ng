/**
 * Domain types for the Linux Mint Nextcloud Deck Kanban Applet workbench.
 */

export type LanguageCode = 'de' | 'en';
export type ThemeMode = 'light' | 'dark';
export type AppView = 'board' | 'plugins' | 'source' | 'docs';
export type GoaConnectionState = 'connected' | 'syncing' | 'offline_cache' | 'unconfigured';

export interface DeckLabel {
  id: number;
  title: string;
  color: string;
}

export interface DeckCard {
  id: number;
  title: string;
  description: string;
  stackId: number;
  order: number;
  startdate?: string | null;
  duedate: string | null;
  labels: DeckLabel[];
  assignee: string;
  archived: boolean;
  lastModified: string;
  etag: string;
}

export interface DeckStack {
  id: number;
  title: string;
  order: number;
  wipLimit?: number;
}

export interface DeckBoard {
  id: number;
  title: string;
  color: string;
  owner: string;
  archived?: boolean;
  stacks: DeckStack[];
  cards: DeckCard[];
  labels: DeckLabel[];
}

export interface GoaAccountInfo {
  id: string;
  providerName: string;
  presentationIdentity: string;
  baseUrl: string;
  deckApiVersion: string;
  lastSyncIso: string;
  etagHits: number;
}

export interface AppletPlugin {
  id: string;
  name: string;
  version: string;
  author: string;
  enabled: boolean;
  hooks: string[];
  sourcePath: string;
  summaryDe: string;
  summaryEn: string;
  config?: {
    wipLimit?: number;
    notifyHoursBefore?: number;
    enableCodeBlocks?: boolean;
  };
}

export type SourceCategory = 'cinnamon' | 'core' | 'ui' | 'plugins' | 'i18n' | 'packaging';

export interface AppletSourceFile {
  path: string;
  language: 'python' | 'javascript' | 'json' | 'bash' | 'markdown' | 'po' | 'toml';
  category: SourceCategory;
  description: string;
  executable?: boolean;
  content: string;
}
