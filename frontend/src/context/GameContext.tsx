import React, { createContext, useCallback, useContext, useEffect, useState } from 'react';
import { apiClient, GameSessionDTO, SceneStateDTO } from '../api/client';

export type DrawerTabId = 'character' | 'inventory' | 'quests' | 'spells';

interface GameContextValue {
  session: GameSessionDTO | null;
  setSession: React.Dispatch<React.SetStateAction<GameSessionDTO | null>>;
  sceneState: SceneStateDTO | null;
  setSceneState: React.Dispatch<React.SetStateAction<SceneStateDTO | null>>;
  refreshSession: () => Promise<void>;
  refreshSceneState: () => Promise<SceneStateDTO | null>;
  initializing: boolean;
  devShellPreviewEnabled: boolean;
  setDevShellPreviewEnabled: React.Dispatch<React.SetStateAction<boolean>>;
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
  // TODO(REMOVE-BEFORE-FINAL-RELEASE): Remove devShellPreviewEnabled & /shell-preview in Phase 6.
  const [devShellPreviewEnabled, setDevShellPreviewEnabled] = useState<boolean>(
    Boolean(import.meta.env.DEV || import.meta.env.VITE_DEV_SHELL_PREVIEW === 'true'),
  );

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
      const [data, eng] = await Promise.all([apiClient.getSession(), apiClient.getEngineStatus()]);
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
      if (eng.dev_shell_preview_enabled) {
        setDevShellPreviewEnabled(true);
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
        devShellPreviewEnabled,
        setDevShellPreviewEnabled,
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
