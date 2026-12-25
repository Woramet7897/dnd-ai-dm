import { useEffect, useRef, useState } from 'react';
import { Outlet, useLocation, useNavigate } from 'react-router-dom';
import { apiClient } from '../../api/client';
import { useGame } from '../../context/GameContext';
import { Drawer } from '../drawer/Drawer';
import { LevelUpModal } from '../shared/LevelUpModal';
import { MobileBottomBar } from './MobileBottomBar';
import { SideRail } from './SideRail';
import { StatusBar } from './StatusBar';

export function AppShell() {
  const location = useLocation();
  const navigate = useNavigate();
  const { session, setSession, setSceneState, openDrawer, closeDrawer } = useGame();
  const [shellToast, setShellToast] = useState<string | null>(null);
  const [levelUpOpen, setLevelUpOpen] = useState(false);
  const prevPendingLvlRef = useRef(0);

  const pendingLvlChoices = session?.context_flags.pending_level_up_choices ?? 0;
  useEffect(() => {
    if (pendingLvlChoices > prevPendingLvlRef.current) {
      setLevelUpOpen(true);
    }
    if (pendingLvlChoices === 0) {
      setLevelUpOpen(false);
    }
    prevPendingLvlRef.current = pendingLvlChoices;
  }, [pendingLvlChoices]);

  const isBareScreen =
    location.pathname === '/' ||
    location.pathname.startsWith('/start') ||
    location.pathname.startsWith('/create');

  if (isBareScreen || !session?.active || !session.player) {
    return (
      <div className="app-shell">
        <main className="app-shell__main">
          <Outlet />
        </main>
      </div>
    );
  }

  const handleSaveGame = async () => {
    try {
      await apiClient.saveCurrent();
      setShellToast('บันทึกเกมเรียบร้อยแล้ว');
    } catch (err) {
      setShellToast(err instanceof Error ? err.message : 'บันทึกไม่สำเร็จ');
    }
  };

  const handleSelectSection = (sec: string) => {
    setShellToast(null);
    if (sec === 'scene') {
      navigate(
        session.context_flags.is_combat_active
          ? '/combat'
          : session.context_flags.is_captive
            ? '/prison'
            : '/scene',
      );
      return;
    }
    if (sec === 'travel') {
      navigate('/travel');
      return;
    }
    if (sec === 'town') {
      navigate('/town');
      return;
    }
    if (sec === 'rest') {
      navigate('/rest');
      return;
    }
    if (sec === 'settings') {
      navigate('/settings');
      return;
    }
  };

  const handleExitToMenu = async () => {
    closeDrawer();
    await apiClient.closeSession();
    setSceneState(null);
    setSession({ ...session, active: false, player: null });
    navigate('/start');
  };

  const activeSection = location.pathname.startsWith('/travel')
    ? 'travel'
    : location.pathname.startsWith('/town')
      ? 'town'
      : location.pathname.startsWith('/rest')
        ? 'rest'
        : location.pathname.startsWith('/settings')
          ? 'settings'
          : 'scene';

  return (
    <div className="app-shell app-shell--framed">
      <StatusBar
        player={session.player}
        pendingLevelUpChoices={pendingLvlChoices}
        onOpenLevelUp={() => setLevelUpOpen(true)}
      />

      <div className="app-shell__body">
        <SideRail
          activeSection={activeSection}
          flags={session.context_flags}
          onSelectSection={handleSelectSection}
          onOpenDrawer={openDrawer}
          onSaveGame={() => void handleSaveGame()}
        />

        <main className="app-shell__main">
          {shellToast && (
            <div style={{ padding: '16px 32px 0' }}>
              <div className="info-banner" role="status">
                <span>{shellToast}</span>
                <button
                  type="button"
                  className="btn-ghost"
                  onClick={() => setShellToast(null)}
                >
                  ปิด
                </button>
              </div>
            </div>
          )}
          <Outlet />
        </main>

        <Drawer />
      </div>

      <MobileBottomBar
        activeSection={activeSection}
        flags={session.context_flags}
        onSelectSection={handleSelectSection}
        onOpenDrawer={openDrawer}
        onSaveGame={() => void handleSaveGame()}
        onExitToMenu={() => void handleExitToMenu()}
      />

      <LevelUpModal open={levelUpOpen} onClose={() => setLevelUpOpen(false)} />
    </div>
  );
}
