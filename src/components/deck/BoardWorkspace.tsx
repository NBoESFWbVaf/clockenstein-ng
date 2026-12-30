import React, { useEffect, useMemo, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import {
  AlertTriangle,
  Archive,
  Calendar,
  Check,
  ChevronDown,
  ChevronRight,
  CloudOff,
  Columns3,
  LayoutGrid,
  Moon,
  MoreVertical,
  PanelBottom,
  PanelLeftClose,
  PanelLeftOpen,
  PanelRightClose,
  PanelRightOpen,
  Pencil,
  Plus,
  RefreshCw,
  Search,
  Settings2,
  Sun,
  Trash2,
  User,
  X,
} from 'lucide-react';
import type { TranslationCatalog } from '../../i18n/deckTranslations';
import { APP_VERSION } from '../../version';
import type {
  AppletPlugin,
  DeckBoard,
  DeckCard,
  GoaAccountInfo,
  GoaConnectionState,
  LanguageCode,
  ThemeMode,
} from '../../types/deck';
import { PangoMarkdownPreview } from '../../utils/pangoMarkdown';

interface BoardWorkspaceProps {
  boards: DeckBoard[];
  activeBoardId: number;
  onSelectBoard: (boardId: number) => void;
  goaAccount: GoaAccountInfo;
  connectionState: GoaConnectionState;
  onChangeConnectionState: (state: GoaConnectionState) => void;
  theme: ThemeMode;
  onToggleTheme: (next: ThemeMode) => void;
  language: LanguageCode;
  onChangeLanguage: (lang: LanguageCode) => void;
  plugins: AppletPlugin[];
  onOpenPluginsView: () => void;
  onSyncNow: () => void;
  onMoveCard: (
    cardId: number,
    targetStackId: number,
    targetOrder?: number,
    targetClarify?: boolean
  ) => void;
  onMoveCardToBoard: (cardId: number, targetBoardId: number, targetStackId?: number) => void;
  onOpenCreateCard: (stackId: number) => void;
  onOpenEditCard: (card: DeckCard) => void;
  onOpenCreateBoard: () => void;
  onOpenEditBoard: (board: DeckBoard) => void;
  onMoveBoard: (sourceBoardId: number, targetBoardId: number, insertSlot?: number) => void;
  onCreateStack: (title: string, wipLimit?: number) => void;
  onRenameStack: (stackId: number, newTitle: string, wipLimit?: number) => void;
  onMoveStack: (sourceStackId: number, targetStackId: number, insertSlot?: number) => void;
  onDeleteStack: (stackId: number) => void;
  groupedStackIds: number[];
  clarifyCardIds: number[];
  onParkStack: (stackId: number, insertSlot?: number) => void;
  onUnparkStack: (stackId: number, insertSlot?: number) => void;
  sidebarPortalTarget?: HTMLElement | null;
  t: TranslationCatalog;
}

const REFERENCE_TODAY = '2026-11-25';

function getDueStatus(duedate: string | null): 'overdue' | 'soon' | 'normal' | null {
  if (!duedate) return null;
  const dateOnly = duedate.slice(0, 10);
  if (dateOnly < REFERENCE_TODAY) return 'overdue';
  if (dateOnly <= '2026-11-26') return 'soon';
  return 'normal';
}

function formatCardDateTime(raw: string | null | undefined, language: LanguageCode): string {
  if (!raw) return '';
  const datePart = raw.slice(0, 10);
  const timeMatch = raw.match(/T(\d{2}:\d{2})/);
  const parts = datePart.split('-');
  const formattedDate =
    parts.length === 3
      ? language === 'de'
        ? `${parts[2]}.${parts[1]}.${parts[0]}`
        : `${parts[0]}-${parts[1]}-${parts[2]}`
      : datePart;
  return timeMatch ? `${formattedDate} ${timeMatch[1]}` : formattedDate;
}

function normalizeBoardHex(raw: string | null | undefined, fallback = '#1E8E5A'): string {
  const cleaned = String(raw ?? '').trim().replace(/^#/, '');
  if (/^[0-9a-fA-F]{3}$/.test(cleaned)) {
    return `#${cleaned
      .split('')
      .map((ch) => ch + ch)
      .join('')
      .toUpperCase()}`;
  }
  if (/^[0-9a-fA-F]{6}$/.test(cleaned)) {
    return `#${cleaned.toUpperCase()}`;
  }
  return fallback;
}

function getContrastFgForHex(hex: string): string {
  const norm = normalizeBoardHex(hex).slice(1);
  const r = Number.parseInt(norm.slice(0, 2), 16) / 255;
  const g = Number.parseInt(norm.slice(2, 4), 16) / 255;
  const b = Number.parseInt(norm.slice(4, 6), 16) / 255;
  const linear = (ch: number) =>
    ch <= 0.03928 ? ch / 12.92 : Math.pow((ch + 0.055) / 1.055, 2.4);
  const lum = 0.2126 * linear(r) + 0.7152 * linear(g) + 0.0722 * linear(b);
  return lum > 0.4 ? '#0F172A' : '#FFFFFF';
}

function renderHighlightedText(text: string, query: string): React.ReactNode {
  const terms = Array.from(
    new Set(
      query
        .trim()
        .split(/\s+/)
        .filter((term) => term.length > 0)
    )
  ).sort((a, b) => b.length - a.length);
  if (terms.length === 0) return text;
  const escaped = terms.map((term) => term.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('|');
  const matcher = new RegExp(`(${escaped})`, 'gi');
  const lowerTerms = new Set(terms.map((t) => t.toLowerCase()));
  const parts = text.split(matcher);
  return parts.map((part, idx) =>
    lowerTerms.has(part.toLowerCase()) ? (
      <strong key={idx} className="font-bold underline decoration-emerald-600 dark:decoration-emerald-400">
        {part}
      </strong>
    ) : (
      <React.Fragment key={idx}>{part}</React.Fragment>
    )
  );
}

function SegmentBadge({
  id,
  active,
  position = 'tl',
}: {
  id: number;
  active: boolean;
  position?: 'tl' | 'tr' | 'br' | 'rc';
}) {
  if (!active) return null;
  const posClass =
    position === 'tr'
      ? 'top-1 right-1'
      : position === 'br'
        ? 'bottom-1 right-1'
        : position === 'rc'
          ? 'top-1/2 -translate-y-1/2 right-7'
          : 'top-1 left-1';
  return (
    <span
      aria-hidden="true"
      className={`pointer-events-none absolute ${posClass} z-30 px-1.5 py-0.5 text-[10px] font-mono font-bold leading-none bg-[#D97706] text-white shadow-sm`}
    >
      #{id}
    </span>
  );
}

/**
 * Interactive GTK3 Linux Mint Kanban workspace with drag-and-drop stacks,
 * Mint-Y light/dark switching, DE/EN localization, GOA state inspection,
 * and optional Cinnamon panel launcher bar.
 */
export function BoardWorkspace({
  boards,
  activeBoardId,
  onSelectBoard,
  goaAccount,
  connectionState,
  onChangeConnectionState,
  theme,
  onToggleTheme,
  language,
  onChangeLanguage,
  plugins,
  onOpenPluginsView,
  onSyncNow,
  onMoveCard,
  onMoveCardToBoard,
  onOpenCreateCard,
  onOpenEditCard,
  onOpenCreateBoard,
  onOpenEditBoard,
  onMoveBoard,
  onCreateStack,
  onRenameStack,
  onMoveStack,
  onDeleteStack,
  groupedStackIds,
  clarifyCardIds,
  onParkStack,
  onUnparkStack,
  sidebarPortalTarget,
  t,
}: BoardWorkspaceProps) {
  const [searchQuery, setSearchQuery] = useState('');
  const [searchDropdownOpen, setSearchDropdownOpen] = useState(false);
  const [activeSearchIndex, setActiveSearchIndex] = useState(0);
  const [pendingFocusCard, setPendingFocusCard] = useState<{
    boardId: number;
    cardId: number;
  } | null>(null);
  const searchContainerRef = useRef<HTMLDivElement | null>(null);
  const cardRefs = useRef<Map<number, HTMLElement>>(new Map());
  const [selectedLabelId, setSelectedLabelId] = useState<number | 'all'>('all');
  const [draggedCardId, setDraggedCardId] = useState<number | null>(null);
  const [draggedStackId, setDraggedStackId] = useState<number | null>(null);
  const [draggedBoardId, setDraggedBoardId] = useState<number | null>(null);
  const [dragOverStackId, setDragOverStackId] = useState<number | null>(null);
  const [dragOverGroupPanel, setDragOverGroupPanel] = useState<boolean>(false);
  const [stackInsertTarget, setStackInsertTarget] = useState<{
    zone: 'main' | 'group';
    slot: number;
  } | null>(null);
  const [dragOverBoardId, setDragOverBoardId] = useState<number | null>(null);
  const [boardInsertSlot, setBoardInsertSlot] = useState<number | null>(null);
  const [cardInsertSlot, setCardInsertSlot] = useState<{
    stackId: number;
    section: 'active' | 'clarify';
    slot: number;
  } | null>(null);
  const [expandedCardId, setExpandedCardId] = useState<number | null>(null);
  const [cardContextMenu, setCardContextMenu] = useState<{
    card: DeckCard;
    x: number;
    y: number;
  } | null>(null);
  const [openStackMenuId, setOpenStackMenuId] = useState<number | null>(null);
  const [showCinnamonPanel, setShowCinnamonPanel] = useState<boolean>(false);
  const [windowMinimized, setWindowMinimized] = useState<boolean>(false);
  const [sidebarOpen, setSidebarOpen] = useState<boolean>(true);
  const [groupSidebarOpen, setGroupSidebarOpen] = useState<boolean>(false);
  const [showArchivedBoards, setShowArchivedBoards] = useState<boolean>(false);
  const [addingStack, setAddingStack] = useState<boolean>(false);
  const [newStackTitle, setNewStackTitle] = useState<string>('');
  const [newStackWipLimit, setNewStackWipLimit] = useState<string>('');
  const [editingStackId, setEditingStackId] = useState<number | null>(null);
  const [editingStackTitle, setEditingStackTitle] = useState<string>('');
  const [editingStackWipLimit, setEditingStackWipLimit] = useState<string>('');
  const [showSegmentOverlay, setShowSegmentOverlay] = useState<boolean>(false);

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (
        event.ctrlKey &&
        event.altKey &&
        event.shiftKey &&
        (event.code === 'KeyN' || event.key === 'N' || event.key === 'n')
      ) {
        event.preventDefault();
        setShowSegmentOverlay((prev) => !prev);
      } else if (event.key === 'Escape') {
        setShowSegmentOverlay(false);
        setSearchDropdownOpen(false);
        setOpenStackMenuId(null);
        setCardContextMenu(null);
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, []);

  useEffect(() => {
    const onMouseDown = (event: MouseEvent) => {
      const target = event.target as HTMLElement | null;
      if (
        searchContainerRef.current &&
        target &&
        !searchContainerRef.current.contains(target)
      ) {
        setSearchDropdownOpen(false);
      }
      if (target && !target.closest('[data-stack-menu-root="true"]')) {
        setOpenStackMenuId(null);
      }
      if (target && !target.closest('[data-card-context-menu="true"]')) {
        setCardContextMenu(null);
      }
    };
    const onScrollDismiss = () => setCardContextMenu(null);
    document.addEventListener('mousedown', onMouseDown);
    window.addEventListener('scroll', onScrollDismiss, true);
    return () => {
      document.removeEventListener('mousedown', onMouseDown);
      window.removeEventListener('scroll', onScrollDismiss, true);
    };
  }, []);

  useEffect(() => {
    if (!pendingFocusCard) return;
    if (activeBoardId !== pendingFocusCard.boardId) return;
    const { cardId } = pendingFocusCard;
    const targetBoard = boards.find((b) => b.id === activeBoardId);
    const targetCard = targetBoard?.cards.find((c) => c.id === cardId);
    if (targetCard && groupedStackIds.includes(targetCard.stackId)) {
      setGroupSidebarOpen(true);
    }
    setExpandedCardId(cardId);
    const frameId = window.requestAnimationFrame(() => {
      const el = cardRefs.current.get(cardId);
      el?.scrollIntoView({ behavior: 'smooth', block: 'center', inline: 'center' });
    });
    setPendingFocusCard(null);
    return () => window.cancelAnimationFrame(frameId);
  }, [activeBoardId, pendingFocusCard, boards, groupedStackIds]);

  const sidebarBoards = useMemo(
    () => boards.filter((b) => showArchivedBoards || !b.archived),
    [boards, showArchivedBoards]
  );

  const archivedBoardCount = useMemo(
    () => boards.filter((b) => b.archived).length,
    [boards]
  );

  const activeBoard = useMemo(
    () =>
      boards.find((b) => b.id === activeBoardId) ??
      sidebarBoards[0] ??
      boards[0] ??
      null,
    [boards, sidebarBoards, activeBoardId]
  );

  const otherActiveBoards = useMemo(
    () => boards.filter((b) => !b.archived && b.id !== activeBoard?.id),
    [boards, activeBoard?.id]
  );

  const markdownPlugin = plugins.find((p) => p.id === 'markdown_preview');
  const activePluginCount = plugins.filter((p) => p.enabled).length;

  const globalSearchResults = useMemo(() => {
    const cleaned = searchQuery.trim();
    if (cleaned.length < 2) return [];
    const fullNeedle = cleaned.toLowerCase();
    const terms = fullNeedle.split(/\s+/).filter(Boolean);
    if (terms.length === 0) return [];

    const rankedHits: {
      rank: number;
      orderIndex: number;
      boardId: number;
      boardTitle: string;
      stackId: number;
      stackTitle: string;
      cardId: number;
      cardTitle: string;
      matchedIn: 'title' | 'description';
      snippet: string;
    }[] = [];

    let orderIndex = 0;
    for (const board of boards) {
      const boardLower = board.title.toLowerCase();
      const stacksById = new Map(board.stacks.map((s) => [s.id, s]));
      const orderedStacks = board.stacks.slice().sort((a, b) => a.order - b.order);
      for (const stack of orderedStacks) {
        const stackTitle = stacksById.get(stack.id)?.title ?? stack.title;
        const stackLower = stackTitle.toLowerCase();
        const stackCards = board.cards
          .filter((c) => !c.archived && c.stackId === stack.id)
          .sort((a, b) => a.order - b.order);
        for (const card of stackCards) {
          const titleLower = card.title.toLowerCase();
          const descLower = card.description.toLowerCase();
          const labelTitles = card.labels.map((l) => l.title);
          const labelsLower = labelTitles.map((lt) => lt.toLowerCase());
          const combined = `${titleLower} ${descLower} ${labelsLower.join(' ')} ${stackLower} ${boardLower}`;

          // Every term must match so suggestions progressively narrow as the query gets more precise.
          if (!terms.every((term) => combined.includes(term))) continue;

          const matchedTag =
            labelTitles.find((lt) => terms.some((term) => lt.toLowerCase().includes(term))) ?? '';
          const titleHasAll = terms.every((term) => titleLower.includes(term));
          const titleHasFull = titleLower.includes(fullNeedle);
          const descMatchTerm = terms.find((term) => descLower.includes(term));
          const descIdx = descMatchTerm ? descLower.indexOf(descMatchTerm) : -1;

          let rank = 5;
          if (titleLower.startsWith(fullNeedle)) rank = 0;
          else if (titleHasFull) rank = 1;
          else if (titleHasAll) rank = 2;
          else if (matchedTag) rank = 3;
          else if (descIdx >= 0) rank = 4;

          let snippet = '';
          let matchedIn: 'title' | 'description' = 'title';
          if (!titleHasAll && matchedTag) {
            matchedIn = 'description';
            snippet = `#${matchedTag}`;
          } else if (!titleHasAll && descIdx >= 0 && descMatchTerm) {
            matchedIn = 'description';
            const start = Math.max(0, descIdx - 18);
            const end = Math.min(card.description.length, descIdx + descMatchTerm.length + 24);
            const raw = card.description.slice(start, end).replace(/\n/g, ' ').trim();
            snippet = `${start > 0 ? '…' : ''}${raw}${end < card.description.length ? '…' : ''}`;
          }

          rankedHits.push({
            rank,
            orderIndex: orderIndex++,
            boardId: board.id,
            boardTitle: board.title,
            stackId: stack.id,
            stackTitle,
            cardId: card.id,
            cardTitle: card.title,
            matchedIn,
            snippet,
          });
        }
      }
    }

    rankedHits.sort((a, b) => a.rank - b.rank || a.orderIndex - b.orderIndex);
    return rankedHits.slice(0, 50);
  }, [boards, searchQuery]);

  const handleJumpToSearchHit = (boardId: number, cardId: number) => {
    setSearchDropdownOpen(false);
    setSearchQuery('');
    setActiveSearchIndex(0);
    setSelectedLabelId('all');
    if (boardId !== activeBoardId) {
      onSelectBoard(boardId);
    }
    setPendingFocusCard({ boardId, cardId });
  };

  const visibleCards = useMemo(() => {
    if (!activeBoard) return [];
    return activeBoard.cards.filter((card) => {
      if (card.archived) return false;
      if (selectedLabelId !== 'all' && !card.labels.some((l) => l.id === selectedLabelId)) {
        return false;
      }
      return true;
    });
  }, [activeBoard, selectedLabelId]);

  const totalOpenCards = useMemo(
    () => (activeBoard ? activeBoard.cards.filter((c) => !c.archived).length : 0),
    [activeBoard]
  );

  const sortedStacks = useMemo(
    () => (activeBoard ? activeBoard.stacks.slice().sort((a, b) => a.order - b.order) : []),
    [activeBoard]
  );

  const groupedStackIdSet = useMemo(() => new Set(groupedStackIds), [groupedStackIds]);

  const mainStacks = useMemo(
    () => sortedStacks.filter((s) => !groupedStackIdSet.has(s.id)),
    [sortedStacks, groupedStackIdSet]
  );

  const parkedStacks = useMemo(() => {
    const byId = new Map(sortedStacks.map((s) => [s.id, s]));
    return groupedStackIds
      .map((id) => byId.get(id))
      .filter((s): s is NonNullable<typeof s> => Boolean(s));
  }, [sortedStacks, groupedStackIds]);

  // Assign deterministic internal sequential segment numbers matching GTK3 overlay layout.
  const segmentNumbers = useMemo(() => {
    const boardIds = new Map<number, number>();
    const stackHeaderIds = new Map<number, number>();
    const stackBodyIds = new Map<number, number>();
    const cardHeaderIds = new Map<number, number>();
    const cardBodyIds = new Map<number, number>();
    const parkedStackIds = new Map<number, number>();

    let nextId = 6;
    for (const board of sidebarBoards) {
      boardIds.set(board.id, nextId++);
    }
    for (const stack of mainStacks) {
      stackHeaderIds.set(stack.id, nextId++);
      stackBodyIds.set(stack.id, nextId++);
      const stackCards = visibleCards
        .filter((c) => c.stackId === stack.id)
        .sort((a, b) => a.order - b.order);
      for (const card of stackCards) {
        cardHeaderIds.set(card.id, nextId++);
        cardBodyIds.set(card.id, nextId++);
      }
    }
    const groupSidebarSegId = groupSidebarOpen ? nextId++ : 0;
    if (groupSidebarOpen) {
      for (const stack of parkedStacks) {
        stackHeaderIds.set(stack.id, nextId++);
        stackBodyIds.set(stack.id, nextId++);
        const stackCards = visibleCards
          .filter((c) => c.stackId === stack.id)
          .sort((a, b) => a.order - b.order);
        for (const card of stackCards) {
          cardHeaderIds.set(card.id, nextId++);
          cardBodyIds.set(card.id, nextId++);
        }
      }
    }
    return {
      boardIds,
      stackHeaderIds,
      stackBodyIds,
      cardHeaderIds,
      cardBodyIds,
      groupSidebarSegId,
      parkedStackIds,
      total: nextId - 1,
    };
  }, [sidebarBoards, mainStacks, parkedStacks, visibleCards, groupSidebarOpen]);

  const segOutline = showSegmentOverlay ? 'relative outline-1 outline-dashed outline-[#D97706]/80' : 'relative';

  const submitNewStack = (event: React.FormEvent) => {
    event.preventDefault();
    const cleaned = newStackTitle.trim();
    if (!cleaned) return;
    const parsedWip = Math.max(0, Number.parseInt(newStackWipLimit, 10) || 0);
    onCreateStack(cleaned, parsedWip > 0 ? parsedWip : undefined);
    setNewStackTitle('');
    setNewStackWipLimit('');
    setAddingStack(false);
  };

  const submitStackRename = (stackId: number) => {
    const cleaned = editingStackTitle.trim();
    if (cleaned) {
      const parsedWip = Math.max(0, Number.parseInt(editingStackWipLimit, 10) || 0);
      onRenameStack(stackId, cleaned, parsedWip > 0 ? parsedWip : undefined);
    }
    setEditingStackId(null);
    setEditingStackTitle('');
    setEditingStackWipLimit('');
  };

  const clearAllDragStates = () => {
    setDraggedCardId(null);
    setDraggedStackId(null);
    setDraggedBoardId(null);
    setDragOverStackId(null);
    setDragOverGroupPanel(false);
    setStackInsertTarget(null);
    setDragOverBoardId(null);
    setBoardInsertSlot(null);
    setCardInsertSlot(null);
  };

  const handleCardDragStart = (event: React.DragEvent, cardId: number) => {
    event.stopPropagation();
    setDraggedCardId(cardId);
    setDraggedStackId(null);
    setDraggedBoardId(null);
    setStackInsertTarget(null);
    setBoardInsertSlot(null);
    setCardInsertSlot(null);
    event.dataTransfer.setData('text/plain', JSON.stringify({ type: 'card', id: cardId }));
    event.dataTransfer.effectAllowed = 'move';
  };

  const handleStackDragStart = (event: React.DragEvent, stackId: number) => {
    setDraggedStackId(stackId);
    setDraggedCardId(null);
    setDraggedBoardId(null);
    setStackInsertTarget(null);
    setBoardInsertSlot(null);
    setCardInsertSlot(null);
    event.dataTransfer.setData('text/plain', JSON.stringify({ type: 'stack', id: stackId }));
    event.dataTransfer.effectAllowed = 'move';
  };

  const resolveValidStackSlot = (
    zone: 'main' | 'group',
    candidateSlot: number,
    sourceId: number | null
  ): number | null => {
    if (sourceId === null) return null;
    const zoneStacks = zone === 'main' ? mainStacks : parkedStacks;
    const srcIdx = zoneStacks.findIndex((s) => s.id === sourceId);
    if (srcIdx < 0) return candidateSlot;
    if (candidateSlot === srcIdx || candidateSlot === srcIdx + 1) return null;
    return candidateSlot;
  };

  const resolveValidCardSlot = (
    stackCards: DeckCard[],
    candidateSlot: number,
    sourceCardId: number | null
  ): number | null => {
    if (sourceCardId === null) return candidateSlot;
    const srcIdx = stackCards.findIndex((c) => c.id === sourceCardId);
    if (srcIdx < 0) return candidateSlot;
    if (candidateSlot === srcIdx || candidateSlot === srcIdx + 1) return null;
    return candidateSlot;
  };

  const resolveValidBoardSlot = (candidateSlot: number, sourceBoardId: number | null): number | null => {
    if (sourceBoardId === null) return null;
    const srcIdx = sidebarBoards.findIndex((b) => b.id === sourceBoardId);
    if (srcIdx < 0) return candidateSlot;
    if (candidateSlot === srcIdx || candidateSlot === srcIdx + 1) return null;
    return candidateSlot;
  };

  const handleDropOnStackGap = (
    event: React.DragEvent,
    zone: 'main' | 'group',
    slotIdx: number
  ) => {
    event.preventDefault();
    event.stopPropagation();
    const raw = event.dataTransfer.getData('text/plain');
    let parsedId: number | null = null;
    try {
      const obj = JSON.parse(raw);
      if (obj && obj.type === 'stack') parsedId = Number(obj.id);
    } catch {
      // Ignore unrecognized payloads.
    }
    const activeStackDrag = draggedStackId ?? parsedId;
    clearAllDragStates();
    if (activeStackDrag !== null && !Number.isNaN(activeStackDrag)) {
      if (zone === 'group') {
        onParkStack(activeStackDrag, slotIdx);
      } else {
        onMoveStack(activeStackDrag, activeStackDrag, slotIdx);
      }
    }
  };

  const handleDropOnGroupPanel = (event: React.DragEvent, slotIdx?: number) => {
    event.preventDefault();
    event.stopPropagation();
    const raw = event.dataTransfer.getData('text/plain');
    let parsedType: 'card' | 'stack' | null = null;
    let parsedId: number | null = null;
    try {
      const obj = JSON.parse(raw);
      if (obj && (obj.type === 'card' || obj.type === 'stack')) {
        parsedType = obj.type;
        parsedId = Number(obj.id);
      }
    } catch {
      // Ignore unrecognized payloads.
    }
    const activeStackDrag = draggedStackId ?? (parsedType === 'stack' ? parsedId : null);
    const chosenSlot =
      slotIdx !== undefined
        ? slotIdx
        : stackInsertTarget?.zone === 'group'
          ? stackInsertTarget.slot
          : undefined;
    clearAllDragStates();
    if (activeStackDrag !== null && !Number.isNaN(activeStackDrag)) {
      onParkStack(activeStackDrag, chosenSlot);
    }
  };

  const handleBoardDragStart = (event: React.DragEvent, boardId: number) => {
    setDraggedBoardId(boardId);
    setDraggedCardId(null);
    setDraggedStackId(null);
    setStackInsertTarget(null);
    setBoardInsertSlot(null);
    setCardInsertSlot(null);
    event.dataTransfer.setData('text/plain', JSON.stringify({ type: 'board', id: boardId }));
    event.dataTransfer.effectAllowed = 'move';
  };

  const handleDropOnBoardGap = (event: React.DragEvent, slotIdx: number) => {
    event.preventDefault();
    event.stopPropagation();
    const raw = event.dataTransfer.getData('text/plain');
    let parsedId: number | null = null;
    try {
      const obj = JSON.parse(raw);
      if (obj && obj.type === 'board') parsedId = Number(obj.id);
    } catch {
      // Ignore unrecognized payloads.
    }
    const activeBoardDrag = draggedBoardId ?? parsedId;
    clearAllDragStates();
    if (activeBoardDrag !== null && !Number.isNaN(activeBoardDrag)) {
      const targetBoard = sidebarBoards[Math.min(slotIdx, Math.max(0, sidebarBoards.length - 1))];
      const fullIdx =
        slotIdx >= sidebarBoards.length
          ? boards.length
          : boards.findIndex((b) => b.id === targetBoard?.id);
      onMoveBoard(activeBoardDrag, targetBoard?.id ?? activeBoardDrag, fullIdx >= 0 ? fullIdx : slotIdx);
    }
  };

  const handleDropOnCardGap = (
    event: React.DragEvent,
    targetStackId: number,
    section: 'active' | 'clarify',
    localSlotIdx: number,
    activeCards: DeckCard[],
    displayCards: DeckCard[],
    hasWipSplit: boolean
  ) => {
    event.preventDefault();
    event.stopPropagation();
    const raw = event.dataTransfer.getData('text/plain');
    let parsedId: number | null = null;
    try {
      const obj = JSON.parse(raw);
      if (obj && obj.type === 'card') parsedId = Number(obj.id);
    } catch {
      // Ignore unrecognized payloads.
    }
    const activeCardDrag = draggedCardId ?? parsedId;
    clearAllDragStates();
    if (activeCardDrag === null || Number.isNaN(activeCardDrag)) return;
    const fullSlot = section === 'clarify' ? activeCards.length + localSlotIdx : localSlotIdx;
    const srcIdx = displayCards.findIndex((c) => c.id === activeCardDrag);
    const targetOrder =
      srcIdx >= 0 ? Math.max(0, fullSlot - (srcIdx < fullSlot ? 1 : 0)) : fullSlot;
    onMoveCard(
      activeCardDrag,
      targetStackId,
      targetOrder,
      hasWipSplit ? section === 'clarify' : undefined
    );
  };

  const handleDropOnStack = (
    event: React.DragEvent,
    targetStackId: number,
    stackIndex: number,
    zone: 'main' | 'group',
    activeCards: DeckCard[],
    displayCards: DeckCard[],
    hasWipSplit: boolean
  ) => {
    event.preventDefault();
    event.stopPropagation();
    const raw = event.dataTransfer.getData('text/plain');
    let parsedType: 'card' | 'stack' | null = null;
    let parsedId: number | null = null;
    try {
      const obj = JSON.parse(raw);
      if (obj && (obj.type === 'card' || obj.type === 'stack')) {
        parsedType = obj.type;
        parsedId = Number(obj.id);
      }
    } catch {
      if (raw && !Number.isNaN(Number(raw))) {
        parsedType = 'card';
        parsedId = Number(raw);
      }
    }

    const activeStackDrag = draggedStackId ?? (parsedType === 'stack' ? parsedId : null);
    const activeCardDrag = draggedCardId ?? (parsedType === 'card' ? parsedId : null);
    const rect = (event.currentTarget as HTMLElement).getBoundingClientRect();
    const fallbackSlot = event.clientX - rect.left < rect.width / 2 ? stackIndex : stackIndex + 1;
    const chosenSlot =
      stackInsertTarget?.zone === zone ? stackInsertTarget.slot : fallbackSlot;
    const chosenCardTarget =
      cardInsertSlot?.stackId === targetStackId ? cardInsertSlot : null;

    clearAllDragStates();

    if (activeStackDrag !== null && !Number.isNaN(activeStackDrag)) {
      if (zone === 'group') {
        onParkStack(activeStackDrag, chosenSlot);
      } else {
        onMoveStack(activeStackDrag, targetStackId, chosenSlot);
      }
      return;
    }

    if (activeCardDrag !== null && !Number.isNaN(activeCardDrag)) {
      if (chosenCardTarget !== null) {
        const fullSlot =
          chosenCardTarget.section === 'clarify'
            ? activeCards.length + chosenCardTarget.slot
            : chosenCardTarget.slot;
        const srcIdx = displayCards.findIndex((c) => c.id === activeCardDrag);
        const targetOrder =
          srcIdx >= 0 ? Math.max(0, fullSlot - (srcIdx < fullSlot ? 1 : 0)) : fullSlot;
        onMoveCard(
          activeCardDrag,
          targetStackId,
          targetOrder,
          hasWipSplit ? chosenCardTarget.section === 'clarify' : undefined
        );
      } else {
        onMoveCard(activeCardDrag, targetStackId, undefined, hasWipSplit ? false : undefined);
      }
    }
  };

  const handleDropOnCard = (
    event: React.DragEvent,
    targetStackId: number,
    stackIndex: number,
    zone: 'main' | 'group',
    section: 'active' | 'clarify',
    targetCardId: number,
    localCardIdx: number,
    activeCards: DeckCard[],
    displayCards: DeckCard[],
    hasWipSplit: boolean
  ) => {
    event.preventDefault();
    event.stopPropagation();

    const raw = event.dataTransfer.getData('text/plain');
    let parsedType: 'card' | 'stack' | null = null;
    let parsedId: number | null = null;
    try {
      const obj = JSON.parse(raw);
      if (obj && (obj.type === 'card' || obj.type === 'stack')) {
        parsedType = obj.type;
        parsedId = Number(obj.id);
      }
    } catch {
      // Ignore unrecognized payloads.
    }

    const activeStackDrag = draggedStackId ?? (parsedType === 'stack' ? parsedId : null);
    const activeCardDrag = draggedCardId ?? (parsedType === 'card' ? parsedId : null);
    const chosenStackSlot = stackInsertTarget?.zone === zone ? stackInsertTarget.slot : null;

    const rect = (event.currentTarget as HTMLElement).getBoundingClientRect();
    const insertAfter = event.clientY - rect.top >= rect.height / 2;
    const fallbackLocalSlot = localCardIdx + (insertAfter ? 1 : 0);
    const chosenLocalSlot =
      cardInsertSlot?.stackId === targetStackId && cardInsertSlot.section === section
        ? cardInsertSlot.slot
        : fallbackLocalSlot;

    clearAllDragStates();

    if (activeStackDrag !== null && !Number.isNaN(activeStackDrag)) {
      const slotToUse = chosenStackSlot ?? stackIndex;
      if (zone === 'group') {
        onParkStack(activeStackDrag, slotToUse);
      } else {
        onMoveStack(activeStackDrag, targetStackId, slotToUse);
      }
      return;
    }

    if (activeCardDrag === null || Number.isNaN(activeCardDrag) || activeCardDrag === targetCardId) {
      return;
    }

    const fullSlot = section === 'clarify' ? activeCards.length + chosenLocalSlot : chosenLocalSlot;
    const srcIdx = displayCards.findIndex((c) => c.id === activeCardDrag);
    const targetOrder =
      srcIdx >= 0 ? Math.max(0, fullSlot - (srcIdx < fullSlot ? 1 : 0)) : fullSlot;
    onMoveCard(
      activeCardDrag,
      targetStackId,
      targetOrder,
      hasWipSplit ? section === 'clarify' : undefined
    );
  };

  const handleCardSingleClick = (cardId: number) => {
    setCardContextMenu(null);
    setExpandedCardId((prev) => (prev === cardId ? null : cardId));
  };

  const handleCardDoubleClick = (card: DeckCard) => {
    setCardContextMenu(null);
    onOpenEditCard(card);
  };

  const handleDropOnBoard = (event: React.DragEvent, targetBoardId: number, boardIdx: number) => {
    event.preventDefault();
    event.stopPropagation();
    const raw = event.dataTransfer.getData('text/plain');
    let parsedType: 'card' | 'board' | null = null;
    let parsedId: number | null = null;
    try {
      const obj = JSON.parse(raw);
      if (obj && (obj.type === 'card' || obj.type === 'board')) {
        parsedType = obj.type;
        parsedId = Number(obj.id);
      }
    } catch {
      // Ignore unrecognized payloads.
    }

    const activeBoardDrag = draggedBoardId ?? (parsedType === 'board' ? parsedId : null);
    const activeCardDrag = draggedCardId ?? (parsedType === 'card' ? parsedId : null);
    const rect = (event.currentTarget as HTMLElement).getBoundingClientRect();
    const fallbackSlot = event.clientY - rect.top < rect.height / 2 ? boardIdx : boardIdx + 1;
    const chosenSlot = boardInsertSlot ?? fallbackSlot;

    clearAllDragStates();

    if (activeBoardDrag !== null && !Number.isNaN(activeBoardDrag)) {
      const targetBoard = sidebarBoards[Math.min(chosenSlot, Math.max(0, sidebarBoards.length - 1))];
      const fullIdx =
        chosenSlot >= sidebarBoards.length
          ? boards.length
          : boards.findIndex((b) => b.id === targetBoard?.id);
      onMoveBoard(activeBoardDrag, targetBoardId, fullIdx >= 0 ? fullIdx : chosenSlot);
      return;
    }

    if (activeCardDrag !== null && !Number.isNaN(activeCardDrag) && targetBoardId !== activeBoardId) {
      onMoveCardToBoard(activeCardDrag, targetBoardId);
    }
  };

  const connectionStates: { id: GoaConnectionState; label: string }[] = [
    { id: 'connected', label: t.sidebar.connected },
    { id: 'offline_cache', label: t.sidebar.offlineCache },
    { id: 'unconfigured', label: t.sidebar.unconfigured },
  ];

  const syncStatusLabel =
    connectionState === 'connected'
      ? t.sidebar.connectedFull
      : connectionState === 'syncing'
        ? t.sidebar.syncing
        : connectionState === 'offline_cache'
          ? t.sidebar.offlineCacheFull
          : t.sidebar.unconfiguredFull;

  const isDockedSidebar = sidebarPortalTarget !== undefined;

  const boardsSidebarBody = (
    <>
          <div className="space-y-6">
            {/* Deck Boards Section */}
            <div>
              <div
                data-segment-id="2"
                className={`flex items-center justify-between mb-2 px-2 py-0.5 ${segOutline}`}
              >
                <SegmentBadge id={2} active={showSegmentOverlay} position="tl" />
                <h2 className="text-xs font-semibold text-slate-500 dark:text-slate-400">
                  {t.sidebar.boards}
                </h2>
                <div className="flex items-center gap-0.5">
                  <button
                    type="button"
                    onClick={onOpenCreateBoard}
                    title={t.boardManager.newBoard}
                    aria-label={t.boardManager.newBoard}
                    className="p-1 rounded-md text-slate-500 dark:text-slate-400 hover:bg-slate-100 dark:hover:bg-slate-800 hover:text-slate-900 dark:hover:text-slate-100 transition-colors cursor-pointer"
                  >
                    <Plus className="w-3.5 h-3.5" />
                  </button>
                </div>
              </div>
              <div data-segment-id="3" className={`-mx-4 px-[5px] space-y-1.5 ${segOutline}`}>
                <SegmentBadge id={3} active={showSegmentOverlay} position="tr" />
                {sidebarBoards.length === 0 ? (
                  <p className="px-2 py-2 text-xs text-slate-400 dark:text-slate-500">
                    {t.boardManager.noActiveBoards}
                  </p>
                ) : (
                  <>
                    {draggedBoardId !== null && boardInsertSlot === 0 && (
                      <div
                        onDragOver={(e) => {
                          e.preventDefault();
                          setBoardInsertSlot(0);
                        }}
                        onDrop={(e) => handleDropOnBoardGap(e, 0)}
                        className="h-6 rounded-[5px] border-2 border-dashed border-emerald-600 dark:border-emerald-500 bg-emerald-600/12 dark:bg-emerald-500/15 transition-all"
                        aria-hidden="true"
                      />
                    )}
                    {sidebarBoards.map((board, boardIdx) => {
                      const isSelected = activeBoard?.id === board.id;
                      const isCardDropHighlight =
                        dragOverBoardId === board.id &&
                        draggedBoardId === null &&
                        draggedCardId !== null &&
                        !isSelected;
                      const isBeingDragged = draggedBoardId === board.id;
                      const count = board.cards.filter((c) => !c.archived).length;
                      const bgHex = normalizeBoardHex(board.color);
                      const fgHex = getContrastFgForHex(bgHex);
                      return (
                        <React.Fragment key={board.id}>
                          <div
                            draggable
                            onDragStart={(e) => handleBoardDragStart(e, board.id)}
                            onDragEnd={clearAllDragStates}
                            onDragOver={(e) => {
                              if (draggedBoardId !== null) {
                                e.preventDefault();
                                const rect = e.currentTarget.getBoundingClientRect();
                                const candidate =
                                  e.clientY - rect.top < rect.height / 2 ? boardIdx : boardIdx + 1;
                                const nextSlot = resolveValidBoardSlot(candidate, draggedBoardId);
                                if (boardInsertSlot !== nextSlot) {
                                  setBoardInsertSlot(nextSlot);
                                }
                                if (dragOverBoardId !== null) setDragOverBoardId(null);
                              } else if (draggedCardId !== null && board.id !== activeBoardId) {
                                e.preventDefault();
                                if (dragOverBoardId !== board.id) {
                                  setDragOverBoardId(board.id);
                                }
                              }
                            }}
                            onDragLeave={() => {
                              if (dragOverBoardId === board.id) {
                                setDragOverBoardId(null);
                              }
                            }}
                            onDrop={(e) => handleDropOnBoard(e, board.id, boardIdx)}
                            title={t.stackManager.dragBoardHint}
                            data-segment-id={segmentNumbers.boardIds.get(board.id)}
                            style={{
                              backgroundColor: bgHex,
                              color: fgHex,
                              borderColor: isSelected
                                ? fgHex
                                : fgHex === '#FFFFFF'
                                  ? 'rgba(0, 0, 0, 0.28)'
                                  : 'rgba(0, 0, 0, 0.22)',
                            }}
                            className={`group flex items-center gap-1 rounded-md border transition-all cursor-grab active:cursor-grabbing ${segOutline} ${
                              isBeingDragged ? 'opacity-50' : ''
                            } ${
                              isCardDropHighlight
                                ? 'ring-2 ring-emerald-600 dark:ring-emerald-500 ring-offset-1 dark:ring-offset-[#111821]'
                                : isSelected
                                  ? 'shadow-xs'
                                  : 'hover:brightness-95'
                            }`}
                          >
                            <SegmentBadge
                              id={segmentNumbers.boardIds.get(board.id) ?? 0}
                              active={showSegmentOverlay}
                              position="rc"
                            />
                            <button
                              type="button"
                              onClick={() => {
                                onSelectBoard(board.id);
                                setSelectedLabelId('all');
                              }}
                              className="flex-1 min-w-0 flex items-center justify-between gap-2 px-2.5 py-2 text-sm cursor-pointer outline-none focus:outline-none"
                            >
                              <span className="flex items-center gap-2 min-w-0">
                                <LayoutGrid
                                  className="w-3.5 h-3.5 shrink-0 opacity-90"
                                  aria-hidden="true"
                                />
                                <span
                                  className={`truncate ${isSelected ? 'font-bold' : 'font-medium'}`}
                                >
                                  {board.title}
                                </span>
                                {board.archived && (
                                  <Archive
                                    className="w-3 h-3 shrink-0 opacity-80"
                                    aria-label={t.boardManager.archivedTag}
                                  />
                                )}
                              </span>
                              <span className="text-xs font-mono tabular-nums opacity-85">
                                {count}
                              </span>
                            </button>
                            <button
                              type="button"
                              onClick={() => onOpenEditBoard(board)}
                              title={t.boardManager.editBoard}
                              aria-label={`${t.boardManager.editBoard}: ${board.title}`}
                              className="p-1.5 mr-1 rounded-md opacity-80 group-hover:opacity-100 hover:bg-black/15 transition-all cursor-pointer outline-none focus:outline-none"
                            >
                              <Settings2 className="w-3.5 h-3.5" />
                            </button>
                          </div>
                          {draggedBoardId !== null && boardInsertSlot === boardIdx + 1 && (
                            <div
                              onDragOver={(e) => {
                                e.preventDefault();
                                setBoardInsertSlot(boardIdx + 1);
                              }}
                              onDrop={(e) => handleDropOnBoardGap(e, boardIdx + 1)}
                              className="h-6 rounded-md border-2 border-dashed border-emerald-600 dark:border-emerald-500 bg-emerald-600/12 dark:bg-emerald-500/15 transition-all"
                              aria-hidden="true"
                            />
                          )}
                        </React.Fragment>
                      );
                    })}
                  </>
                )}
              </div>

              {archivedBoardCount > 0 && (
                <button
                  type="button"
                  onClick={() => setShowArchivedBoards((prev) => !prev)}
                  className="mt-2 px-2 text-[11px] font-medium text-slate-500 dark:text-slate-400 hover:text-slate-900 dark:hover:text-slate-100 transition-colors cursor-pointer"
                >
                  {t.boardManager.showArchived} ({archivedBoardCount}) ·{' '}
                  {showArchivedBoards ? 'ON' : 'OFF'}
                </button>
              )}
            </div>

            {/* GNOME Online Accounts State */}
            <div className="pt-4 border-t border-slate-100 dark:border-slate-800">
              <h2 className="text-xs font-semibold text-slate-500 dark:text-slate-400 mb-2 px-2">
                {t.sidebar.goaAccount}
              </h2>
              <div className="px-2 space-y-2">
                <p className="text-xs font-medium text-slate-900 dark:text-slate-100 truncate">
                  {connectionState === 'unconfigured' ? '—' : goaAccount.presentationIdentity}
                </p>
                <p className="text-[11px] font-mono text-slate-400 dark:text-slate-500 truncate">
                  {connectionState === 'unconfigured'
                    ? 'org.gnome.OnlineAccounts'
                    : `${goaAccount.baseUrl} · Deck ${goaAccount.deckApiVersion}`}
                </p>

                <div className="pt-1 space-y-1">
                  <span className="block text-[11px] text-slate-500 dark:text-slate-400">
                    {t.sidebar.connectionMode}
                  </span>
                  <div className="space-y-1">
                    {connectionStates.map((st) => {
                      const active =
                        connectionState === st.id ||
                        (connectionState === 'syncing' && st.id === 'connected');
                      return (
                        <button
                          key={st.id}
                          type="button"
                          onClick={() => onChangeConnectionState(st.id)}
                          className={`w-full text-left px-2.5 py-1.5 text-xs rounded-md transition-colors cursor-pointer ${
                            active
                              ? 'bg-emerald-50 dark:bg-emerald-950/50 font-semibold text-emerald-800 dark:text-emerald-300'
                              : 'text-slate-600 dark:text-slate-400 hover:bg-slate-100 dark:hover:bg-slate-800/70'
                          }`}
                        >
                          {st.label}
                        </button>
                      );
                    })}
                  </div>
                </div>
              </div>
            </div>

            {/* Active Plugins Summary */}
            <div className="pt-4 border-t border-slate-100 dark:border-slate-800 px-2">
              <div className="flex items-center justify-between mb-2">
                <h2 className="text-xs font-semibold text-slate-500 dark:text-slate-400">
                  {t.sidebar.pluginsActive}
                </h2>
                <button
                  type="button"
                  onClick={onOpenPluginsView}
                  className="text-xs font-mono tabular-nums text-emerald-700 dark:text-emerald-400 hover:underline cursor-pointer"
                >
                  {activePluginCount}/{plugins.length}
                </button>
              </div>
              <ul className="space-y-1 text-xs">
                {plugins.map((plugin) => (
                  <li
                    key={plugin.id}
                    className="flex items-center justify-between text-slate-700 dark:text-slate-300"
                  >
                    <span className="truncate">{plugin.name}</span>
                    <span
                      className={`text-[11px] font-medium ${
                        plugin.enabled
                          ? 'text-emerald-700 dark:text-emerald-400'
                          : 'text-slate-400 dark:text-slate-500'
                      }`}
                    >
                      {plugin.enabled ? 'ON' : 'OFF'}
                    </span>
                  </li>
                ))}
              </ul>
            </div>
          </div>

          {/* Bottom Edge of Boards Sidebar: "+ Add Stack", Cinnamon Panel Toggle, Version */}
          <div
            data-segment-id="4"
            className={`pt-4 border-t border-slate-100 dark:border-slate-800 px-2 space-y-2.5 ${segOutline}`}
          >
            <SegmentBadge id={4} active={showSegmentOverlay} position="tr" />
            {activeBoard && connectionState !== 'unconfigured' && (
              addingStack ? (
                <form
                  onSubmit={submitNewStack}
                  className="bg-slate-50 dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-lg p-2.5 space-y-2"
                >
                  <input
                    type="text"
                    autoFocus
                    value={newStackTitle}
                    onChange={(e) => setNewStackTitle(e.target.value)}
                    placeholder={t.stackManager.stackPlaceholder}
                    className="w-full px-2.5 py-1.5 text-xs bg-white dark:bg-[#111821] border border-slate-200 dark:border-slate-700 rounded-md text-slate-900 dark:text-slate-100 placeholder:text-slate-400 focus:outline-none focus:border-emerald-600 dark:focus:border-emerald-500"
                  />
                  <div className="flex items-center justify-between gap-2">
                    <label
                      htmlFor="new-stack-wip"
                      className="text-[11px] text-slate-500 dark:text-slate-400"
                    >
                      {t.stackManager.wipLimitInput}
                    </label>
                    <input
                      id="new-stack-wip"
                      type="number"
                      min={0}
                      max={99}
                      value={newStackWipLimit}
                      onChange={(e) => setNewStackWipLimit(e.target.value)}
                      placeholder="0"
                      title={t.stackManager.wipUnlimitedHint}
                      className="w-16 px-2 py-1 text-xs font-mono tabular-nums bg-white dark:bg-[#111821] border border-slate-200 dark:border-slate-700 rounded-md text-slate-900 dark:text-slate-100 focus:outline-none focus:border-emerald-600 dark:focus:border-emerald-500"
                    />
                  </div>
                  <div className="flex items-center gap-1.5">
                    <button
                      type="submit"
                      className="flex-1 px-2.5 py-1.5 text-xs font-semibold text-white bg-emerald-700 hover:bg-emerald-800 dark:bg-emerald-600 dark:hover:bg-emerald-500 rounded-md transition-colors cursor-pointer"
                    >
                      {t.stackManager.createStack}
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        setAddingStack(false);
                        setNewStackTitle('');
                        setNewStackWipLimit('');
                      }}
                      className="px-2.5 py-1.5 text-xs font-medium text-slate-500 dark:text-slate-400 hover:bg-slate-200/70 dark:hover:bg-slate-800 rounded-md transition-colors cursor-pointer"
                    >
                      {t.dialog.cancel}
                    </button>
                  </div>
                </form>
              ) : (
                <button
                  type="button"
                  onClick={() => setAddingStack(true)}
                  className="w-full inline-flex items-center justify-center gap-1.5 px-3 py-2 text-xs font-semibold text-white bg-emerald-700 hover:bg-emerald-800 dark:bg-emerald-600 dark:hover:bg-emerald-500 rounded-lg transition-colors cursor-pointer"
                >
                  <Plus className="w-3.5 h-3.5" aria-hidden="true" />
                  <span>{t.stackManager.addStack}</span>
                </button>
              )
            )}

            <button
              type="button"
              onClick={() => {
                setShowCinnamonPanel((prev) => !prev);
                if (windowMinimized) setWindowMinimized(false);
              }}
              className="w-full inline-flex items-center justify-center gap-2 px-3 py-2 text-xs font-medium bg-slate-50 dark:bg-slate-900 hover:bg-slate-100 dark:hover:bg-slate-800 border border-slate-200 dark:border-slate-700 rounded-lg text-slate-700 dark:text-slate-200 transition-colors cursor-pointer"
            >
              <PanelBottom className="w-3.5 h-3.5" aria-hidden="true" />
              <span>{showCinnamonPanel ? t.sidebar.hidePanel : t.sidebar.showPanel}</span>
            </button>
            <div className="space-y-0.5 text-left">
              <p className="text-[11px] font-semibold font-mono tabular-nums text-slate-500 dark:text-slate-400">
                Deck Kanban v{APP_VERSION}
              </p>
              <p className="text-[11px] leading-snug text-slate-400 dark:text-slate-500">
                {syncStatusLabel}
              </p>
            </div>
          </div>
    </>
  );

  return (
    <div className="flex flex-col h-full min-h-0 overflow-hidden bg-slate-50 dark:bg-[#0B1117] text-slate-900 dark:text-slate-100">
      {isDockedSidebar &&
        sidebarPortalTarget &&
        createPortal(
          <div className="flex-1 min-h-0 overflow-y-auto p-4 flex flex-col justify-between gap-6">
            {boardsSidebarBody}
          </div>,
          sidebarPortalTarget
        )}
      <div className="flex-1 flex flex-col lg:flex-row w-full min-h-0 overflow-hidden">
        {/* Collapsible Left Boards Sidebar (fallback when not docked into main app sidebar) */}
        {!isDockedSidebar && sidebarOpen && (
          <aside className="w-full lg:w-[260px] shrink-0 overflow-y-auto bg-white dark:bg-[#111821] border-b lg:border-b-0 lg:border-r border-slate-200 dark:border-slate-800 p-4 flex flex-col justify-between gap-6">
            {boardsSidebarBody}
          </aside>
        )}

        {/* Main Kanban Viewport */}
        <div className="flex-1 min-w-0 min-h-0 flex flex-col overflow-hidden">
          {/* Workspace Control Toolbar: Left (Active Board / Toggle + Labels), Center (Cross-Board Search), Right (Controls + Column Group Toggle) */}
          <div
            data-segment-id="1"
            className={`bg-white dark:bg-[#111821] border-b border-slate-200 dark:border-slate-800 px-5 py-2.5 flex flex-wrap items-center justify-between gap-3 ${segOutline}`}
          >
            <SegmentBadge id={1} active={showSegmentOverlay} position="tl" />
            <div className="flex items-center gap-2 shrink-0 min-w-0">
              {!isDockedSidebar ? (
                <button
                  type="button"
                  onClick={() => setSidebarOpen((prev) => !prev)}
                  title={sidebarOpen ? t.sidebar.collapseSidebar : t.sidebar.expandSidebar}
                  aria-label={sidebarOpen ? t.sidebar.collapseSidebar : t.sidebar.expandSidebar}
                  className="inline-flex items-center gap-1.5 px-2.5 py-1.5 text-xs font-medium bg-slate-50 dark:bg-slate-900 hover:bg-slate-100 dark:hover:bg-slate-800 border border-slate-200 dark:border-slate-700 rounded-md text-slate-700 dark:text-slate-200 transition-colors whitespace-nowrap shrink-0 cursor-pointer"
                >
                  {sidebarOpen ? (
                    <PanelLeftClose className="w-3.5 h-3.5" aria-hidden="true" />
                  ) : (
                    <PanelLeftOpen className="w-3.5 h-3.5" aria-hidden="true" />
                  )}
                  <span className="hidden sm:inline">{t.sidebar.boards}</span>
                </button>
              ) : (
                activeBoard && (
                  <div className="inline-flex items-center gap-2 pr-1 min-w-0 max-w-[200px]">
                    <span
                      className="w-2.5 h-2.5 rounded-full shrink-0 ring-1 ring-black/10 dark:ring-white/15"
                      style={{ backgroundColor: normalizeBoardHex(activeBoard.color) }}
                      aria-hidden="true"
                    />
                    <span className="text-xs font-semibold text-slate-900 dark:text-slate-100 truncate">
                      {activeBoard.title}
                    </span>
                  </div>
                )
              )}

              <select
                aria-label={t.toolbar.allLabels}
                value={selectedLabelId}
                onChange={(e) =>
                  setSelectedLabelId(e.target.value === 'all' ? 'all' : Number(e.target.value))
                }
                className="px-2.5 py-1.5 text-xs bg-slate-50 dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded-md text-slate-800 dark:text-slate-100 focus:outline-none focus:border-emerald-600 dark:focus:border-emerald-500"
              >
                <option value="all">{t.toolbar.allLabels}</option>
                {(activeBoard?.labels ?? []).map((label) => (
                  <option key={label.id} value={label.id}>
                    {label.title}
                  </option>
                ))}
              </select>
            </div>

            {/* Centered Cross-Board Card Search Bar */}
            <div className="flex-1 flex justify-center min-w-[280px]">
              <div ref={searchContainerRef} className="relative w-full min-w-[280px] max-w-[470px]">
                <Search
                  className="w-3.5 h-3.5 text-slate-400 dark:text-slate-500 absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none"
                  aria-hidden="true"
                />
                <input
                  type="search"
                  value={searchQuery}
                  onFocus={() => {
                    if (searchQuery.trim().length >= 2) setSearchDropdownOpen(true);
                  }}
                  onChange={(e) => {
                    const next = e.target.value;
                    setSearchQuery(next);
                    setActiveSearchIndex(0);
                    setSearchDropdownOpen(next.trim().length >= 2);
                  }}
                  onKeyDown={(e) => {
                    if (e.key === 'Escape') {
                      setSearchDropdownOpen(false);
                      return;
                    }
                    if (!searchDropdownOpen || globalSearchResults.length === 0) return;
                    if (e.key === 'ArrowDown') {
                      e.preventDefault();
                      setActiveSearchIndex((prev) =>
                        prev + 1 < globalSearchResults.length ? prev + 1 : 0
                      );
                    } else if (e.key === 'ArrowUp') {
                      e.preventDefault();
                      setActiveSearchIndex((prev) =>
                        prev > 0 ? prev - 1 : globalSearchResults.length - 1
                      );
                    } else if (e.key === 'Enter') {
                      e.preventDefault();
                      const chosen =
                        globalSearchResults[
                          Math.min(activeSearchIndex, globalSearchResults.length - 1)
                        ] ?? globalSearchResults[0];
                      if (chosen) {
                        handleJumpToSearchHit(chosen.boardId, chosen.cardId);
                      }
                    }
                  }}
                  placeholder={t.toolbar.searchPlaceholder}
                  className="w-full pl-8 pr-3 py-1.5 text-xs bg-slate-50 dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded-md text-slate-900 dark:text-slate-100 placeholder:text-slate-400 dark:placeholder:text-slate-500 focus:outline-none focus:border-emerald-600 dark:focus:border-emerald-500"
                />
                {searchDropdownOpen && searchQuery.trim().length >= 2 && (
                  <div
                    role="listbox"
                    className="absolute left-0 right-0 top-full mt-1.5 z-50 max-h-80 overflow-y-auto bg-white dark:bg-[#111821] border border-slate-200 dark:border-slate-800 rounded-lg shadow-xl py-1"
                  >
                    {globalSearchResults.length === 0 ? (
                      <p className="px-3 py-2 text-xs italic text-slate-400 dark:text-slate-500">
                        {t.toolbar.searchNoResults}
                      </p>
                    ) : (
                      <>
                        <div className="px-3 py-1 text-[11px] font-medium text-slate-500 dark:text-slate-400 border-b border-slate-100 dark:border-slate-800">
                          {globalSearchResults.length}{' '}
                          {globalSearchResults.length === 1
                            ? t.toolbar.searchSuggestionSingular
                            : t.toolbar.searchSuggestionPlural}
                        </div>
                        {globalSearchResults.map((hit, idx) => {
                          const isHighlighted = idx === activeSearchIndex;
                          return (
                            <button
                              key={`${hit.boardId}-${hit.cardId}`}
                              type="button"
                              role="option"
                              aria-selected={isHighlighted}
                              onMouseEnter={() => setActiveSearchIndex(idx)}
                              onMouseDown={(e) => e.preventDefault()}
                              onClick={() => handleJumpToSearchHit(hit.boardId, hit.cardId)}
                              className={`w-full text-left px-3 py-2 text-xs text-slate-900 dark:text-slate-100 transition-colors truncate cursor-pointer block ${
                                isHighlighted
                                  ? 'bg-emerald-50 dark:bg-emerald-950/50'
                                  : 'hover:bg-emerald-50/60 dark:hover:bg-emerald-950/30'
                              }`}
                            >
                              <span className="font-semibold">
                                {renderHighlightedText(hit.boardTitle, searchQuery)}
                              </span>
                              <span className="text-slate-400 dark:text-slate-500"> - </span>
                              <span>{renderHighlightedText(hit.stackTitle, searchQuery)}</span>
                              <span className="text-slate-400 dark:text-slate-500"> - </span>
                              <span>{renderHighlightedText(hit.cardTitle, searchQuery)}</span>
                              {hit.matchedIn === 'description' && hit.snippet && (
                                <span className="text-slate-500 dark:text-slate-400">
                                  {' '}
                                  ({renderHighlightedText(hit.snippet, searchQuery)})
                                </span>
                              )}
                            </button>
                          );
                        })}
                      </>
                    )}
                  </div>
                )}
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-2 shrink-0">
              {/* Bilingual DE / EN Switch */}
              <div
                className="inline-flex items-center p-0.5 bg-slate-100 dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded-md"
                role="group"
                aria-label="Language"
              >
                {(['de', 'en'] as LanguageCode[]).map((code) => (
                  <button
                    key={code}
                    type="button"
                    onClick={() => onChangeLanguage(code)}
                    className={`px-2 py-1 text-xs font-semibold uppercase rounded-sm transition-colors cursor-pointer ${
                      language === code
                        ? 'bg-white dark:bg-slate-800 text-slate-900 dark:text-slate-100 shadow-2xs'
                        : 'text-slate-500 dark:text-slate-400 hover:text-slate-900 dark:hover:text-slate-100'
                    }`}
                  >
                    {code}
                  </button>
                ))}
              </div>

              {/* Light / Dark Mode Switch */}
              <div
                className="inline-flex items-center p-0.5 bg-slate-100 dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded-md"
                role="group"
                aria-label="System theme"
              >
                <button
                  type="button"
                  onClick={() => onToggleTheme('light')}
                  className={`inline-flex items-center gap-1 px-2 py-1 text-xs font-medium rounded-sm transition-colors whitespace-nowrap cursor-pointer ${
                    theme === 'light'
                      ? 'bg-white text-slate-900 shadow-2xs'
                      : 'text-slate-500 dark:text-slate-400 hover:text-slate-900 dark:hover:text-slate-100'
                  }`}
                >
                  <Sun className="w-3 h-3" aria-hidden="true" />
                  <span>{t.toolbar.themeLight}</span>
                </button>
                <button
                  type="button"
                  onClick={() => onToggleTheme('dark')}
                  className={`inline-flex items-center gap-1 px-2 py-1 text-xs font-medium rounded-sm transition-colors whitespace-nowrap cursor-pointer ${
                    theme === 'dark'
                      ? 'bg-slate-800 text-slate-100 shadow-2xs'
                      : 'text-slate-500 dark:text-slate-400 hover:text-slate-900 dark:hover:text-slate-100'
                  }`}
                >
                  <Moon className="w-3 h-3" aria-hidden="true" />
                  <span>{t.toolbar.themeDark}</span>
                </button>
              </div>

              {/* Sync Now */}
              <button
                type="button"
                onClick={onSyncNow}
                disabled={connectionState === 'syncing' || connectionState === 'unconfigured'}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium bg-slate-50 dark:bg-slate-900 hover:bg-slate-100 dark:hover:bg-slate-800 border border-slate-200 dark:border-slate-700 rounded-md text-slate-700 dark:text-slate-200 disabled:opacity-50 transition-colors whitespace-nowrap cursor-pointer"
              >
                <RefreshCw
                  className={`w-3.5 h-3.5 ${connectionState === 'syncing' ? 'animate-spin' : ''}`}
                  aria-hidden="true"
                />
                <span>{connectionState === 'syncing' ? t.toolbar.syncing : t.toolbar.syncNow}</span>
              </button>

              {/* Collapsible Right Kanban Column Group Toggle (collapsed by default; auto-opens on stack drag-over) */}
              <button
                type="button"
                onClick={() => setGroupSidebarOpen((prev) => !prev)}
                onDragOver={(e) => {
                  if (draggedStackId !== null) {
                    e.preventDefault();
                    if (!groupSidebarOpen) setGroupSidebarOpen(true);
                  }
                }}
                onDrop={(e) => {
                  if (draggedStackId !== null) {
                    handleDropOnGroupPanel(e);
                  }
                }}
                title={
                  groupSidebarOpen
                    ? t.stackManager.collapseGroupSidebar
                    : t.stackManager.expandGroupSidebar
                }
                aria-label={
                  groupSidebarOpen
                    ? t.stackManager.collapseGroupSidebar
                    : t.stackManager.expandGroupSidebar
                }
                className="inline-flex items-center gap-1.5 px-2.5 py-1.5 text-xs font-medium bg-slate-50 dark:bg-slate-900 hover:bg-slate-100 dark:hover:bg-slate-800 border border-slate-200 dark:border-slate-700 rounded-md text-slate-700 dark:text-slate-200 transition-colors whitespace-nowrap shrink-0 cursor-pointer"
              >
                <span className="hidden xl:inline">{t.stackManager.columnGroupTitle}</span>
                {parkedStacks.length > 0 && (
                  <span className="font-mono text-[11px] font-bold text-emerald-700 dark:text-emerald-400 tabular-nums">
                    ({parkedStacks.length})
                  </span>
                )}
                {groupSidebarOpen ? (
                  <PanelRightClose className="w-3.5 h-3.5" aria-hidden="true" />
                ) : (
                  <PanelRightOpen className="w-3.5 h-3.5" aria-hidden="true" />
                )}
              </button>
            </div>
          </div>

          {/* Offline Cache Notice Banner */}
          {connectionState === 'offline_cache' && !windowMinimized && (
            <div className="mx-5 mt-4 px-4 py-3 rounded-lg bg-amber-50 dark:bg-amber-950/35 border border-amber-300/70 dark:border-amber-700/60 flex items-start gap-3">
              <CloudOff className="w-4 h-4 text-amber-600 dark:text-amber-400 shrink-0 mt-0.5" aria-hidden="true" />
              <div className="text-xs">
                <p className="font-semibold text-amber-900 dark:text-amber-300">
                  {t.board.offlineBannerTitle}
                </p>
                <p className="text-amber-800/90 dark:text-amber-200/85 mt-0.5">
                  {t.board.offlineBannerText}
                </p>
              </div>
            </div>
          )}

          {/* Main Kanban Area / Unconfigured GOA Empty State / Minimized Idle State */}
          {windowMinimized ? (
            <div className="flex-1 flex flex-col items-center justify-center p-10 text-center">
              <div className="max-w-md space-y-4">
                <p className="text-sm text-slate-500 dark:text-slate-400">
                  {t.panel.minimizedNotice}
                </p>
                <button
                  type="button"
                  onClick={() => setWindowMinimized(false)}
                  className="px-4 py-2 text-xs font-semibold text-white bg-emerald-700 hover:bg-emerald-800 dark:bg-emerald-600 dark:hover:bg-emerald-500 rounded-lg transition-colors cursor-pointer"
                >
                  {t.panel.restoreWindow}
                </button>
              </div>
            </div>
          ) : connectionState === 'unconfigured' ? (
            <div className="flex-1 flex flex-col items-center justify-center p-10 text-center">
              <div className="max-w-md bg-white dark:bg-[#111821] border border-slate-200 dark:border-slate-800 rounded-xl p-6 space-y-3">
                <h2 className="text-base font-semibold text-slate-900 dark:text-slate-100">
                  {t.board.unconfiguredTitle}
                </h2>
                <p className="text-xs leading-relaxed text-slate-500 dark:text-slate-400">
                  {t.board.unconfiguredText}
                </p>
                <div className="pt-2">
                  <button
                    type="button"
                    onClick={() => onChangeConnectionState('connected')}
                    className="px-4 py-2 text-xs font-semibold text-white bg-emerald-700 hover:bg-emerald-800 dark:bg-emerald-600 dark:hover:bg-emerald-500 rounded-lg transition-colors cursor-pointer"
                  >
                    {t.board.reconnectDemo}
                  </button>
                </div>
              </div>
            </div>
          ) : visibleCards.length === 0 && selectedLabelId !== 'all' ? (
            <div className="flex-1 flex flex-col items-center justify-center p-10 text-center">
              <p className="text-sm text-slate-500 dark:text-slate-400 mb-3">
                {t.board.noCardsMatch}
              </p>
              <button
                type="button"
                onClick={() => {
                  setSelectedLabelId('all');
                }}
                className="px-3.5 py-2 text-xs font-medium bg-white dark:bg-[#111821] border border-slate-200 dark:border-slate-800 rounded-lg text-slate-900 dark:text-slate-100 hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors cursor-pointer"
              >
                {t.board.clearFilters}
              </button>
            </div>
          ) : !activeBoard ? (
            <div className="flex-1 flex flex-col items-center justify-center p-10 text-center">
              <p className="text-sm text-slate-500 dark:text-slate-400 mb-3">
                {t.boardManager.noActiveBoards}
              </p>
              <button
                type="button"
                onClick={onOpenCreateBoard}
                className="px-4 py-2 text-xs font-semibold text-white bg-emerald-700 hover:bg-emerald-800 dark:bg-emerald-600 dark:hover:bg-emerald-500 rounded-lg transition-colors cursor-pointer"
              >
                {t.boardManager.newBoard}
              </button>
            </div>
          ) : (
            (() => {
              const renderColumnSection = (
                stack: DeckBoard['stacks'][number],
                stackIdx: number,
                zone: 'main' | 'group'
              ) => {
                const stackCards = visibleCards
                  .filter((c) => c.stackId === stack.id)
                  .sort((a, b) => a.order - b.order);

                const stackWipLimit = stack.wipLimit ?? 0;
                const hasWipSplit = stackWipLimit > 0;
                const clarifyIdSet = new Set(clarifyCardIds);
                const nonClarifyCards = hasWipSplit
                  ? stackCards.filter((c) => !clarifyIdSet.has(c.id))
                  : stackCards;
                const explicitClarifyCards = hasWipSplit
                  ? stackCards.filter((c) => clarifyIdSet.has(c.id))
                  : [];
                const activeCards = hasWipSplit
                  ? nonClarifyCards.slice(0, stackWipLimit)
                  : stackCards;
                const clarifyCards = hasWipSplit
                  ? [...nonClarifyCards.slice(stackWipLimit), ...explicitClarifyCards]
                  : [];
                const displayCards = hasWipSplit ? [...activeCards, ...clarifyCards] : stackCards;

                const isDropTarget = draggedStackId === null && dragOverStackId === stack.id;
                const isBeingDragged = draggedStackId === stack.id;
                const isEditingThisStack = editingStackId === stack.id;
                const stackHeaderSegId = segmentNumbers.stackHeaderIds.get(stack.id) ?? 0;
                const stackBodySegId = segmentNumbers.stackBodyIds.get(stack.id) ?? 0;
                const activeCardGapHere =
                  draggedCardId !== null &&
                  cardInsertSlot?.stackId === stack.id &&
                  cardInsertSlot.section === 'active'
                    ? cardInsertSlot.slot
                    : null;
                const clarifyCardGapHere =
                  draggedCardId !== null &&
                  cardInsertSlot?.stackId === stack.id &&
                  cardInsertSlot.section === 'clarify'
                    ? cardInsertSlot.slot
                    : null;

                return (
                  <React.Fragment key={stack.id}>
                    <section
                      onDragOver={(e) => {
                        e.preventDefault();
                        if (zone === 'group') e.stopPropagation();
                        if (draggedStackId !== null) {
                          const rect = e.currentTarget.getBoundingClientRect();
                          const candidate =
                            e.clientX - rect.left < rect.width / 2 ? stackIdx : stackIdx + 1;
                          const nextSlot = resolveValidStackSlot(zone, candidate, draggedStackId);
                          setStackInsertTarget(
                            nextSlot === null ? null : { zone, slot: nextSlot }
                          );
                          if (zone === 'group' && !dragOverGroupPanel) setDragOverGroupPanel(true);
                          if (zone === 'main' && dragOverGroupPanel) setDragOverGroupPanel(false);
                          if (dragOverStackId !== null) setDragOverStackId(null);
                        } else if (draggedCardId !== null) {
                          if (dragOverStackId !== stack.id) setDragOverStackId(stack.id);
                          const trailingSlot = resolveValidCardSlot(
                            activeCards,
                            activeCards.length,
                            draggedCardId
                          );
                          if (
                            cardInsertSlot?.stackId !== stack.id &&
                            trailingSlot !== null
                          ) {
                            setCardInsertSlot({
                              stackId: stack.id,
                              section: 'active',
                              slot: trailingSlot,
                            });
                          }
                        }
                      }}
                      onDragLeave={(e) => {
                        if (!e.currentTarget.contains(e.relatedTarget as Node | null)) {
                          if (dragOverStackId === stack.id) setDragOverStackId(null);
                          if (cardInsertSlot?.stackId === stack.id) setCardInsertSlot(null);
                        }
                      }}
                      onDrop={(e) =>
                        handleDropOnStack(
                          e,
                          stack.id,
                          stackIdx,
                          zone,
                          activeCards,
                          displayCards,
                          hasWipSplit
                        )
                      }
                      className={`${
                        zone === 'group'
                          ? 'w-[288px] shrink-0'
                          : 'flex-1 min-w-0 max-w-[600px]'
                      } rounded-lg border overflow-visible transition-all flex flex-col ${
                        isBeingDragged ? 'opacity-50' : ''
                      } ${
                        isDropTarget
                          ? 'bg-emerald-50/75 dark:bg-emerald-950/30 border-emerald-600 dark:border-emerald-500'
                          : 'bg-slate-100/80 dark:bg-[#141C26] border-slate-200 dark:border-slate-800'
                      }`}
                    >
                      {/* Two-row Column Header */}
                      <div
                        data-segment-id={stackHeaderSegId}
                        className={`bg-slate-100 dark:bg-[#17212E] border-b border-slate-200 dark:border-slate-800 rounded-t-[7px] px-3 py-2.5 flex flex-col gap-1.5 ${segOutline}`}
                      >
                        <SegmentBadge
                          id={stackHeaderSegId}
                          active={showSegmentOverlay}
                          position="tl"
                        />
                        {isEditingThisStack ? (
                          <form
                            onSubmit={(e) => {
                              e.preventDefault();
                              submitStackRename(stack.id);
                            }}
                            className="flex flex-col gap-1.5 flex-1 min-w-0"
                          >
                            <div className="flex items-center gap-1">
                              <input
                                type="text"
                                autoFocus
                                value={editingStackTitle}
                                onChange={(e) => setEditingStackTitle(e.target.value)}
                                className="w-full min-w-0 px-2 py-1 text-xs bg-white dark:bg-slate-900 border border-emerald-600 dark:border-emerald-500 rounded-sm text-slate-900 dark:text-slate-100 focus:outline-none"
                              />
                              <button
                                type="submit"
                                aria-label={t.stackManager.saveRename}
                                className="p-1 rounded-sm bg-emerald-700 hover:bg-emerald-800 dark:bg-emerald-600 dark:hover:bg-emerald-500 text-white shrink-0 cursor-pointer"
                              >
                                <Check className="w-3 h-3" />
                              </button>
                              <button
                                type="button"
                                onClick={() => setEditingStackId(null)}
                                aria-label={t.dialog.cancel}
                                className="p-1 rounded-sm text-slate-500 dark:text-slate-400 hover:bg-white dark:hover:bg-slate-800 shrink-0 cursor-pointer"
                              >
                                <X className="w-3 h-3" />
                              </button>
                            </div>
                            <div className="flex items-center justify-between gap-2">
                              <span className="text-[11px] text-slate-500 dark:text-slate-400 truncate">
                                {t.stackManager.wipLimitInput}
                              </span>
                              <input
                                type="number"
                                min={0}
                                max={99}
                                value={editingStackWipLimit}
                                onChange={(e) => setEditingStackWipLimit(e.target.value)}
                                placeholder="0"
                                title={t.stackManager.wipUnlimitedHint}
                                className="w-14 px-1.5 py-0.5 text-xs font-mono tabular-nums bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded-sm text-slate-900 dark:text-slate-100 focus:outline-none focus:border-emerald-600 dark:focus:border-emerald-500"
                              />
                            </div>
                          </form>
                        ) : (
                          <>
                            {/* Row 1: Full-width centered stack title with inline card/WIP count */}
                            <div
                              draggable
                              onDragStart={(e) => handleStackDragStart(e, stack.id)}
                              onDragEnd={clearAllDragStates}
                              title={t.stackManager.dragStackHint}
                              className="w-full cursor-grab active:cursor-grabbing"
                            >
                              <h3 className="text-sm font-semibold leading-snug text-center text-slate-900 dark:text-slate-100 break-words">
                                {stack.title}{' '}
                                <span className="font-mono text-xs font-medium text-slate-500 dark:text-slate-400 tabular-nums">
                                  ({stackCards.length}
                                  {stackWipLimit > 0 ? `/${stackWipLimit}` : ''})
                                </span>
                              </h3>
                            </div>

                            {/* Row 2: Column drag icon on left, vertical three-dots dropdown on right */}
                            <div className="flex items-center justify-between gap-1.5">
                              <div
                                draggable
                                onDragStart={(e) => handleStackDragStart(e, stack.id)}
                                onDragEnd={clearAllDragStates}
                                title={t.stackManager.dragStackHint}
                                className="flex items-center gap-1.5 text-slate-500 dark:text-slate-400 cursor-grab active:cursor-grabbing"
                              >
                                <Columns3 className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
                              </div>

                              <div
                                data-stack-menu-root="true"
                                className="relative shrink-0"
                              >
                                <button
                                  type="button"
                                  onClick={() =>
                                    setOpenStackMenuId((prev) =>
                                      prev === stack.id ? null : stack.id
                                    )
                                  }
                                  title={t.stackManager.columnMenu}
                                  aria-label={t.stackManager.columnMenu}
                                  aria-expanded={openStackMenuId === stack.id}
                                  aria-haspopup="menu"
                                  className="p-1 rounded-md text-slate-600 dark:text-slate-300 hover:bg-slate-200/70 dark:hover:bg-slate-800 transition-colors cursor-pointer"
                                >
                                  <MoreVertical className="w-3.5 h-3.5" />
                                </button>
                                {openStackMenuId === stack.id && (
                                  <div
                                    role="menu"
                                    className="absolute right-0 top-full mt-1 z-40 w-48 bg-white dark:bg-[#111821] border border-slate-200 dark:border-slate-800 rounded-lg shadow-xl py-1"
                                  >
                                    <button
                                      type="button"
                                      role="menuitem"
                                      onClick={() => {
                                        setOpenStackMenuId(null);
                                        onOpenCreateCard(stack.id);
                                      }}
                                      className="w-full px-3 py-1.5 text-left text-xs text-slate-800 dark:text-slate-100 hover:bg-slate-100 dark:hover:bg-slate-800 flex items-center gap-2 cursor-pointer"
                                    >
                                      <Plus className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
                                      <span>{t.board.addCard}</span>
                                    </button>
                                    <button
                                      type="button"
                                      role="menuitem"
                                      onClick={() => {
                                        setOpenStackMenuId(null);
                                        setEditingStackId(stack.id);
                                        setEditingStackTitle(stack.title);
                                        setEditingStackWipLimit(
                                          stack.wipLimit ? String(stack.wipLimit) : '0'
                                        );
                                      }}
                                      className="w-full px-3 py-1.5 text-left text-xs text-slate-800 dark:text-slate-100 hover:bg-slate-100 dark:hover:bg-slate-800 flex items-center gap-2 cursor-pointer"
                                    >
                                      <Pencil className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
                                      <span>{t.stackManager.editStack}</span>
                                    </button>
                                    {zone === 'group' ? (
                                      <button
                                        type="button"
                                        role="menuitem"
                                        onClick={() => {
                                          setOpenStackMenuId(null);
                                          onUnparkStack(stack.id);
                                        }}
                                        className="w-full px-3 py-1.5 text-left text-xs text-slate-800 dark:text-slate-100 hover:bg-slate-100 dark:hover:bg-slate-800 flex items-center gap-2 cursor-pointer"
                                      >
                                        <PanelRightOpen
                                          className="w-3.5 h-3.5 shrink-0"
                                          aria-hidden="true"
                                        />
                                        <span>{t.stackManager.restoreColumnToBoard}</span>
                                      </button>
                                    ) : (
                                      <button
                                        type="button"
                                        role="menuitem"
                                        onClick={() => {
                                          setOpenStackMenuId(null);
                                          onParkStack(stack.id);
                                        }}
                                        className="w-full px-3 py-1.5 text-left text-xs text-slate-800 dark:text-slate-100 hover:bg-slate-100 dark:hover:bg-slate-800 flex items-center gap-2 cursor-pointer"
                                      >
                                        <PanelRightClose
                                          className="w-3.5 h-3.5 shrink-0"
                                          aria-hidden="true"
                                        />
                                        <span>{t.stackManager.parkColumnInGroup}</span>
                                      </button>
                                    )}
                                    <div className="my-1 border-t border-slate-100 dark:border-slate-800" />
                                    <button
                                      type="button"
                                      role="menuitem"
                                      onClick={() => {
                                        setOpenStackMenuId(null);
                                        onDeleteStack(stack.id);
                                      }}
                                      className="w-full px-3 py-1.5 text-left text-xs text-rose-600 dark:text-rose-400 hover:bg-rose-50 dark:hover:bg-rose-950/30 flex items-center gap-2 cursor-pointer"
                                    >
                                      <Trash2 className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
                                      <span>{t.stackManager.deleteStack}</span>
                                    </button>
                                  </div>
                                )}
                              </div>
                            </div>
                          </>
                        )}
                      </div>

                      <div
                        data-segment-id={stackBodySegId}
                        className={`p-3 flex-1 flex flex-col gap-3 overflow-y-auto ${segOutline}`}
                      >
                        <SegmentBadge
                          id={stackBodySegId}
                          active={showSegmentOverlay}
                          position="br"
                        />

                        {(() => {
                          const renderCardRow = (
                            card: DeckCard,
                            localIdx: number,
                            section: 'active' | 'clarify',
                            sectionCards: DeckCard[],
                            sectionGapSlot: number | null
                          ) => {
                            const dueState = getDueStatus(card.duedate);
                            const isExpanded = expandedCardId === card.id;
                            const isCardBeingDragged = draggedCardId === card.id;

                            return (
                              <React.Fragment key={card.id}>
                                <article
                                  ref={(el) => {
                                    if (el) {
                                      cardRefs.current.set(card.id, el);
                                    } else {
                                      cardRefs.current.delete(card.id);
                                    }
                                  }}
                                  draggable
                                  onDragStart={(e) => handleCardDragStart(e, card.id)}
                                  onDragEnd={clearAllDragStates}
                                  onDragOver={(e) => {
                                    e.preventDefault();
                                    if (draggedStackId !== null) return;
                                    e.stopPropagation();
                                    if (draggedCardId === null) return;
                                    const rect = e.currentTarget.getBoundingClientRect();
                                    const candidate =
                                      e.clientY - rect.top < rect.height / 2
                                        ? localIdx
                                        : localIdx + 1;
                                    const nextSlot = resolveValidCardSlot(
                                      sectionCards,
                                      candidate,
                                      draggedCardId
                                    );
                                    setCardInsertSlot(
                                      nextSlot === null
                                        ? null
                                        : { stackId: stack.id, section, slot: nextSlot }
                                    );
                                    if (dragOverStackId !== stack.id) {
                                      setDragOverStackId(stack.id);
                                    }
                                  }}
                                  onDrop={(e) =>
                                    handleDropOnCard(
                                      e,
                                      stack.id,
                                      stackIdx,
                                      zone,
                                      section,
                                      card.id,
                                      localIdx,
                                      activeCards,
                                      displayCards,
                                      hasWipSplit
                                    )
                                  }
                                  onClick={() => handleCardSingleClick(card.id)}
                                  onDoubleClick={(e) => {
                                    e.preventDefault();
                                    handleCardDoubleClick(card);
                                  }}
                                  onContextMenu={(e) => {
                                    e.preventDefault();
                                    e.stopPropagation();
                                    setOpenStackMenuId(null);
                                    setCardContextMenu({
                                      card,
                                      x: Math.min(e.clientX, window.innerWidth - 236),
                                      y: Math.min(e.clientY, window.innerHeight - 280),
                                    });
                                  }}
                                  title={t.board.cardClickHint}
                                  className={`group bg-white dark:bg-[#111821] border rounded-lg overflow-hidden transition-colors cursor-pointer select-none outline-none focus:outline-none ${
                                    isCardBeingDragged ? 'opacity-50' : ''
                                  } ${
                                    isExpanded
                                      ? 'border-emerald-600 dark:border-emerald-500'
                                      : 'border-slate-200 dark:border-slate-800 hover:border-emerald-600 dark:hover:border-emerald-500'
                                  }`}
                                >
                                  {/* Always-visible Card Header */}
                                  <div
                                    data-segment-id={segmentNumbers.cardHeaderIds.get(card.id)}
                                    className={`bg-slate-50 dark:bg-[#17212E] px-2.5 py-[11px] flex items-start gap-1.5 ${segOutline} ${
                                      isExpanded ||
                                      card.labels.length > 0 ||
                                      Boolean(card.duedate)
                                        ? 'border-b border-slate-200 dark:border-slate-800'
                                        : ''
                                    }`}
                                  >
                                    <SegmentBadge
                                      id={segmentNumbers.cardHeaderIds.get(card.id) ?? 0}
                                      active={showSegmentOverlay}
                                      position="tl"
                                    />
                                    {isExpanded ? (
                                      <ChevronDown
                                        className="w-3.5 h-3.5 text-slate-500 dark:text-slate-400 shrink-0 mt-0.5"
                                        aria-hidden="true"
                                      />
                                    ) : (
                                      <ChevronRight
                                        className="w-3.5 h-3.5 text-slate-500 dark:text-slate-400 shrink-0 mt-0.5"
                                        aria-hidden="true"
                                      />
                                    )}
                                    <h4 className="text-[13px] font-semibold leading-snug text-slate-900 dark:text-slate-100 break-words min-w-0 flex-1">
                                      {card.title}
                                    </h4>
                                    <div
                                      className="flex items-center gap-0.5 shrink-0"
                                      onClick={(e) => e.stopPropagation()}
                                      onDoubleClick={(e) => e.stopPropagation()}
                                    >
                                      <button
                                        type="button"
                                        onClick={() => {
                                          setCardContextMenu(null);
                                          onOpenEditCard(card);
                                        }}
                                        title={t.dialog.editTitle}
                                        aria-label={t.dialog.editTitle}
                                        className="p-1 rounded-sm text-slate-500 dark:text-slate-400 hover:bg-slate-200/70 dark:hover:bg-slate-800 hover:text-slate-900 dark:hover:text-slate-100 transition-colors cursor-pointer outline-none focus:outline-none"
                                      >
                                        <Pencil className="w-3 h-3" />
                                      </button>
                                    </div>
                                  </div>

                                  {/* Always-visible Nextcloud Deck Tags strip positioned directly ABOVE the Due Date */}
                                  {card.labels.length > 0 && (
                                    <div
                                      className={`px-2.5 pt-2 ${
                                        card.duedate ? 'pb-1' : 'pb-[11px]'
                                      } flex flex-wrap items-center gap-1 bg-white dark:bg-[#111821] ${
                                        !card.duedate && isExpanded
                                          ? 'border-b border-slate-100 dark:border-slate-800'
                                          : ''
                                      }`}
                                    >
                                      {card.labels.map((label) => {
                                        const cleanHex = label.color.replace('#', '');
                                        const r = Number.parseInt(cleanHex.slice(0, 2), 16) / 255;
                                        const g = Number.parseInt(cleanHex.slice(2, 4), 16) / 255;
                                        const b = Number.parseInt(cleanHex.slice(4, 6), 16) / 255;
                                        const lum =
                                          cleanHex.length === 6
                                            ? 0.299 * r + 0.587 * g + 0.114 * b
                                            : 0.4;
                                        const fgColor = lum > 0.62 ? '#0F172A' : '#FFFFFF';
                                        return (
                                          <span
                                            key={label.id}
                                            style={{
                                              backgroundColor: label.color,
                                              color: fgColor,
                                            }}
                                            className="inline-flex items-center px-1.5 py-0.5 text-[10px] font-semibold leading-tight rounded-xs"
                                          >
                                            {label.title}
                                          </span>
                                        );
                                      })}
                                    </div>
                                  )}

                                  {/* Always-visible Due Date strip positioned directly BELOW the Tags */}
                                  {card.duedate && (
                                    <div
                                      className={`px-2.5 ${
                                        card.labels.length > 0 ? 'pt-0.5 pb-[9px]' : 'py-[9px]'
                                      } flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] font-mono tabular-nums bg-white dark:bg-[#111821] ${
                                        isExpanded
                                          ? 'border-b border-slate-100 dark:border-slate-800'
                                          : ''
                                      }`}
                                    >
                                      <span
                                        className={`inline-flex items-center gap-1 ${
                                          dueState === 'overdue'
                                            ? 'text-rose-600 dark:text-rose-400 font-semibold'
                                            : dueState === 'soon'
                                              ? 'text-amber-600 dark:text-amber-400 font-semibold'
                                              : 'text-slate-500 dark:text-slate-400'
                                        }`}
                                      >
                                        <Calendar className="w-3 h-3 shrink-0" aria-hidden="true" />
                                        <span>
                                          {dueState === 'overdue'
                                            ? `${t.board.overdue} ${formatCardDateTime(card.duedate, language)}`
                                            : `${t.board.duePrefix}: ${formatCardDateTime(card.duedate, language)}`}
                                        </span>
                                      </span>
                                    </div>
                                  )}

                                  {/* Expanded Card Description */}
                                  {isExpanded && (
                                    <div
                                      data-segment-id={segmentNumbers.cardBodyIds.get(card.id)}
                                      className={`px-3 py-[15px] space-y-2.5 ${segOutline}`}
                                    >
                                      <SegmentBadge
                                        id={segmentNumbers.cardBodyIds.get(card.id) ?? 0}
                                        active={showSegmentOverlay}
                                        position="br"
                                      />
                                      {card.description ? (
                                        markdownPlugin?.enabled ? (
                                          <PangoMarkdownPreview markdown={card.description} />
                                        ) : (
                                          <p className="text-xs text-slate-700 dark:text-slate-300 whitespace-pre-wrap font-mono">
                                            {card.description}
                                          </p>
                                        )
                                      ) : (
                                        <p className="text-xs italic text-slate-400 dark:text-slate-500">
                                          {t.board.noDescription}
                                        </p>
                                      )}

                                      <div className="pt-2 border-t border-slate-100 dark:border-slate-800 flex items-center justify-end gap-2 text-[11px] text-slate-500 dark:text-slate-400">
                                        <span className="inline-flex items-center gap-1 font-mono text-slate-400 dark:text-slate-500 shrink-0">
                                          <User className="w-3 h-3" aria-hidden="true" />
                                          <span>{card.assignee}</span>
                                        </span>
                                      </div>
                                    </div>
                                  )}
                                </article>
                                {sectionGapSlot === localIdx + 1 && (
                                  <div
                                    onDragOver={(e) => {
                                      e.preventDefault();
                                      e.stopPropagation();
                                      setCardInsertSlot({
                                        stackId: stack.id,
                                        section,
                                        slot: localIdx + 1,
                                      });
                                    }}
                                    onDrop={(e) =>
                                      handleDropOnCardGap(
                                        e,
                                        stack.id,
                                        section,
                                        localIdx + 1,
                                        activeCards,
                                        displayCards,
                                        hasWipSplit
                                      )
                                    }
                                    className="h-7 rounded-lg border-2 border-dashed border-emerald-600 dark:border-emerald-500 bg-emerald-600/12 dark:bg-emerald-500/15 transition-all"
                                    aria-hidden="true"
                                  />
                                )}
                              </React.Fragment>
                            );
                          };

                          return (
                            <>
                              {/* Upper Active WIP Zone (neutral column background) */}
                              <div
                                onDragOver={(e) => {
                                  if (draggedCardId === null) return;
                                  e.preventDefault();
                                  e.stopPropagation();
                                  if (dragOverStackId !== stack.id) setDragOverStackId(stack.id);
                                  const trailingSlot = resolveValidCardSlot(
                                    activeCards,
                                    activeCards.length,
                                    draggedCardId
                                  );
                                  if (
                                    (cardInsertSlot?.stackId !== stack.id ||
                                      cardInsertSlot.section !== 'active') &&
                                    trailingSlot !== null
                                  ) {
                                    setCardInsertSlot({
                                      stackId: stack.id,
                                      section: 'active',
                                      slot: trailingSlot,
                                    });
                                  }
                                }}
                                onDrop={(e) => {
                                  if (draggedCardId === null) return;
                                  const slot =
                                    cardInsertSlot?.stackId === stack.id &&
                                    cardInsertSlot.section === 'active'
                                      ? cardInsertSlot.slot
                                      : activeCards.length;
                                  handleDropOnCardGap(
                                    e,
                                    stack.id,
                                    'active',
                                    slot,
                                    activeCards,
                                    displayCards,
                                    hasWipSplit
                                  );
                                }}
                                className={`space-y-2 ${hasWipSplit ? 'min-h-[64px]' : 'min-h-[120px] flex-1'}`}
                              >
                                {activeCards.length === 0 ? (
                                  activeCardGapHere === 0 ? (
                                    <div
                                      onDragOver={(e) => {
                                        e.preventDefault();
                                        e.stopPropagation();
                                        setCardInsertSlot({
                                          stackId: stack.id,
                                          section: 'active',
                                          slot: 0,
                                        });
                                      }}
                                      onDrop={(e) =>
                                        handleDropOnCardGap(
                                          e,
                                          stack.id,
                                          'active',
                                          0,
                                          activeCards,
                                          displayCards,
                                          hasWipSplit
                                        )
                                      }
                                      className="h-10 rounded-lg border-2 border-dashed border-emerald-600 dark:border-emerald-500 bg-emerald-600/12 dark:bg-emerald-500/15 transition-all"
                                      aria-hidden="true"
                                    />
                                  ) : (
                                    <div className="py-6 text-center text-xs text-slate-400 dark:text-slate-500 border border-dashed border-slate-300 dark:border-slate-700 rounded-md">
                                      {t.board.emptyStack}
                                    </div>
                                  )
                                ) : (
                                  <>
                                    {activeCardGapHere === 0 && (
                                      <div
                                        onDragOver={(e) => {
                                          e.preventDefault();
                                          e.stopPropagation();
                                          setCardInsertSlot({
                                            stackId: stack.id,
                                            section: 'active',
                                            slot: 0,
                                          });
                                        }}
                                        onDrop={(e) =>
                                          handleDropOnCardGap(
                                            e,
                                            stack.id,
                                            'active',
                                            0,
                                            activeCards,
                                            displayCards,
                                            hasWipSplit
                                          )
                                        }
                                        className="h-7 rounded-lg border-2 border-dashed border-emerald-600 dark:border-emerald-500 bg-emerald-600/12 dark:bg-emerald-500/15 transition-all"
                                        aria-hidden="true"
                                      />
                                    )}
                                    {activeCards.map((card, cardIdx) =>
                                      renderCardRow(
                                        card,
                                        cardIdx,
                                        'active',
                                        activeCards,
                                        activeCardGapHere
                                      )
                                    )}
                                  </>
                                )}
                              </div>

                              {/* Split Lower Section at WIP Threshold: "Zu klären" (color-highlighted) */}
                              {hasWipSplit && (
                                <div
                                  onDragOver={(e) => {
                                    if (draggedCardId === null) return;
                                    e.preventDefault();
                                    e.stopPropagation();
                                    if (dragOverStackId !== stack.id) setDragOverStackId(stack.id);
                                    const trailingSlot = resolveValidCardSlot(
                                      clarifyCards,
                                      clarifyCards.length,
                                      draggedCardId
                                    );
                                    if (
                                      (cardInsertSlot?.stackId !== stack.id ||
                                        cardInsertSlot.section !== 'clarify') &&
                                      trailingSlot !== null
                                    ) {
                                      setCardInsertSlot({
                                        stackId: stack.id,
                                        section: 'clarify',
                                        slot: trailingSlot,
                                      });
                                    }
                                  }}
                                  onDrop={(e) => {
                                    if (draggedCardId === null) return;
                                    const slot =
                                      cardInsertSlot?.stackId === stack.id &&
                                      cardInsertSlot.section === 'clarify'
                                        ? cardInsertSlot.slot
                                        : clarifyCards.length;
                                    handleDropOnCardGap(
                                      e,
                                      stack.id,
                                      'clarify',
                                      slot,
                                      activeCards,
                                      displayCards,
                                      true
                                    );
                                  }}
                                  className={`mt-1 rounded-lg border p-2.5 flex flex-col gap-2 transition-colors ${
                                    clarifyCardGapHere !== null
                                      ? 'bg-amber-100/90 dark:bg-amber-950/50 border-amber-500 dark:border-amber-500'
                                      : clarifyCards.length > 0
                                        ? 'bg-amber-50/90 dark:bg-amber-950/35 border-amber-400/80 dark:border-amber-600/70'
                                        : 'bg-amber-50/45 dark:bg-amber-950/15 border-dashed border-amber-300/80 dark:border-amber-700/60'
                                  }`}
                                >
                                  <div className="flex items-center justify-between gap-2 pb-1.5 border-b border-amber-300/70 dark:border-amber-700/50">
                                    <div className="flex items-center gap-1.5 text-xs font-semibold text-amber-800 dark:text-amber-400">
                                      <AlertTriangle
                                        className="w-3.5 h-3.5 shrink-0"
                                        aria-hidden="true"
                                      />
                                      <span>{t.board.clarifyTitle}</span>
                                    </div>
                                    {clarifyCards.length > 0 && (
                                      <span className="font-mono text-[11px] font-semibold tabular-nums px-1.5 py-0.5 rounded-sm bg-amber-200/80 dark:bg-amber-900/60 text-amber-900 dark:text-amber-200">
                                        {clarifyCards.length}
                                      </span>
                                    )}
                                  </div>

                                  <div className="space-y-2 min-h-[44px]">
                                    {clarifyCards.length === 0 ? (
                                      clarifyCardGapHere === 0 ? (
                                        <div
                                          onDragOver={(e) => {
                                            e.preventDefault();
                                            e.stopPropagation();
                                            setCardInsertSlot({
                                              stackId: stack.id,
                                              section: 'clarify',
                                              slot: 0,
                                            });
                                          }}
                                          onDrop={(e) =>
                                            handleDropOnCardGap(
                                              e,
                                              stack.id,
                                              'clarify',
                                              0,
                                              activeCards,
                                              displayCards,
                                              true
                                            )
                                          }
                                          className="h-9 rounded-lg border-2 border-dashed border-amber-500 bg-amber-500/15 transition-all"
                                          aria-hidden="true"
                                        />
                                      ) : (
                                        <p className="py-2.5 text-center text-[11px] italic text-amber-800/75 dark:text-amber-400/70">
                                          {t.board.clarifyDropHint}
                                        </p>
                                      )
                                    ) : (
                                      <>
                                        {clarifyCardGapHere === 0 && (
                                          <div
                                            onDragOver={(e) => {
                                              e.preventDefault();
                                              e.stopPropagation();
                                              setCardInsertSlot({
                                                stackId: stack.id,
                                                section: 'clarify',
                                                slot: 0,
                                              });
                                            }}
                                            onDrop={(e) =>
                                              handleDropOnCardGap(
                                                e,
                                                stack.id,
                                                'clarify',
                                                0,
                                                activeCards,
                                                displayCards,
                                                true
                                              )
                                            }
                                            className="h-7 rounded-lg border-2 border-dashed border-amber-500 bg-amber-500/15 transition-all"
                                            aria-hidden="true"
                                          />
                                        )}
                                        {clarifyCards.map((card, cIdx) =>
                                          renderCardRow(
                                            card,
                                            cIdx,
                                            'clarify',
                                            clarifyCards,
                                            clarifyCardGapHere
                                          )
                                        )}
                                      </>
                                    )}
                                  </div>
                                </div>
                              )}
                            </>
                          );
                        })()}
                      </div>
                    </section>
                    {draggedStackId !== null &&
                      stackInsertTarget?.zone === zone &&
                      stackInsertTarget.slot === stackIdx + 1 && (
                        <div
                          onDragOver={(e) => {
                            e.preventDefault();
                            e.stopPropagation();
                            setStackInsertTarget({ zone, slot: stackIdx + 1 });
                          }}
                          onDrop={(e) => handleDropOnStackGap(e, zone, stackIdx + 1)}
                          className="w-14 shrink-0 rounded-lg border-2 border-dashed border-emerald-600 dark:border-emerald-500 bg-emerald-600/12 dark:bg-emerald-500/15 transition-all"
                          aria-hidden="true"
                        />
                      )}
                  </React.Fragment>
                );
              };

              const groupWidthClass =
                parkedStacks.length === 0
                  ? 'w-[min(32vw,400px)] min-w-[240px] max-w-[400px]'
                  : parkedStacks.length === 1
                    ? 'w-[320px]'
                    : 'w-[560px] xl:w-[624px]';

              return (
                <div data-segment-id="5" className={`flex-1 flex min-h-0 ${segOutline}`}>
                  <SegmentBadge id={5} active={showSegmentOverlay} position="br" />
                  <div className="flex-1 min-w-0 p-4 overflow-x-auto overflow-y-auto">
                    <div className="flex items-stretch justify-center gap-3 w-full h-full">
                      {mainStacks.length === 0 && parkedStacks.length > 0 && (
                        <div
                          onDragOver={(e) => {
                            e.preventDefault();
                            setStackInsertTarget({ zone: 'main', slot: 0 });
                          }}
                          onDrop={(e) => handleDropOnStackGap(e, 'main', 0)}
                          className="flex-1 max-w-[460px] self-center py-12 px-6 rounded-lg border-2 border-dashed border-slate-300 dark:border-slate-700 text-center text-xs text-slate-400 dark:text-slate-500"
                        >
                          {t.stackManager.restoreColumnToBoard}
                        </div>
                      )}
                      {draggedStackId !== null &&
                        stackInsertTarget?.zone === 'main' &&
                        stackInsertTarget.slot === 0 &&
                        mainStacks.length > 0 && (
                          <div
                            onDragOver={(e) => {
                              e.preventDefault();
                              setStackInsertTarget({ zone: 'main', slot: 0 });
                            }}
                            onDrop={(e) => handleDropOnStackGap(e, 'main', 0)}
                            className="w-14 shrink-0 rounded-lg border-2 border-dashed border-emerald-600 dark:border-emerald-500 bg-emerald-600/12 dark:bg-emerald-500/15 transition-all"
                            aria-hidden="true"
                          />
                        )}
                      {mainStacks.map((stack, stackIdx) =>
                        renderColumnSection(stack, stackIdx, 'main')
                      )}
                    </div>
                  </div>

                  {/* Right Collapsible Kanban Column Group Sidebar (collapsed by default; horizontal side-by-side columns) */}
                  {groupSidebarOpen && (
                    <aside
                      data-segment-id={segmentNumbers.groupSidebarSegId}
                      onDragOver={(e) => {
                        if (draggedStackId !== null) {
                          e.preventDefault();
                          if (!dragOverGroupPanel) setDragOverGroupPanel(true);
                          if (parkedStacks.length === 0) {
                            setStackInsertTarget({ zone: 'group', slot: 0 });
                          }
                        }
                      }}
                      onDragLeave={(e) => {
                        if (!e.currentTarget.contains(e.relatedTarget as Node | null)) {
                          setDragOverGroupPanel(false);
                          if (stackInsertTarget?.zone === 'group') {
                            setStackInsertTarget(null);
                          }
                        }
                      }}
                      onDrop={(e) => handleDropOnGroupPanel(e)}
                      className={`${groupWidthClass} ml-auto shrink-0 border-l transition-all flex flex-col min-h-0 ${segOutline} ${
                        dragOverGroupPanel
                          ? 'bg-emerald-50/75 dark:bg-emerald-950/30 border-l-2 border-dashed border-emerald-600 dark:border-emerald-500'
                          : 'bg-white dark:bg-[#111821] border-slate-200 dark:border-slate-800'
                      }`}
                    >
                      <SegmentBadge
                        id={segmentNumbers.groupSidebarSegId}
                        active={showSegmentOverlay}
                        position="tr"
                      />

                      <div className="flex-1 overflow-x-auto overflow-y-hidden p-4 flex flex-row items-stretch gap-3 min-h-0">
                        {parkedStacks.length === 0 ? (
                          <div className="flex-1 self-center py-8 px-3 rounded-md border-2 border-dashed border-slate-300 dark:border-slate-700 text-center text-xs text-slate-400 dark:text-slate-500">
                            {t.stackManager.dropColumnHere}
                          </div>
                        ) : (
                          <>
                            {draggedStackId !== null &&
                              stackInsertTarget?.zone === 'group' &&
                              stackInsertTarget.slot === 0 && (
                                <div
                                  onDragOver={(e) => {
                                    e.preventDefault();
                                    e.stopPropagation();
                                    setStackInsertTarget({ zone: 'group', slot: 0 });
                                  }}
                                  onDrop={(e) => handleDropOnStackGap(e, 'group', 0)}
                                  className="w-14 shrink-0 rounded-lg border-2 border-dashed border-emerald-600 dark:border-emerald-500 bg-emerald-600/12 dark:bg-emerald-500/15 transition-all"
                                  aria-hidden="true"
                                />
                              )}
                            {parkedStacks.map((stack, stackIdx) =>
                              renderColumnSection(stack, stackIdx, 'group')
                            )}
                          </>
                        )}
                      </div>
                    </aside>
                  )}
                </div>
              );
            })()
          )}
        </div>
      </div>

      {/* Right-Click Context Menu for Cards (Move to Board / Move to Column / Edit) */}
      {cardContextMenu && (
        <div
          data-card-context-menu="true"
          role="menu"
          style={{
            left: Math.max(8, cardContextMenu.x),
            top: Math.max(8, cardContextMenu.y),
          }}
          className="fixed z-50 w-56 bg-white dark:bg-[#111821] border border-slate-200 dark:border-slate-800 rounded-lg shadow-xl py-1 text-xs"
        >
          {otherActiveBoards.length > 0 && (
            <div className="py-1">
              <p className="px-3 py-1 text-[10px] font-semibold uppercase tracking-wider text-slate-400 dark:text-slate-500">
                {t.board.moveToBoard}
              </p>
              {otherActiveBoards.map((targetBoard) => (
                <button
                  key={targetBoard.id}
                  type="button"
                  role="menuitem"
                  onClick={() => {
                    const cardId = cardContextMenu.card.id;
                    setCardContextMenu(null);
                    onMoveCardToBoard(cardId, targetBoard.id);
                  }}
                  className="w-full px-3 py-1.5 text-left flex items-center gap-2 text-slate-800 dark:text-slate-100 hover:bg-emerald-50 dark:hover:bg-emerald-950/50 hover:text-emerald-800 dark:hover:text-emerald-300 transition-colors cursor-pointer"
                >
                  <LayoutGrid
                    className="w-3.5 h-3.5 shrink-0"
                    style={{ color: targetBoard.color }}
                    aria-hidden="true"
                  />
                  <span className="truncate">{targetBoard.title}</span>
                </button>
              ))}
            </div>
          )}

          {sortedStacks.filter((s) => s.id !== cardContextMenu.card.stackId).length > 0 && (
            <div
              className={`py-1 ${
                otherActiveBoards.length > 0
                  ? 'border-t border-slate-100 dark:border-slate-800'
                  : ''
              }`}
            >
              <p className="px-3 py-1 text-[10px] font-semibold uppercase tracking-wider text-slate-400 dark:text-slate-500">
                {t.board.moveToColumn}
              </p>
              {sortedStacks
                .filter((s) => s.id !== cardContextMenu.card.stackId)
                .map((targetStack) => (
                  <button
                    key={targetStack.id}
                    type="button"
                    role="menuitem"
                    onClick={() => {
                      const cardId = cardContextMenu.card.id;
                      setCardContextMenu(null);
                      onMoveCard(cardId, targetStack.id);
                    }}
                    className="w-full px-3 py-1.5 text-left flex items-center gap-2 text-slate-800 dark:text-slate-100 hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors cursor-pointer"
                  >
                    <Columns3 className="w-3.5 h-3.5 shrink-0 opacity-75" aria-hidden="true" />
                    <span className="truncate">{targetStack.title}</span>
                  </button>
                ))}
            </div>
          )}

          {(() => {
            const card = cardContextMenu.card;
            const currentStack = sortedStacks.find((s) => s.id === card.stackId);
            const wipLim = currentStack?.wipLimit ?? 0;
            if (wipLim <= 0) return null;
            const colCards = visibleCards
              .filter((c) => c.stackId === card.stackId)
              .sort((a, b) => a.order - b.order);
            const nonClarify = colCards.filter((c) => !clarifyCardIds.includes(c.id));
            const activeIds = new Set(nonClarify.slice(0, wipLim).map((c) => c.id));
            const inClarify = !activeIds.has(card.id);
            return (
              <>
                <div className="my-1 border-t border-slate-100 dark:border-slate-800" />
                <button
                  type="button"
                  role="menuitem"
                  onClick={() => {
                    setCardContextMenu(null);
                    if (inClarify) {
                      onMoveCard(card.id, card.stackId, 0, false);
                    } else {
                      onMoveCard(card.id, card.stackId, colCards.length, true);
                    }
                  }}
                  className="w-full px-3 py-1.5 text-left flex items-center gap-2 text-amber-800 dark:text-amber-400 hover:bg-amber-500/15 transition-colors cursor-pointer"
                >
                  <AlertTriangle className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
                  <span>{inClarify ? t.board.moveToActiveWip : t.board.moveToClarify}</span>
                </button>
              </>
            );
          })()}

          <div className="my-1 border-t border-slate-100 dark:border-slate-800" />
          <button
            type="button"
            role="menuitem"
            onClick={() => {
              const card = cardContextMenu.card;
              setCardContextMenu(null);
              onOpenEditCard(card);
            }}
            className="w-full px-3 py-1.5 text-left flex items-center gap-2 text-slate-800 dark:text-slate-100 hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors cursor-pointer"
          >
            <Pencil className="w-3.5 h-3.5 shrink-0 opacity-75" aria-hidden="true" />
            <span>{t.dialog.editTitle}</span>
          </button>
        </div>
      )}

      {/* Floating Segment Overlay HUD Banner toggled via Ctrl+Alt+Shift+N */}
      {showSegmentOverlay && (
        <div
          role="status"
          className="fixed bottom-12 left-1/2 -translate-x-1/2 z-50 pointer-events-none px-4 py-1.5 bg-slate-900/95 border border-amber-500 text-white text-xs font-mono shadow-lg rounded-md"
        >
          {t.board.segmentOverlayHint} · #{1}–#{segmentNumbers.total}
        </div>
      )}

      {/* Interactive Cinnamon Panel Preview Bar */}
      {showCinnamonPanel && (
        <div className="border-t border-slate-800 bg-[#0B1117] text-slate-200 px-4 h-10 flex items-center justify-between text-xs select-none">
          <div className="flex items-center gap-3">
            <span className="font-semibold tracking-tight text-emerald-400">Linux Mint 22.3</span>
            <span className="text-slate-600" aria-hidden="true">
              |
            </span>
            <span className="text-slate-400 hidden sm:inline">Cinnamon Panel (applet.js)</span>
          </div>

          <button
            type="button"
            onClick={() => setWindowMinimized((prev) => !prev)}
            title={t.panel.appletTooltip}
            className={`inline-flex items-center gap-2 px-3 py-1 rounded-sm transition-colors cursor-pointer ${
              windowMinimized
                ? 'bg-transparent hover:bg-slate-800 text-slate-300'
                : 'bg-emerald-600/20 border border-emerald-500/60 text-white'
            }`}
          >
            <LayoutGrid className="w-3.5 h-3.5 text-emerald-400" aria-hidden="true" />
            <span className="font-medium">Deck Kanban</span>
            <span className="font-mono tabular-nums text-slate-400">
              {totalOpenCards} {t.panel.openCards}
            </span>
            <span className="hidden md:inline text-slate-500">· {t.panel.clickToToggle}</span>
          </button>
        </div>
      )}
    </div>
  );
}
