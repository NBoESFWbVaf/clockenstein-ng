import React, { useCallback, useEffect, useState } from 'react';
import { RotateCcw, X } from 'lucide-react';
import { INITIAL_GOA_ACCOUNT, INITIAL_PLUGINS } from '../data/deckInitialData';
import { TRANSLATIONS } from '../i18n/deckTranslations';
import type {
  AppletPlugin,
  DeckBoard,
  DeckCard,
  DeckLabel,
  GoaAccountInfo,
  GoaConnectionState,
  LanguageCode,
  ThemeMode,
} from '../types/deck';
import { BoardModal } from './deck/BoardModal';
import { BoardWorkspace } from './deck/BoardWorkspace';
import { CardModal } from './deck/CardModal';
import { PluginManagerView } from './deck/PluginManagerView';

interface DeckWorkspaceProps {
  boards: DeckBoard[];
  onChangeBoards: React.Dispatch<React.SetStateAction<DeckBoard[]>>;
  resolvedTheme: ThemeMode;
  onToggleTheme: (next: ThemeMode) => void;
  sidebarPortalTarget?: HTMLElement | null;
  onCloseMobileSidebar?: () => void;
}

const DECK_PLUGINS_KEY = 'clockenstein_deck_plugins_v1';
const DECK_GROUPED_KEY = 'clockenstein_deck_grouped_v1';
const DECK_CLARIFY_KEY = 'clockenstein_deck_clarify_v1';

function loadJson<T>(key: string, fallback: () => T): T {
  try {
    const raw = window.localStorage.getItem(key);
    if (!raw) return fallback();
    return JSON.parse(raw) as T;
  } catch {
    return fallback();
  }
}

