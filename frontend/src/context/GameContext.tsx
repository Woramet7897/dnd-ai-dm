import React, { createContext, useCallback, useContext, useEffect, useState } from 'react';
import { apiClient, GameSessionDTO } from '../api/client';

export type DrawerTabId = 'character' | 'inventory' | 'quests' | 'spells';

interface GameContextValue {
  session: GameSessionDTO | null;
  setSession: React.Dispatch<React.SetStateAction<GameSessionDTO | null>>;
  refreshSession: () => Promise<void>;
  initializing: boolean;
  devShellPreviewEnabled: boolean;
  setDevShellPreviewEnabled: React.Dispatch<React.SetStateAction<boolean>>;
  drawerNotice: string | null;
  openDrawerPlaceholder: (tab: DrawerTabId) => void;
  clearDrawerNotice: () => void;
}

const GameContext = createContext<GameContextValue | undefined>(undefined);

const TAB_NAMES_TH: Record<DrawerTabId, string> = {
  character: 'ตัวละคร',
  inventory: 'สัมภาระ',
  quests: 'ภารกิจ',
  spells: 'เวทมนตร์',
};

export function GameProvider({ children }: { children: React.ReactNode }) {
  const [session, setSession] = useState<GameSessionDTO | null>(null);
  const [initializing, setInitializing] = useState<boolean>(true);
  const [drawerNotice, setDrawerNotice] = useState<string | null>(null);
  // TODO(REMOVE-BEFORE-FINAL-RELEASE): Remove devShellPreviewEnabled & /shell-preview once /scene is built in Phase 3.
  const [devShellPreviewEnabled, setDevShellPreviewEnabled] = useState<boolean>(
    Boolean(import.meta.env.DEV || import.meta.env.VITE_DEV_SHELL_PREVIEW === 'true'),
  );

  const refreshSession = useCallback(async () => {
    try {
      const [data, eng] = await Promise.all([apiClient.getSession(), apiClient.getEngineStatus()]);
      setSession(data);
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

  const openDrawerPlaceholder = useCallback((tab: DrawerTabId) => {
    setDrawerNotice(`แผงลิ้นชัก "${TAB_NAMES_TH[tab]}" เว้นจุดเชื่อมต่อไว้แล้ว (จะเปิดทำในช่วงที่ 3)`);
  }, []);

  const clearDrawerNotice = useCallback(() => setDrawerNotice(null), []);

  return (
    <GameContext.Provider
      value={{
        session,
        setSession,
        refreshSession,
        initializing,
        devShellPreviewEnabled,
        setDevShellPreviewEnabled,
        drawerNotice,
        openDrawerPlaceholder,
        clearDrawerNotice,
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
