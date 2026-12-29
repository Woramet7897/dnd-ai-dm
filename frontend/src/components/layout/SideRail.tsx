import { ShellContextFlagsDTO } from '../../api/client';
import { DrawerTabId } from '../../context/GameContext';

interface SideRailProps {
  activeSection: string;
  flags: ShellContextFlagsDTO;
  onSelectSection: (section: string) => void;
  onOpenDrawer: (tab: DrawerTabId) => void;
  onSaveGame: () => void;
}

export function SideRail({
  activeSection,
  flags,
  onSelectSection,
  onOpenDrawer,
  onSaveGame,
}: SideRailProps) {
  const navLocked = Boolean(flags.is_combat_active || flags.is_captive || flags.turn_pending);
  const lockReason = flags.is_combat_active
    ? flags.combat_lock_reason || 'ใช้งานไม่ได้ขณะต่อสู้'
    : flags.turn_pending ? 'กลับไปที่ฉากเพื่อจบเทิร์นก่อน' : flags.captive_lock_reason || 'ใช้งานไม่ได้ขณะถูกขัง';
  const lockHint = flags.is_combat_active ? 'กำลังสู้' : flags.turn_pending ? 'รอจบเทิร์น' : 'ถูกขัง';

  return (
    <nav className="side-rail" aria-label="เมนูหลัก">
      {/* 1. ฉาก */}
      <button
        type="button"
        className={`side-rail__btn ${activeSection === 'scene' ? 'side-rail__btn--active' : ''}`}
        onClick={() => onSelectSection('scene')}
      >
        <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true">
          <path d="M4 20V9l8-5 8 5v11" />
          <path d="M10 20v-6h4v6" />
        </svg>
        <span>ฉาก</span>
      </button>

      {/* 2. ตัวละคร (Drawer trigger) */}
      <button
        type="button"
        className="side-rail__btn"
        onClick={() => onOpenDrawer('character')}
      >
        <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true">
          <circle cx="12" cy="8" r="4" />
          <path d="M4 21c1-4 4-6 8-6s7 2 8 6" />
        </svg>
        <span>ตัวละคร</span>
      </button>

      {/* 2.5 ปาร์ตี้ (Drawer trigger) */}
      <button
        type="button"
        className="side-rail__btn"
        onClick={() => onOpenDrawer('party')}
      >
        <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true">
          <circle cx="9" cy="8" r="3.5" />
          <path d="M2.5 20c.8-3.2 3.2-5 6.5-5s5.7 1.8 6.5 5" />
          <circle cx="17" cy="9" r="2.5" />
          <path d="M16 14.5c2.4.2 4.3 1.7 5 4.5" />
        </svg>
        <span>ปาร์ตี้</span>
        {(flags.party_count ?? 0) > 0 && (
          <span className="side-rail__badge tabular-nums">{flags.party_count}</span>
        )}
      </button>

      {/* 3. สัมภาระ (Drawer trigger placeholder) */}
      <button
        type="button"
        className="side-rail__btn"
        onClick={() => onOpenDrawer('inventory')}
      >
        <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true">
          <path d="M6 8h12l1 12H5z" />
          <path d="M9 8V6a3 3 0 0 1 6 0v2" />
        </svg>
        <span>สัมภาระ</span>
      </button>

      {/* 4. ภารกิจ (Drawer trigger placeholder) */}
      <button
        type="button"
        className="side-rail__btn"
        onClick={() => onOpenDrawer('quests')}
      >
        <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true">
          <path d="M6 3h9l4 4v14H6z" />
          <path d="M9 11h7M9 15h7" />
        </svg>
        <span>ภารกิจ</span>
      </button>

      {/* 5. เวทมนตร์ — ซ่อนถ้า has_spells เป็น false */}
      {flags.has_spells && (
        <button
          type="button"
          className="side-rail__btn"
          onClick={() => onOpenDrawer('spells')}
        >
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true">
            <path d="M12 3l2 6 6 2-6 2-2 6-2-6-6-2 6-2z" />
          </svg>
          <span>เวทมนตร์</span>
        </button>
      )}

      {/* 6. เดินทาง — ขณะต่อสู้/ถูกขังต้องเทาและบอกเหตุผล ห้ามซ่อน */}
      <button
        type="button"
        aria-disabled={navLocked}
        title={navLocked ? lockReason : 'เดินทาง'}
        className={`side-rail__btn ${activeSection === 'travel' ? 'side-rail__btn--active' : ''} ${
          navLocked ? 'side-rail__btn--locked' : ''
        }`}
        onClick={() => {
          if (!navLocked) onSelectSection('travel');
        }}
      >
        <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true">
          <circle cx="12" cy="12" r="9" />
          <path d="M15 9l-2 6-4 2 2-6z" />
        </svg>
        <span>เดินทาง</span>
        {navLocked && <span className="side-rail__lock-hint">{lockHint}</span>}
      </button>

      {/* 7. ร้านค้า/กระดาน — ซ่อนถ้าไม่ใช่เมืองที่มีร้าน/กระดาน; ถ้าอยู่ในเมืองและกำลังสู้/ถูกขัง ให้เทาและบอกเหตุผล */}
      {flags.can_access_town_services && (
        <button
          type="button"
          aria-disabled={navLocked}
          title={navLocked ? lockReason : 'ร้านค้าและกระดานภารกิจ'}
          className={`side-rail__btn ${activeSection === 'town' ? 'side-rail__btn--active' : ''} ${
            navLocked ? 'side-rail__btn--locked' : ''
          }`}
          onClick={() => {
            if (!navLocked) onSelectSection('town');
          }}
        >
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true">
            <path d="M3 9l2-5h14l2 5" />
            <path d="M5 9v11h14V9" />
            <path d="M9 20v-6h6v6" />
          </svg>
          <span>ร้านค้า/กระดาน</span>
          {navLocked && <span className="side-rail__lock-hint">{lockHint}</span>}
        </button>
      )}

      {/* 8. พัก — ขณะต่อสู้/ถูกขังต้องเทาและบอกเหตุผล ห้ามซ่อน */}
      <button
        type="button"
        aria-disabled={navLocked}
        title={navLocked ? lockReason : 'พักผ่อน'}
        className={`side-rail__btn ${activeSection === 'rest' ? 'side-rail__btn--active' : ''} ${
          navLocked ? 'side-rail__btn--locked' : ''
        }`}
        onClick={() => {
          if (!navLocked) onSelectSection('rest');
        }}
      >
        <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true">
          <path d="M3 20l9-15 9 15z" />
          <path d="M10 20l2-4 2 4" />
        </svg>
        <span>พัก</span>
        {navLocked && <span className="side-rail__lock-hint">{lockHint}</span>}
      </button>

      <div className="side-rail__spacer" />

      {/* 9. เซฟ */}
      <button
        type="button"
        className="side-rail__btn"
        onClick={onSaveGame}
      >
        <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true">
          <path d="M5 4h11l3 3v13H5z" />
          <path d="M8 4v5h7V4M8 20v-6h8v6" />
        </svg>
        <span>เซฟ</span>
      </button>

      {/* 10. ตั้งค่า */}
      <button
        type="button"
        className={`side-rail__btn ${activeSection === 'settings' ? 'side-rail__btn--active' : ''}`}
        onClick={() => onSelectSection('settings')}
      >
        <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true">
          <circle cx="12" cy="12" r="3" />
          <path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09a1.65 1.65 0 0 0-1-1.51 1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09a1.65 1.65 0 0 0 1.51-1 1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33h.09a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82v.09a1.65 1.65 0 0 0 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z" />
        </svg>
        <span>ตั้งค่า</span>
      </button>
    </nav>
  );
}
