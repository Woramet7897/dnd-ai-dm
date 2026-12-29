import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { DrawerTabId, useGame } from '../../context/GameContext';
import { CharacterTab } from './CharacterTab';
import { CodexTab } from './CodexTab';
import { InventoryTab } from './InventoryTab';
import { PartyTab } from './PartyTab';
import { QuestsTab } from './QuestsTab';
import { SpellsTab } from './SpellsTab';

const ALL_TABS: { id: DrawerTabId; label: string }[] = [
  { id: 'character', label: 'ตัวละคร' },
  { id: 'party', label: 'ปาร์ตี้' },
  { id: 'inventory', label: 'สัมภาระ' },
  { id: 'quests', label: 'ภารกิจ' },
  { id: 'spells', label: 'เวทมนตร์' },
  { id: 'codex', label: 'บันทึก' },
];

export function Drawer() {
  const navigate = useNavigate();
  const {
    drawerOpen,
    drawerTab,
    openDrawer,
    closeDrawer,
    sceneState,
    setSceneState,
    setSession,
    refreshSceneState,
    session,
  } = useGame();
  const [toast, setToast] = useState<string | null>(null);

  useEffect(() => {
    if (!drawerOpen) return;
    if (!sceneState && session?.active) {
      void refreshSceneState();
    }
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    const onKey = (ev: KeyboardEvent) => {
      if (ev.key === 'Escape') {
        closeDrawer();
      }
    };
    window.addEventListener('keydown', onKey);
    return () => {
      document.body.style.overflow = prevOverflow;
      window.removeEventListener('keydown', onKey);
    };
  }, [drawerOpen, sceneState, session?.active, refreshSceneState, closeDrawer]);

  if (!drawerOpen) {
    return null;
  }

  const hasSpells = Boolean(
    sceneState?.drawer_spells?.has_spells ?? session?.context_flags.has_spells,
  );
  const visibleTabs = ALL_TABS.filter((t) => t.id !== 'spells' || hasSpells);

  const handleStateUpdated = (next: typeof sceneState, message?: string) => {
    if (!next) return;
    setSceneState(next);
    setSession(next.session);
    if (message) setToast(message);
  };

  return (
    <>
      <div className="drawer-overlay" role="presentation" onClick={closeDrawer} />
      <aside className="drawer-panel" aria-label="แผงข้อมูลตัวละคร">
        <div className="drawer-header">
          <div className="drawer-tabs" role="tablist">
            {visibleTabs.map((t) => {
              const active = drawerTab === t.id;
              return (
                <button
                  key={t.id}
                  type="button"
                  role="tab"
                  aria-selected={active}
                  className={`drawer-tab ${active ? 'drawer-tab--active' : ''}`}
                  onClick={() => {
                    setToast(null);
                    openDrawer(t.id);
                  }}
                >
                  {t.label}
                </button>
              );
            })}
          </div>
          <button
            type="button"
            className="btn-ghost btn-sm"
            aria-label="ปิดแผงข้อมูล"
            onClick={closeDrawer}
          >
            ✕
          </button>
        </div>

        {toast && (
          <div className="drawer-toast" role="status">
            <span>{toast}</span>
            <button type="button" className="link-btn" onClick={() => setToast(null)}>
              ปิด
            </button>
          </div>
        )}

        <div className="drawer-body">
          {!sceneState ? (
            <div className="drawer-empty">กำลังโหลดข้อมูล...</div>
          ) : (
            <>
              {drawerTab === 'character' && sceneState.drawer_character && (
                <CharacterTab character={sceneState.drawer_character} />
              )}
              {drawerTab === 'party' && sceneState.drawer_party && (
                <PartyTab
                  party={sceneState.drawer_party}
                  onTalk={(npcId) => {
                    closeDrawer();
                    navigate(`/npc/${encodeURIComponent(npcId)}`);
                  }}
                  onStateUpdated={handleStateUpdated}
                  onNotice={setToast}
                />
              )}
              {drawerTab === 'inventory' && sceneState.drawer_inventory && (
                <InventoryTab
                  inventory={sceneState.drawer_inventory}
                  onStateUpdated={handleStateUpdated}
                  onNotice={setToast}
                />
              )}
              {drawerTab === 'quests' && sceneState.drawer_quests && (
                <QuestsTab quests={sceneState.drawer_quests} onNotice={setToast} />
              )}
              {drawerTab === 'spells' && hasSpells && sceneState.drawer_spells && (
                <SpellsTab party={sceneState.drawer_party?.companions ?? []}
                  spells={sceneState.drawer_spells}
                  onStateUpdated={handleStateUpdated}
                  onNotice={setToast}
                />
              )}
              {drawerTab === 'codex' && sceneState.drawer_codex && (
                <CodexTab
                  codex={sceneState.drawer_codex}
                  onStateUpdated={handleStateUpdated}
                  onNotice={setToast}
                  onTalkNpc={(npcId) => {
                    closeDrawer();
                    navigate(`/npc/${encodeURIComponent(npcId)}`);
                  }}
                />
              )}
            </>
          )}
        </div>
      </aside>
    </>
  );
}