export const DeckWorkspace: React.FC<DeckWorkspaceProps> = ({
  boards,
  onChangeBoards,
  resolvedTheme,
  onToggleTheme,
  sidebarPortalTarget,
  onCloseMobileSidebar,
}) => {
  const [subView, setSubView] = useState<'board' | 'plugins'>('board');
  const [language, setLanguage] = useState<LanguageCode>('de');
  const [activeBoardId, setActiveBoardId] = useState<number>(() => boards[0]?.id ?? 101);
  const [connectionState, setConnectionState] = useState<GoaConnectionState>('connected');
  const [goaAccount, setGoaAccount] = useState<GoaAccountInfo>(INITIAL_GOA_ACCOUNT);
  const [plugins, setPlugins] = useState<AppletPlugin[]>(() =>
    loadJson(DECK_PLUGINS_KEY, () => INITIAL_PLUGINS)
  );
  const [groupedStackIdsByBoard, setGroupedStackIdsByBoard] = useState<Record<number, number[]>>(
    () => loadJson(DECK_GROUPED_KEY, () => ({}))
  );
  const [clarifyCardIds, setClarifyCardIds] = useState<number[]>(() =>
    loadJson(DECK_CLARIFY_KEY, () => [])
  );

  const [modalState, setModalState] = useState<{
    open: boolean;
    card: DeckCard | null;
    defaultStackId: number;
  }>({ open: false, card: null, defaultStackId: 10 });

  const [boardModalState, setBoardModalState] = useState<{
    open: boolean;
    board: DeckBoard | null;
  }>({ open: false, board: null });

  const [toast, setToast] = useState<{
    title: string;
    body?: string;
    actionLabel?: string;
    onAction?: () => void;
  } | null>(null);

  const t = TRANSLATIONS[language];

  useEffect(() => {
    try {
      window.localStorage.setItem(DECK_PLUGINS_KEY, JSON.stringify(plugins));
    } catch {
      // Ignore storage quota errors
    }
  }, [plugins]);

  useEffect(() => {
    try {
      window.localStorage.setItem(DECK_GROUPED_KEY, JSON.stringify(groupedStackIdsByBoard));
    } catch {
      // Ignore storage quota errors
    }
  }, [groupedStackIdsByBoard]);

  useEffect(() => {
    try {
      window.localStorage.setItem(DECK_CLARIFY_KEY, JSON.stringify(clarifyCardIds));
    } catch {
      // Ignore storage quota errors
    }
  }, [clarifyCardIds]);

  // Keep activeBoardId valid if boards change (e.g. after reset or deletion)
  useEffect(() => {
    if (!boards.some((b) => b.id === activeBoardId) && boards.length > 0) {
      setActiveBoardId(boards[0].id);
    }
  }, [boards, activeBoardId]);

  const showToast = useCallback(
    (title: string, body?: string, actionLabel?: string, onAction?: () => void) => {
      setToast({ title, body, actionLabel, onAction });
    },
    []
  );

  useEffect(() => {
    if (!toast) return;
    const timeoutMs = toast.onAction ? 6500 : 3800;
    const timer = window.setTimeout(() => setToast(null), timeoutMs);
    return () => window.clearTimeout(timer);
  }, [toast]);

  const handleSyncNow = useCallback(() => {
    if (connectionState === 'unconfigured') return;
    const previous = connectionState;
    setConnectionState('syncing');
    window.setTimeout(() => {
      setConnectionState(previous === 'offline_cache' ? 'offline_cache' : 'connected');
      setGoaAccount((prev) => ({
        ...prev,
        lastSyncIso: new Date().toISOString(),
        etagHits: prev.etagHits + 1,
      }));
      showToast(t.toast.synced);
    }, 500);
  }, [connectionState, showToast, t.toast.synced]);

  const handleMoveCard = useCallback(
    (cardId: number, targetStackId: number, targetOrder?: number, targetClarify?: boolean) => {
      const nowIso = new Date().toISOString();
      let moved = false;
      let targetStackTitle = '';
      let targetCountAfterMove = 0;
      let targetWipLimit = 0;
      const wasClarify = clarifyCardIds.includes(cardId);
      const clarifyChanged = targetClarify !== undefined && targetClarify !== wasClarify;

      onChangeBoards((prev) =>
        prev.map((board) => {
          if (board.id !== activeBoardId) return board;
          const movingCard = board.cards.find((c) => c.id === cardId);
          if (!movingCard) return board;

          const sourceStackId = movingCard.stackId;
          if (sourceStackId === targetStackId) {
            const stackCards = board.cards
              .filter((c) => !c.archived && c.stackId === sourceStackId)
              .sort((a, b) => a.order - b.order);
            const currentIdx = stackCards.findIndex((c) => c.id === cardId);
            if (currentIdx < 0) return board;
            const desiredIdx =
              targetOrder === undefined
                ? stackCards.length - 1
                : Math.max(0, Math.min(targetOrder, stackCards.length - 1));
            if (desiredIdx === currentIdx && !clarifyChanged) return board;
            moved = true;
            const reordered = stackCards.slice();
            const [removed] = reordered.splice(currentIdx, 1);
            reordered.splice(desiredIdx, 0, { ...removed, lastModified: nowIso });
            const orderMap = new Map<number, number>();
            reordered.forEach((c, idx) => orderMap.set(c.id, idx));
            return {
              ...board,
              cards: board.cards.map((c) =>
                orderMap.has(c.id)
                  ? {
                      ...c,
                      order: orderMap.get(c.id)!,
                      lastModified: c.id === cardId ? nowIso : c.lastModified,
                    }
                  : c
              ),
            };
          }

          moved = true;
          const targetStack = board.stacks.find((s) => s.id === targetStackId);
          targetStackTitle = targetStack?.title ?? '';
          targetWipLimit = targetStack?.wipLimit ?? 0;

          const sourceRemaining = board.cards
            .filter((c) => !c.archived && c.stackId === sourceStackId && c.id !== cardId)
            .sort((a, b) => a.order - b.order);
          const targetExisting = board.cards
            .filter((c) => !c.archived && c.stackId === targetStackId)
            .sort((a, b) => a.order - b.order);
          const insertIdx =
            targetOrder === undefined
              ? targetExisting.length
              : Math.max(0, Math.min(targetOrder, targetExisting.length));
          const targetReordered = targetExisting.slice();
          targetReordered.splice(insertIdx, 0, {
            ...movingCard,
            stackId: targetStackId,
            lastModified: nowIso,
          });
          targetCountAfterMove = targetReordered.length;

          const orderMap = new Map<number, number>();
          sourceRemaining.forEach((c, idx) => orderMap.set(c.id, idx));
          targetReordered.forEach((c, idx) => orderMap.set(c.id, idx));

          return {
            ...board,
            cards: board.cards.map((c) => {
              if (c.id === cardId) {
                return {
                  ...c,
                  stackId: targetStackId,
                  order: orderMap.get(c.id) ?? 0,
                  lastModified: nowIso,
                };
              }
              if (orderMap.has(c.id)) {
                return { ...c, order: orderMap.get(c.id)! };
              }
              return c;
            }),
          };
        })
      );

      if (targetClarify === true) {
        setClarifyCardIds((prev) => (prev.includes(cardId) ? prev : [...prev, cardId]));
      } else if (targetClarify === false || (moved && targetClarify === undefined)) {
        setClarifyCardIds((prev) =>
          prev.includes(cardId) ? prev.filter((id) => id !== cardId) : prev
        );
      }

      if (!moved && !clarifyChanged) return;
      const wipPlugin = plugins.find((p) => p.id === 'wip_limits');
      if (wipPlugin?.enabled && targetWipLimit > 0 && targetCountAfterMove > targetWipLimit) {
        showToast(t.toast.wipGuard, `${targetStackTitle}: ${targetCountAfterMove}/${targetWipLimit}`);
      } else {
        showToast(t.toast.movedCard);
      }
    },
    [
      activeBoardId,
      clarifyCardIds,
      onChangeBoards,
      plugins,
      showToast,
      t.toast.movedCard,
      t.toast.wipGuard,
    ]
  );

  const handleMoveCardToBoard = useCallback(
    (cardId: number, targetBoardId: number, targetStackId?: number) => {
      if (targetBoardId === activeBoardId) {
        if (targetStackId !== undefined) {
          handleMoveCard(cardId, targetStackId);
        }
        return;
      }
      const sourceBoard = boards.find((b) => b.id === activeBoardId);
      const targetBoard = boards.find((b) => b.id === targetBoardId);
      if (!sourceBoard || !targetBoard) return;
      const card = sourceBoard.cards.find((c) => c.id === cardId);
      if (!card) return;
      const sortedTargetStacks = targetBoard.stacks.slice().sort((a, b) => a.order - b.order);
      const resolvedStackId = targetStackId ?? sortedTargetStacks[0]?.id;
      if (resolvedStackId === undefined) return;
      const nowIso = new Date().toISOString();

      onChangeBoards((prev) =>
        prev.map((board) => {
          if (board.id === activeBoardId) {
            return {
              ...board,
              cards: board.cards.filter((c) => c.id !== cardId),
            };
          }
          if (board.id === targetBoardId) {
            const maxId = board.cards.reduce((max, c) => Math.max(max, c.id), 3000);
            const targetCount = board.cards.filter(
              (c) => !c.archived && c.stackId === resolvedStackId
            ).length;
            const migratedCard: DeckCard = {
              ...card,
              id: maxId + 1,
              stackId: resolvedStackId,
              order: targetCount,
              labels: [],
              lastModified: nowIso,
            };
            return {
              ...board,
              cards: [...board.cards, migratedCard],
            };
          }
          return board;
        })
      );
      showToast(t.toast.movedCardToBoard, targetBoard.title);
    },
    [activeBoardId, boards, handleMoveCard, onChangeBoards, showToast, t.toast.movedCardToBoard]
  );

  const handleSaveCard = useCallback(
    (payload: {
      id?: number;
      title: string;
      description: string;
      boardId: number;
      stackId: number;
      startdate: string | null;
      duedate: string | null;
      assignee: string;
      labels: DeckLabel[];
    }) => {
      const nowIso = new Date().toISOString();
      const targetBoardId = payload.boardId;

      if (payload.id !== undefined && targetBoardId !== activeBoardId) {
        const targetBoard = boards.find((b) => b.id === targetBoardId);
        onChangeBoards((prevBoards) =>
          prevBoards.map((board) => {
            if (board.id === activeBoardId) {
              return {
                ...board,
                cards: board.cards.filter((c) => c.id !== payload.id),
              };
            }
            if (board.id === targetBoardId) {
              const maxId = board.cards.reduce((max, c) => Math.max(max, c.id), 3000);
              const stackCardCount = board.cards.filter(
                (c) => !c.archived && c.stackId === payload.stackId
              ).length;
              const movedCard: DeckCard = {
                id: maxId + 1,
                title: payload.title,
                description: payload.description,
                stackId: payload.stackId,
                order: stackCardCount,
                startdate: payload.startdate,
                duedate: payload.duedate,
                labels: payload.labels,
                assignee: payload.assignee,
                archived: false,
                lastModified: nowIso,
                etag: `"${(maxId + 1).toString(16)}"`,
              };
              return {
                ...board,
                cards: [...board.cards, movedCard],
              };
            }
            return board;
          })
        );
        if (targetBoard) {
          showToast(t.toast.movedCardToBoard, targetBoard.title);
        }
        setModalState((prev) => ({ ...prev, open: false, card: null }));
        return;
      }

      onChangeBoards((prevBoards) =>
        prevBoards.map((board) => {
          if (board.id !== targetBoardId) return board;
          if (payload.id !== undefined) {
            return {
              ...board,
              cards: board.cards.map((c) =>
                c.id === payload.id
                  ? {
                      ...c,
                      title: payload.title,
                      description: payload.description,
                      stackId: payload.stackId,
                      startdate: payload.startdate,
                      duedate: payload.duedate,
                      assignee: payload.assignee,
                      labels: payload.labels,
                      lastModified: nowIso,
                    }
                  : c
              ),
            };
          }
          const maxId = board.cards.reduce((max, c) => Math.max(max, c.id), 3000);
          const stackCardCount = board.cards.filter(
            (c) => !c.archived && c.stackId === payload.stackId
          ).length;
          const newCard: DeckCard = {
            id: maxId + 1,
            title: payload.title,
            description: payload.description,
            stackId: payload.stackId,
            order: stackCardCount,
            startdate: payload.startdate,
            duedate: payload.duedate,
            labels: payload.labels,
            assignee: payload.assignee,
            archived: false,
            lastModified: nowIso,
            etag: `"${(maxId + 1).toString(16)}"`,
          };
          return {
            ...board,
            cards: [...board.cards, newCard],
          };
        })
      );
      setModalState((prev) => ({ ...prev, open: false, card: null }));
    },
    [activeBoardId, boards, onChangeBoards, showToast, t.toast.movedCardToBoard]
  );

  const handleCreateBoardLabel = useCallback(
    (boardId: number, title: string, color: string): DeckLabel => {
      const cleanTitle = title.trim();
      const targetBoard = boards.find((b) => b.id === boardId);
      const nextId =
        Math.max(
          100,
          ...boards.flatMap((b) => b.labels.map((l) => l.id)),
          ...(targetBoard?.labels.map((l) => l.id) ?? [])
        ) + 1;
      const newLabel: DeckLabel = { id: nextId, title: cleanTitle, color };
      onChangeBoards((prev) =>
        prev.map((board) =>
          board.id === boardId ? { ...board, labels: [...board.labels, newLabel] } : board
        )
      );
      showToast(t.toast.labelCreated, cleanTitle);
      return newLabel;
    },
    [boards, onChangeBoards, showToast, t.toast.labelCreated]
  );

  const handleArchiveCard = useCallback(
    (cardId: number) => {
      onChangeBoards((prevBoards) =>
        prevBoards.map((board) =>
          board.id !== activeBoardId
            ? board
            : {
                ...board,
                cards: board.cards.map((c) => (c.id === cardId ? { ...c, archived: true } : c)),
              }
        )
      );
      setModalState((prev) => ({ ...prev, open: false, card: null }));
    },
    [activeBoardId, onChangeBoards]
  );

  const handleSaveBoard = useCallback(
    (payload: { id?: number; title: string; color: string; archived?: boolean }) => {
      if (payload.id !== undefined) {
        onChangeBoards((prev) =>
          prev.map((b) =>
            b.id === payload.id
              ? {
                  ...b,
                  title: payload.title,
                  color: payload.color,
                  archived: Boolean(payload.archived),
                }
              : b
          )
        );
        showToast(t.toast.boardUpdated, payload.title);
      } else {
        const nextBoardId = Math.max(100, ...boards.map((b) => b.id)) + 1;
        const nextStackBase = Math.max(50, ...boards.flatMap((b) => b.stacks.map((s) => s.id))) + 1;
        const nextLabelBase = Math.max(50, ...boards.flatMap((b) => b.labels.map((l) => l.id))) + 1;
        const newBoard: DeckBoard = {
          id: nextBoardId,
          title: payload.title,
          color: payload.color,
          owner: 'mirko',
          archived: false,
          labels: [
            { id: nextLabelBase, title: 'Erledigt', color: '#31CC7C' },
            { id: nextLabelBase + 1, title: 'Zu überprüfen', color: '#317CCC' },
            { id: nextLabelBase + 2, title: 'Handlungsbedarf', color: '#FF7A66' },
            { id: nextLabelBase + 3, title: 'Später', color: '#F1DB50' },
          ],
          stacks: [
            { id: nextStackBase, title: 'Offen', order: 0 },
            { id: nextStackBase + 1, title: 'In Arbeit', order: 1, wipLimit: 3 },
            { id: nextStackBase + 2, title: 'Erledigt', order: 2 },
          ],
          cards: [],
        };
        onChangeBoards((prev) => [...prev, newBoard]);
        setActiveBoardId(nextBoardId);
        showToast(t.toast.boardCreated, payload.title);
      }
      setBoardModalState({ open: false, board: null });
    },
    [boards, onChangeBoards, showToast, t.toast.boardCreated, t.toast.boardUpdated]
  );

  const handleDeleteBoard = useCallback(
    (boardId: number) => {
      const deletedBoard = boards.find((b) => b.id === boardId);
      if (!deletedBoard) return;
      const remaining = boards.filter((b) => b.id !== boardId);
      onChangeBoards(remaining);
      if (activeBoardId === boardId && remaining.length > 0) {
        setActiveBoardId(remaining[0].id);
      }
      setBoardModalState({ open: false, board: null });
      showToast(t.toast.boardDeleted, deletedBoard.title, t.toast.undoAction, () => {
        onChangeBoards((prev) =>
          prev.some((b) => b.id === deletedBoard.id) ? prev : [...prev, deletedBoard]
        );
        setActiveBoardId(deletedBoard.id);
        showToast(t.toast.boardRestored, deletedBoard.title);
      });
    },
    [
      activeBoardId,
      boards,
      onChangeBoards,
      showToast,
      t.toast.boardDeleted,
      t.toast.boardRestored,
      t.toast.undoAction,
    ]
  );

  const handleMoveBoard = useCallback(
    (sourceBoardId: number, targetBoardId: number, insertSlot?: number) => {
      let changed = false;
      onChangeBoards((prev) => {
        const srcIdx = prev.findIndex((b) => b.id === sourceBoardId);
        if (srcIdx < 0) return prev;
        if (insertSlot !== undefined) {
          const remaining = prev.filter((b) => b.id !== sourceBoardId);
          const targetIdx = Math.max(
            0,
            Math.min(remaining.length, insertSlot - (srcIdx < insertSlot ? 1 : 0))
          );
          if (targetIdx === srcIdx) return prev;
          changed = true;
          const copy = remaining.slice();
          copy.splice(targetIdx, 0, prev[srcIdx]);
          return copy;
        }
        const targetIdx = prev.findIndex((b) => b.id === targetBoardId);
        if (targetIdx < 0 || srcIdx === targetIdx) return prev;
        changed = true;
        const copy = prev.slice();
        const [moved] = copy.splice(srcIdx, 1);
        copy.splice(targetIdx, 0, moved);
        return copy;
      });
      if (changed) {
        showToast(t.toast.boardUpdated);
      }
    },
    [onChangeBoards, showToast, t.toast.boardUpdated]
  );

  const handleCreateStack = useCallback(
    (title: string, wipLimit?: number) => {
      const cleanTitle = title.trim();
      if (!cleanTitle) return;
      onChangeBoards((prev) =>
        prev.map((board) => {
          if (board.id !== activeBoardId) return board;
          const maxStackId = Math.max(100, ...prev.flatMap((b) => b.stacks.map((s) => s.id)));
          const nextOrder =
            board.stacks.length > 0 ? Math.max(...board.stacks.map((s) => s.order)) + 1 : 0;
          return {
            ...board,
            stacks: [
              ...board.stacks,
              {
                id: maxStackId + 1,
                title: cleanTitle,
                order: nextOrder,
                wipLimit: wipLimit && wipLimit > 0 ? wipLimit : undefined,
              },
            ],
          };
        })
      );
      showToast(t.toast.stackCreated, cleanTitle);
    },
    [activeBoardId, onChangeBoards, showToast, t.toast.stackCreated]
  );

  const handleRenameStack = useCallback(
    (stackId: number, title: string, wipLimit?: number) => {
      const cleanTitle = title.trim();
      if (!cleanTitle) return;
      onChangeBoards((prev) =>
        prev.map((board) => {
          if (board.id !== activeBoardId) return board;
          return {
            ...board,
            stacks: board.stacks.map((s) =>
              s.id === stackId
                ? {
                    ...s,
                    title: cleanTitle,
                    wipLimit: wipLimit && wipLimit > 0 ? wipLimit : undefined,
                  }
                : s
            ),
          };
        })
      );
      showToast(t.toast.stackUpdated, cleanTitle);
    },
    [activeBoardId, onChangeBoards, showToast, t.toast.stackUpdated]
  );

  const handleParkStack = useCallback(
    (stackId: number, insertSlot?: number) => {
      setGroupedStackIdsByBoard((prev) => {
        const current = prev[activeBoardId] ?? [];
        const srcIdx = current.indexOf(stackId);
        const remaining = current.filter((id) => id !== stackId);
        let targetIdx = remaining.length;
        if (insertSlot !== undefined) {
          targetIdx = Math.max(
            0,
            Math.min(remaining.length, insertSlot - (srcIdx >= 0 && srcIdx < insertSlot ? 1 : 0))
          );
        }
        const next = remaining.slice();
        next.splice(targetIdx, 0, stackId);
        return { ...prev, [activeBoardId]: next };
      });
    },
    [activeBoardId]
  );

  const handleUnparkStack = useCallback(
    (stackId: number, insertSlot?: number) => {
      const groupedBefore = new Set(groupedStackIdsByBoard[activeBoardId] ?? []);
      setGroupedStackIdsByBoard((prev) => ({
        ...prev,
        [activeBoardId]: (prev[activeBoardId] ?? []).filter((id) => id !== stackId),
      }));
      onChangeBoards((prev) =>
        prev.map((board) => {
          if (board.id !== activeBoardId) return board;
          const sorted = board.stacks.slice().sort((a, b) => a.order - b.order);
          const stackObj = sorted.find((s) => s.id === stackId);
          if (!stackObj) return board;
          const mainSorted = sorted.filter((s) => s.id !== stackId && !groupedBefore.has(s.id));
          const groupedSorted = sorted.filter((s) => s.id !== stackId && groupedBefore.has(s.id));
          const slot =
            insertSlot === undefined
              ? mainSorted.length
              : Math.max(0, Math.min(mainSorted.length, insertSlot));
          const nextMain = mainSorted.slice();
          nextMain.splice(slot, 0, stackObj);
          return {
            ...board,
            stacks: [...nextMain, ...groupedSorted].map((s, order) => ({ ...s, order })),
          };
        })
      );
      showToast(t.toast.stackUpdated);
    },
    [activeBoardId, groupedStackIdsByBoard, onChangeBoards, showToast, t.toast.stackUpdated]
  );

  const handleMoveStack = useCallback(
    (sourceStackId: number, targetStackId: number, insertSlot?: number) => {
      const groupedSet = new Set(groupedStackIdsByBoard[activeBoardId] ?? []);
      if (groupedSet.has(sourceStackId)) {
        handleUnparkStack(sourceStackId, insertSlot);
        return;
      }
      let changed = false;
      onChangeBoards((prev) =>
        prev.map((board) => {
          if (board.id !== activeBoardId) return board;
          const sorted = board.stacks.slice().sort((a, b) => a.order - b.order);
          const mainSorted = sorted.filter((s) => !groupedSet.has(s.id));
          const groupedSorted = sorted.filter((s) => groupedSet.has(s.id));
          const sourceIdx = mainSorted.findIndex((s) => s.id === sourceStackId);
          if (sourceIdx < 0) return board;
          if (insertSlot !== undefined) {
            const remaining = mainSorted.filter((s) => s.id !== sourceStackId);
            const targetIdx = Math.max(
              0,
              Math.min(remaining.length, insertSlot - (sourceIdx < insertSlot ? 1 : 0))
            );
            if (targetIdx === sourceIdx) return board;
            changed = true;
            const copy = remaining.slice();
            copy.splice(targetIdx, 0, mainSorted[sourceIdx]);
            return {
              ...board,
              stacks: [...copy, ...groupedSorted].map((stack, order) => ({ ...stack, order })),
            };
          }
          const targetIdx = mainSorted.findIndex((s) => s.id === targetStackId);
          if (targetIdx < 0 || sourceIdx === targetIdx) return board;
          changed = true;
          const copy = mainSorted.slice();
          const [moved] = copy.splice(sourceIdx, 1);
          copy.splice(targetIdx, 0, moved);
          return {
            ...board,
            stacks: [...copy, ...groupedSorted].map((stack, order) => ({ ...stack, order })),
          };
        })
      );
      if (changed) {
        showToast(t.toast.stackUpdated);
      }
    },
    [
      activeBoardId,
      groupedStackIdsByBoard,
      handleUnparkStack,
      onChangeBoards,
      showToast,
      t.toast.stackUpdated,
    ]
  );

  const handleDeleteStack = useCallback(
    (stackId: number) => {
      setGroupedStackIdsByBoard((prev) => ({
        ...prev,
        [activeBoardId]: (prev[activeBoardId] ?? []).filter((id) => id !== stackId),
      }));
      onChangeBoards((prev) =>
        prev.map((board) => {
          if (board.id !== activeBoardId) return board;
          return {
            ...board,
            stacks: board.stacks.filter((s) => s.id !== stackId),
            cards: board.cards.filter((c) => c.stackId !== stackId),
          };
        })
      );
      showToast(t.toast.stackDeleted);
    },
    [activeBoardId, onChangeBoards, showToast, t.toast.stackDeleted]
  );

  const handleTogglePlugin = useCallback((pluginId: string) => {
    setPlugins((prev) =>
      prev.map((p) => (p.id === pluginId ? { ...p, enabled: !p.enabled } : p))
    );
  }, []);

  const handleUpdatePluginConfig = useCallback(
    (pluginId: string, patch: NonNullable<AppletPlugin['config']>) => {
      setPlugins((prev) =>
        prev.map((p) =>
          p.id === pluginId ? { ...p, config: { ...(p.config ?? {}), ...patch } } : p
        )
      );
    },
    []
  );

  const activeBoard = boards.find((b) => b.id === activeBoardId) ?? boards[0];
  const markdownPluginEnabled = plugins.some((p) => p.id === 'markdown_preview' && p.enabled);

  return (
    <div className="h-full min-h-0 flex flex-col overflow-hidden relative">
      <div
        className={
          subView === 'board'
            ? 'flex-1 min-h-0 flex flex-col overflow-hidden'
            : 'hidden'
        }
      >
        <BoardWorkspace
          boards={boards}
          activeBoardId={activeBoard?.id ?? activeBoardId}
          onSelectBoard={(boardId) => {
            setActiveBoardId(boardId);
            setSubView('board');
            onCloseMobileSidebar?.();
          }}
          goaAccount={goaAccount}
          connectionState={connectionState}
          onChangeConnectionState={setConnectionState}
          theme={resolvedTheme}
          onToggleTheme={onToggleTheme}
          language={language}
          onChangeLanguage={setLanguage}
          plugins={plugins}
          onOpenPluginsView={() => {
            setSubView('plugins');
            onCloseMobileSidebar?.();
          }}
          onSyncNow={handleSyncNow}
          onMoveCard={handleMoveCard}
          onMoveCardToBoard={handleMoveCardToBoard}
          onOpenCreateCard={(stackId) =>
            setModalState({ open: true, card: null, defaultStackId: stackId })
          }
          onOpenEditCard={(card) =>
            setModalState({ open: true, card, defaultStackId: card.stackId })
          }
          onOpenCreateBoard={() => setBoardModalState({ open: true, board: null })}
          onOpenEditBoard={(board) => setBoardModalState({ open: true, board })}
          onMoveBoard={handleMoveBoard}
          onCreateStack={handleCreateStack}
          onRenameStack={handleRenameStack}
          onMoveStack={handleMoveStack}
          onDeleteStack={handleDeleteStack}
          groupedStackIds={groupedStackIdsByBoard[activeBoard?.id ?? activeBoardId] ?? []}
          clarifyCardIds={clarifyCardIds}
          onParkStack={handleParkStack}
          onUnparkStack={handleUnparkStack}
          sidebarPortalTarget={sidebarPortalTarget}
          t={t}
        />
      </div>

      {subView === 'plugins' && (
        <PluginManagerView
          plugins={plugins}
          language={language}
          onTogglePlugin={handleTogglePlugin}
          onUpdatePluginConfig={handleUpdatePluginConfig}
          onBackToBoard={() => setSubView('board')}
          onTestDueNotification={() =>
            showToast(t.plugins.notificationTitle, t.plugins.notificationBody)
          }
          t={t}
        />
      )}

      {modalState.open && activeBoard && (
        <CardModal
          card={modalState.card}
          activeBoardId={activeBoard.id}
          boards={boards.filter((b) => !b.archived || b.id === activeBoard.id)}
          defaultStackId={modalState.defaultStackId}
          markdownPluginEnabled={markdownPluginEnabled}
          onSave={handleSaveCard}
          onCreateLabel={handleCreateBoardLabel}
          onArchive={modalState.card ? handleArchiveCard : undefined}
          onClose={() => setModalState((prev) => ({ ...prev, open: false, card: null }))}
          t={t}
        />
      )}

      {boardModalState.open && (
        <BoardModal
          board={boardModalState.board}
          onSave={handleSaveBoard}
          onDelete={boardModalState.board ? handleDeleteBoard : undefined}
          onClose={() => setBoardModalState({ open: false, board: null })}
          t={t}
        />
      )}

      {toast && (
        <div
          role="status"
          aria-live="polite"
          className="fixed bottom-6 right-5 z-50 max-w-sm bg-white dark:bg-[#111821] border border-slate-200 dark:border-slate-800 rounded-lg px-4 py-3 shadow-lg flex items-start gap-3"
        >
          <div className="min-w-0 flex-1">
            <p className="text-xs font-semibold text-slate-900 dark:text-slate-100">
              {toast.title}
            </p>
            {toast.body && (
              <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">{toast.body}</p>
            )}
            {toast.actionLabel && toast.onAction && (
              <button
                type="button"
                onClick={toast.onAction}
                className="mt-2 inline-flex items-center gap-1 text-xs font-semibold text-emerald-700 dark:text-emerald-400 hover:underline cursor-pointer"
              >
                <RotateCcw className="w-3 h-3" aria-hidden="true" />
                <span>{toast.actionLabel}</span>
              </button>
            )}
          </div>
          <button
            type="button"
            onClick={() => setToast(null)}
            aria-label="Benachrichtigung schließen"
            className="text-slate-400 hover:text-slate-900 dark:hover:text-slate-100 cursor-pointer"
          >
            <X className="w-3.5 h-3.5" />
          </button>
        </div>
      )}
    </div>
  );
};
