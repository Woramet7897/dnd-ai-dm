import { useState } from 'react';
import { apiClient, DrawerSpellDTO, DrawerSpellsDTO, SceneStateDTO } from '../../api/client';

interface SpellsTabProps {
  party: NonNullable<SceneStateDTO['drawer_party']>['companions'];
  spells: DrawerSpellsDTO;
  onStateUpdated: (next: SceneStateDTO, message?: string) => void;
  onNotice: (msg: string) => void;
}

function DotMeter({ current, max }: { current: number; max: number }) {
  return (
    <span className="dot-meter" aria-label={`เหลือ ${current} จาก ${max}`}>
      {Array.from({ length: max }).map((_, idx) => (
        <span
          key={idx}
          className={`dot-meter__dot ${idx < current ? 'dot-meter__dot--full' : ''}`}
        />
      ))}
    </span>
  );
}

export function SpellsTab({ party, spells, onStateUpdated, onNotice }: SpellsTabProps) {
  const [targets, setTargets] = useState<Record<string, string>>({});
  const [busyId, setBusyId] = useState<string | null>(null);
  const [slotChoices, setSlotChoices] = useState<Record<string, number>>({});

  if (!spells.has_spells) {
    return (
      <div className="drawer-section">
        <div className="drawer-empty">
          <div className="drawer-empty__title">ตัวละครนี้ไม่มีเวทมนตร์</div>
        </div>
      </div>
    );
  }

  const handleCast = async (sp: DrawerSpellDTO) => {
    setBusyId(sp.id);
    try {
      const chosenLevel =
        sp.level > 0
          ? slotChoices[sp.id] ?? sp.available_slot_levels[0] ?? sp.level
          : undefined;
      const res = await apiClient.castSpell(sp.id, chosenLevel, targets[sp.id]);
      onStateUpdated(res.state, res.message);
    } catch (err) {
      onNotice(err instanceof Error ? err.message : 'ร่ายเวทไม่สำเร็จ');
    } finally {
      setBusyId(null);
    }
  };

  const handleDropConc = async () => {
    setBusyId('__conc__');
    try {
      const res = await apiClient.dropConcentration();
      onStateUpdated(res.state, res.message);
    } catch (err) {
      onNotice(err instanceof Error ? err.message : 'เลิกสมาธิไม่สำเร็จ');
    } finally {
      setBusyId(null);
    }
  };

  const renderSpellRow = (sp: DrawerSpellDTO) => {
    const busy = busyId === sp.id;
    const canPickSlot = sp.level > 0 && sp.castable_out_of_combat && sp.available_slot_levels.length > 1;
    const activeSlot =
      sp.level > 0 ? slotChoices[sp.id] ?? sp.available_slot_levels[0] ?? sp.level : 0;

    return (
      <div key={sp.id} className="spell-row">
        <div className="spell-row__top">
          <span className="spell-row__name">{sp.name}</span>
          <div className="spell-row__tags">
            {sp.concentration && <span className="tag-pill tag-pill--gold">สมาธิ</span>}
            {!sp.castable_out_of_combat && sp.cast_disabled_reason && (
              <span className="tag-pill">{sp.cast_disabled_reason}</span>
            )}
          </div>
        </div>
        {sp.description && <div className="spell-row__desc">{sp.description}</div>}
        <div className="spell-row__actions">
          {sp.type === 'heal' && sp.target_type === 'all_allies' && <span>รักษาทั้งปาร์ตี้</span>}
          {sp.type === 'heal' && ['single_ally', 'self_or_ally'].includes(sp.target_type) && party.length > 0 && (
            <select className="slot-select" aria-label={'ผู้รับ ' + sp.name} value={targets[sp.id] || 'player'}
              onChange={e => setTargets({ ...targets, [sp.id]: e.target.value })}>
              <option value="player">ตัวเอง</option>
              {party.map(c => <option key={c.id} value={c.id}>{c.name} · HP {c.hp_current}/{c.hp_max}</option>)}
            </select>
          )}
          {canPickSlot && (
            <select
              className="slot-select"
              aria-label={`เลือกระดับสล็อตสำหรับ ${sp.name}`}
              value={activeSlot}
              onChange={(e) =>
                setSlotChoices((prev) => ({
                  ...prev,
                  [sp.id]: Number(e.target.value),
                }))
              }
            >
              {sp.available_slot_levels.map((lvl) => (
                <option key={lvl} value={lvl}>
                  สล็อต Lv.{lvl}
                </option>
              ))}
            </select>
          )}
          <button
            type="button"
            className={sp.castable_out_of_combat ? 'btn-gold btn-sm' : 'btn-ghost btn-sm'}
            disabled={busy || !sp.castable_out_of_combat}
            aria-disabled={!sp.castable_out_of_combat}
            title={sp.cast_disabled_reason ?? undefined}
            onClick={() => void handleCast(sp)}
          >
            {busy ? 'กำลังร่าย...' : 'ร่าย'}
          </button>
        </div>
      </div>
    );
  };

  return (
    <div className="drawer-section">
      {spells.slots.length > 0 && (
        <div className="drawer-block">
          <div className="drawer-block__label">สล็อตเวทมนตร์</div>
          <div className="slot-meter-list">
            {spells.slots.map((sl) => (
              <div key={sl.level} className="slot-meter-row">
                <span className="slot-meter-row__label">ระดับ {sl.level}</span>
                <DotMeter current={sl.current} max={sl.max} />
                <span className="tabular-nums muted">
                  {sl.current}/{sl.max}
                </span>
              </div>
            ))}
          </div>
        </div>
      )}

      {spells.concentration_spell_id && (
        <div className="conc-bar">
          <div>
            <span className="conc-bar__label">กำลังตั้งสมาธิ: </span>
            <strong>{spells.concentration_spell_name || spells.concentration_spell_id}</strong>
          </div>
          <button
            type="button"
            className="btn-ghost btn-sm"
            disabled={busyId === '__conc__'}
            onClick={() => void handleDropConc()}
          >
            เลิกสมาธิ
          </button>
        </div>
      )}

      {spells.cantrips.length > 0 && (
        <div className="drawer-block">
          <div className="drawer-block__label">Cantrip (เวทระดับ 0)</div>
          <div className="drawer-list">{spells.cantrips.map(renderSpellRow)}</div>
        </div>
      )}

      {spells.leveled_spells.length > 0 && (
        <div className="drawer-block">
          <div className="drawer-block__label">เวทมนตร์ระดับ 1+</div>
          <div className="drawer-list">{spells.leveled_spells.map(renderSpellRow)}</div>
        </div>
      )}
    </div>
  );
}
