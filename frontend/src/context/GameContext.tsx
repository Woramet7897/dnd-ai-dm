import React, { createContext, useCallback, useContext, useEffect, useState } from 'react';
import { apiClient, GameSessionDTO, SceneStateDTO } from '../api/client';

export type DrawerTabId = 'character' | 'party' | 'inventory' | 'quests' | 'spells' | 'codex';

interface GameContextValue {
  session: GameSessionDTO | null;
  setSession: React.Dispatch<React.SetStateAction<GameSessionDTO | null>>;
  sceneState: SceneStateDTO | null;
  setSceneState: React.Dispatch<React.SetStateAction<SceneStateDTO | null>>;
  refreshSession: () => Promise<void>;
  refreshSceneState: () => Promise<SceneStateDTO | null>;
  initializing: boolean;
  drawerOpen: boolean;
  drawerTab: DrawerTabId;
  openDrawer: (tab: DrawerTabId) => void;
  closeDrawer: () => void;
}

const GameContext = createContext<GameContextValue | undefined>(undefined);

export function GameProvider({ children }: { children: React.ReactNode }) {
  const [session, setSession] = useState<GameSessionDTO | null>(null);
  const [sceneState, setSceneState] = useState<SceneStateDTO | null>(null);
  const [initializing, setInitializing] = useState<boolean>(true);
  const [drawerOpen, setDrawerOpen] = useState<boolean>(false);
  const [drawerTab, setDrawerTab] = useState<DrawerTabId>('character');

  const refreshSceneState = useCallback(async (): Promise<SceneStateDTO | null> => {
    try {
      const next = await apiClient.getSceneState();
      setSceneState(next);
      setSession(next.session);
      return next;
    } catch {
      return null;
    }
  }, []);

  const refreshSession = useCallback(async () => {
    try {
      const data = await apiClient.getSession();
      setSession(data);
      if (data.active) {
        try {
          const full = await apiClient.getSceneState();
          setSceneState(full);
          setSession(full.session);
        } catch {
          // keep session summary
        }
      } else {
        setSceneState(null);
      }
    } catch {
      // keep existing state when offline/unreachable
    } finally {
      setInitializing(false);
    }
  }, []);

  useEffect(() => {
    void refreshSession();
  }, [refreshSession]);

  const openDrawer = useCallback(
    (tab: DrawerTabId) => {
      setDrawerTab(tab);
      setDrawerOpen(true);
      if (session?.active) {
        void refreshSceneState();
      }
    },
    [session?.active, refreshSceneState],
  );

  const closeDrawer = useCallback(() => setDrawerOpen(false), []);

  return (
    <GameContext.Provider
      value={{
        session,
        setSession,
        sceneState,
        setSceneState,
        refreshSession,
        refreshSceneState,
        initializing,
        drawerOpen,
        drawerTab,
        openDrawer,
        closeDrawer,
      }}
    >
      {children}
    </GameContext.Provider>
  );
}

export function useGame(): GameContextValue {
  const ctx = useContext(GameContext);
  if (!ctx) {
    throw new Error('useGame must be used within GameProvider');
  }
  return ctx;
}
