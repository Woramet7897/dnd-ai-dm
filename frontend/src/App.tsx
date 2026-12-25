import { Navigate, Route, Routes, useNavigate } from 'react-router-dom';
import { apiClient } from './api/client';
import { AppShell } from './components/layout/AppShell';
import { GameProvider, useGame } from './context/GameContext';
import { CharacterCreatePage } from './pages/CharacterCreatePage';
import { CombatPage } from './pages/CombatPage';
import { NpcPage } from './pages/NpcPage';
import { RestPage } from './pages/RestPage';
import { ScenePage } from './pages/ScenePage';
import { SettingsPage } from './pages/SettingsPage';
import { StartLoadPage } from './pages/StartLoadPage';
import { TownPage } from './pages/TownPage';
import { TravelPage } from './pages/TravelPage';

/**
 * TODO(REMOVE-BEFORE-FINAL-RELEASE):
 * ShellLoadedPlaceholder and route `/shell-preview` exist strictly for development verification
 * of AppShell / StatusBar / SideRail during Phase 1B (gated behind DEV or DND_DEV_SHELL_PREVIEW=1).
 * Delete ShellLoadedPlaceholder, `/shell-preview`, and DND_DEV_SHELL_PREVIEW before final completion once `/scene` exists.
 */
function ShellLoadedPlaceholder() {
  const navigate = useNavigate();
  const { session, setSession, initializing, devShellPreviewEnabled } = useGame();

  if (initializing) {
    return null;
  }

  if (!devShellPreviewEnabled || !session?.active || !session.player) {
    return <Navigate to="/start" replace />;
  }

  const handleBackToStart = async () => {
    await apiClient.closeSession();
    setSession({ ...session, active: false, player: null });
    navigate('/start');
  };

  return (
    <div
      style={{
        maxWidth: 760,
        width: '100%',
        margin: '0 auto',
        padding: '32px',
        display: 'flex',
        flexDirection: 'column',
        gap: 18,
      }}
    >
      <div
        style={{
          background: 'var(--bg-panel)',
          border: '1px solid var(--border-subtle)',
          borderRadius: 'var(--radius-xl)',
          padding: '26px 30px',
          display: 'flex',
          flexDirection: 'column',
          gap: 14,
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
          <h1 style={{ margin: 0, fontSize: 26, color: 'var(--text-heading)' }} className="en-display">
            {session.location_name}
          </h1>
          <span
            style={{
              fontSize: 12,
              padding: '3px 10px',
              borderRadius: 'var(--radius-pill)',
              border: '1px solid var(--border-default)',
              color: 'var(--text-muted)',
            }}
          >
            วันที่ {session.day} · {session.period_th}
          </span>
          {session.context_flags.has_pending_narration && session.context_flags.pending_narration_status && (
            <span className="save-card__pending-pill">
              {session.context_flags.pending_narration_status}
            </span>
          )}
        </div>

        {session.room_description && (
          <p style={{ margin: 0, fontSize: 19, lineHeight: 1.85, color: 'var(--text-prose)' }} className="th-prose">
            {session.room_description}
          </p>
        )}

        <div style={{ fontSize: 13, color: 'var(--text-muted)', borderTop: '1px solid var(--border-subtle)', paddingTop: 12 }}>
          [DEV ONLY — ลบ /shell-preview ก่อนจบงาน] โหลดเซฟเข้าสู่โครง AppShell / StatusBar / SideRail สำเร็จโดยไม่เรียก LLM
        </div>

        <div>
          <button type="button" className="btn-ghost" onClick={() => void handleBackToStart()}>
            กลับไปหน้าเปิดเกม
          </button>
        </div>
      </div>
    </div>
  );
}

export default function App() {
  return (
    <GameProvider>
      <Routes>
        <Route element={<AppShell />}>
          <Route path="/" element={<Navigate to="/start" replace />} />
          <Route path="/start" element={<StartLoadPage />} />
          <Route path="/create" element={<CharacterCreatePage />} />
          <Route path="/scene" element={<ScenePage />} />
          <Route path="/combat" element={<CombatPage />} />
          <Route path="/npc/:id" element={<NpcPage />} />
          <Route path="/town" element={<TownPage />} />
          <Route path="/travel" element={<TravelPage />} />
          <Route path="/rest" element={<RestPage />} />
          <Route path="/settings" element={<SettingsPage />} />
          <Route path="/shell-preview" element={<ShellLoadedPlaceholder />} />
          <Route path="*" element={<Navigate to="/start" replace />} />
        </Route>
      </Routes>
    </GameProvider>
  );
}
