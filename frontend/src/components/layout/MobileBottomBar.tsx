import { useState } from 'react';
import { ShellContextFlagsDTO } from '../../api/client';
import { DrawerTabId } from '../../context/GameContext';

interface MobileBottomBarProps {
  activeSection: string;
  flags: ShellContextFlagsDTO;
  onSelectSection: (section: string) => void;
  onOpenDrawer: (tab: DrawerTabId) => void;
  onSaveGame: () => void;
  onExitToMenu: () => void;
}

export function MobileBottomBar({
  activeSection,
  flags,
  onSelectSection,
  onOpenDrawer,
  onSaveGame,
  onExitToMenu,
}: MobileBottomBarProps) {
  const [moreOpen, setMoreOpen] = useState(false);
  const navLocked = flags.is_combat_active || flags.is_captive;
  const lockReason = flags.is_combat_active
    ? flags.combat_lock_reason || 'ใช้งานไม่ได้ขณะต่อสู้'
    : flags.captive_lock_reason || 'ใช้งานไม่ได้ขณะถูกขัง';

  return (
    <>
      {moreOpen && (
        <div className="mobile-more-sheet" role="menu" aria-label="เมนูเพิ่มเติม">
          <button
            type="button"
            className="mobile-more-sheet__item"
            onClick={() => {
              setMoreOpen(false);
              onOpenDrawer('party');
            }}
          >
            <span>
              ปาร์ตี้{(flags.party_count ?? 0) > 0 ? ` (${flags.party_count})` : ''}
            </span>
          </button>
          {flags.can_access_town_services && (
            <button
              type="button"
              className="mobile-more-sheet__item"
              disabled={navLocked}
              onClick={() => {
                setMoreOpen(false);
                onSelectSection('town');
              }}
            >
              <span>ร้านค้า / กระดานภารกิจ</span>
              {navLocked && <span style={{ color: 'var(--color-hp)', fontSize: 12 }}>{lockReason}</span>}
            </button>
          )}
          <button
            type="button"
            className="mobile-more-sheet__item"
            onClick={() => {
              setMoreOpen(false);
              onSaveGame();
            }}
          >
            <span>เซฟเกม</span>
          </button>
          <button
            type="button"
            className="mobile-more-sheet__item"
            onClick={() => {
              setMoreOpen(false);
              onSelectSection('settings');
            }}
          >
            <span>ตั้งค่า</span>
          </button>
          <button
            type="button"
            className="mobile-more-sheet__item"
            onClick={() => {
              setMoreOpen(false);
              onExitToMenu();
            }}
          >
            <span>เมนูหลัก</span>
          </button>
        </div>
      )}

      {/* แถบล่างมือถือ: ฉาก · ตัวละคร · เดินทาง · พัก · เพิ่มเติม */}
      <nav className="mobile-nav" aria-label="เมนูด้านล่าง">
        <button
          type="button"
          className={`mobile-nav__btn ${activeSection === 'scene' ? 'mobile-nav__btn--active' : ''}`}
          onClick={() => {
            setMoreOpen(false);
            onSelectSection('scene');
          }}
        >
          <span>ฉาก</span>
        </button>

        <button
          type="button"
          className="mobile-nav__btn"
          onClick={() => {
            setMoreOpen(false);
            onOpenDrawer('character');
          }}
        >
          <span>ตัวละคร</span>
        </button>

        <button
          type="button"
          aria-disabled={navLocked}
          title={navLocked ? lockReason : 'เดินทาง'}
          className={`mobile-nav__btn ${activeSection === 'travel' ? 'mobile-nav__btn--active' : ''} ${
            navLocked ? 'mobile-nav__btn--locked' : ''
          }`}
          onClick={() => {
            if (!navLocked) {
              setMoreOpen(false);
              onSelectSection('travel');
            }
          }}
        >
          <span>เดินทาง</span>
        </button>

        <button
          type="button"
          aria-disabled={navLocked}
          title={navLocked ? lockReason : 'พัก'}
          className={`mobile-nav__btn ${activeSection === 'rest' ? 'mobile-nav__btn--active' : ''} ${
            navLocked ? 'mobile-nav__btn--locked' : ''
          }`}
          onClick={() => {
            if (!navLocked) {
              setMoreOpen(false);
              onSelectSection('rest');
            }
          }}
        >
          <span>พัก</span>
        </button>

        <button
          type="button"
          className={`mobile-nav__btn ${moreOpen ? 'mobile-nav__btn--active' : ''}`}
          onClick={() => setMoreOpen((v) => !v)}
        >
          <span>เพิ่มเติม</span>
        </button>
      </nav>
    </>
  );
}
