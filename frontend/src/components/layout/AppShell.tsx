import { useState } from 'react';
import { Outlet, useLocation, useNavigate } from 'react-router-dom';
import { apiClient } from '../../api/client';
import { useGame } from '../../context/GameContext';
import { Drawer } from '../drawer/Drawer';
import { MobileBottomBar } from './MobileBottomBar';
import { SideRail } from './SideRail';
import { StatusBar } from './StatusBar';

export function AppShell() {
  const location = useLocation();
  const navigate = useNavigate();
  const { session, setSession, setSceneState, openDrawer, closeDrawer } = useGame();
  const [shellToast, setShellToast] = useState<string | null>(null);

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
      navigate(session.context_flags.is_combat_active ? '/combat' : '/scene');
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
    <div className="app-shell">
      <StatusBar player={session.player} />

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
    </div>
  );
}
