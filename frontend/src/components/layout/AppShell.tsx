import { useState } from 'react';
import { Outlet, useLocation, useNavigate } from 'react-router-dom';
import { apiClient } from '../../api/client';
import { useGame } from '../../context/GameContext';
import { MobileBottomBar } from './MobileBottomBar';
import { SideRail } from './SideRail';
import { StatusBar } from './StatusBar';

export function AppShell() {
  const location = useLocation();
  const navigate = useNavigate();
  const { session, setSession, drawerNotice, openDrawerPlaceholder, clearDrawerNotice } = useGame();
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
    setShellToast(`เมนู "${sec}" เชื่อมกับ AppShell แล้ว (หน้าเต็มจะเปิดทำตามลำดับช่วงถัดไป)`);
  };

  const handleExitToMenu = async () => {
    await apiClient.closeSession();
    setSession({ ...session, active: false, player: null });
    navigate('/start');
  };

  return (
    <div className="app-shell">
      <StatusBar player={session.player} />

      <div className="app-shell__body">
        <SideRail
          activeSection="scene"
          flags={session.context_flags}
          onSelectSection={handleSelectSection}
          onOpenDrawer={openDrawerPlaceholder}
          onSaveGame={() => void handleSaveGame()}
        />

        <main className="app-shell__main">
          {(drawerNotice || shellToast) && (
            <div style={{ padding: '16px 32px 0' }}>
              <div className="info-banner" role="status">
                <span>{drawerNotice || shellToast}</span>
                <button
                  type="button"
                  className="btn-ghost"
                  onClick={() => {
                    clearDrawerNotice();
                    setShellToast(null);
                  }}
                >
                  ปิด
                </button>
              </div>
            </div>
          )}
          <Outlet />
        </main>
      </div>

      <MobileBottomBar
        activeSection="scene"
        flags={session.context_flags}
        onSelectSection={handleSelectSection}
        onOpenDrawer={openDrawerPlaceholder}
        onSaveGame={() => void handleSaveGame()}
        onExitToMenu={() => void handleExitToMenu()}
      />
    </div>
  );
}
