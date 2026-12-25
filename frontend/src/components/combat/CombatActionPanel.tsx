import { useState } from 'react';
import {
  CombatActionRequest,
  CombatSpellOptionDTO,
  CombatStateDTO,
} from '../../api/client';

interface CombatActionPanelProps {
  combat: CombatStateDTO;
  selectedTargetId: string | null;
  busy: boolean;
  onAction: (req: CombatActionRequest) => void;
  onEndTurnClick: () => void;
}

export function CombatActionPanel({
  combat,
  selectedTargetId,
  busy,
  onAction,
  onEndTurnClick,
}: CombatActionPanelProps) {
  const [weaponIdx, setWeaponIdx] = useState(0);
  const [menuOpen, setMenuOpen] = useState(false);
  const [useDivineSmite, setUseDivineSmite] = useState(false);
  const [useRecklessAttack, setUseRecklessAttack] = useState(false);
  const [selectedManeuver, setSelectedManeuver] = useState<string>('');
  const [useFlourish, setUseFlourish] = useState(false);
  const [spellSlotChoice, setSpellSlotChoice] = useState<Record<string, number>>({});

  const econ = combat.action_economy;
  const safeWeaponIdx = Math.min(weaponIdx, Math.max(0, combat.weapons.length - 1));
  const weapon = combat.weapons[safeWeaponIdx];
  const livingEnemies = combat.enemies.filter((e) => !e.downed);
  const hasLivingTarget = Boolean(selectedTargetId && livingEnemies.some((e) => e.id === selectedTargetId));
  const canAttack = !busy && econ.actions_remaining > 0 && hasLivingTarget;
  const canWeaponAction = canAttack && combat.weapon_actions_available;
  const canShove = !busy && econ.bonus_remaining > 0 && hasLivingTarget;

  const mods = combat.attack_modifiers;
  const hasModifiers =
    mods.can_divine_smite ||
    mods.can_reckless_attack ||
    mods.maneuvers.length > 0 ||
    mods.can_defensive_flourish;

  const menuLabel = combat.has_spells
    ? `เวทมนตร์ / ไอเทม ${menuOpen ? '▴' : '▾'}`
    : `ไอเทม ${menuOpen ? '▴' : '▾'}`;

  const getSlotChoice = (sp: CombatSpellOptionDTO) =>
    spellSlotChoice[sp.spell_id] ?? sp.default_slot_level;

  const handlePrimaryAttack = () => {
    if (!canAttack) return;
    onAction({
      action_type: 'attack',
      target_id: selectedTargetId,
      weapon_index: safeWeaponIdx,
      use_divine_smite: mods.can_divine_smite && !weapon?.ranged ? useDivineSmite : false,
      use_reckless_attack: mods.can_reckless_attack && !weapon?.ranged ? useRecklessAttack : false,
      maneuver: selectedManeuver || null,
      use_flourish: mods.can_defensive_flourish ? useFlourish : false,
    });
  };

  return (
    <section className="combat-panel" aria-label="แผงคำสั่งต่อสู้">
      {/* Weapon selector if character has multiple weapons */}
      {combat.weapons.length > 1 && (
        <div className="combat-weapon-tabs" role="tablist" aria-label="เลือกอาวุธ">
          {combat.weapons.map((w) => (
            <button
              key={w.index}
              type="button"
              role="tab"
              aria-selected={safeWeaponIdx === w.index}
              className={`combat-weapon-tab ${safeWeaponIdx === w.index ? 'combat-weapon-tab--active' : ''}`}
              onClick={() => setWeaponIdx(w.index)}
            >
              <span>{w.name}</span>
              <span className="tabular-nums">+{w.attack_bonus} · {w.damage}</span>
            </button>
          ))}
        </div>
      )}

      {/* Real attack modifiers ONLY if character actually possesses them */}
      {hasModifiers && (
        <div className="combat-mods-row">
          {mods.can_divine_smite && !weapon?.ranged && (
            <label className="combat-mod-check">
              <input
                type="checkbox"
                checked={useDivineSmite}
                onChange={(e) => setUseDivineSmite(e.target.checked)}
              />
              <span>Divine Smite (+2d8 Radiant · 1 Slot)</span>
            </label>
          )}
          {mods.can_reckless_attack && !weapon?.ranged && (
            <label className="combat-mod-check">
              <input
                type="checkbox"
                checked={useRecklessAttack}
                onChange={(e) => setUseRecklessAttack(e.target.checked)}
              />
              <span>Reckless Attack (ได้เปรียบ Advantage)</span>
            </label>
          )}
          {mods.can_defensive_flourish && (
            <label className="combat-mod-check">
              <input
                type="checkbox"
                checked={useFlourish}
                onChange={(e) => setUseFlourish(e.target.checked)}
              />
              <span>Defensive Flourish (+1d6 ดาเมจ &amp; +3 AC · เหลือ {mods.bardic_inspiration_current})</span>
            </label>
          )}
          {mods.maneuvers.length > 0 && (
            <div className="combat-maneuver-group">
              <span className="combat-maneuver-label">
                Maneuver ({mods.superiority_dice_current}/{mods.superiority_dice_max}):
              </span>
              <select
                className="slot-select"
                value={selectedManeuver}
                onChange={(e) => setSelectedManeuver(e.target.value)}
                aria-label="เลือก Battle Master Maneuver"
              >
                <option value="">ไม่ใช้ (โจมตีปกติ)</option>
                {mods.maneuvers.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.name} ({m.desc})
                  </option>
                ))}
              </select>
            </div>
          )}
        </div>
      )}

      {/* Primary Attack CTA */}
      <div className="combat-primary-row">
        <button
          type="button"
          className="btn-gold combat-attack-btn"
          disabled={!canAttack}
          aria-disabled={!canAttack}
          title={
            econ.actions_remaining <= 0
              ? 'Action ในเทิร์นนี้ใช้ไปแล้ว'
              : !hasLivingTarget
                ? 'เลือกเป้าหมายศัตรูที่ยังมีชีวิตอยู่'
                : undefined
          }
          onClick={handlePrimaryAttack}
        >
          <span>โจมตี ({weapon?.name ?? 'Attack'})</span>
          {weapon && (
            <span className="combat-attack-btn__meta tabular-nums">
              +{weapon.attack_bonus} · {weapon.damage}
              {mods.has_extra_attack ? ' · Extra Attack ×2' : ''}
            </span>
          )}
        </button>

        <button
          type="button"
          className="btn-ghost combat-sec-btn"
          disabled={!canWeaponAction}
          aria-disabled={!canWeaponAction}
          title={
            !combat.weapon_actions_available
              ? 'ติดคูลดาวน์ (รีชาร์จเมื่อพักสั้น)'
              : econ.actions_remaining <= 0
                ? 'Action ใช้ไปแล้ว'
                : weapon?.weapon_action_desc
          }
          onClick={() =>
            onAction({
              action_type: 'weapon_action',
              target_id: selectedTargetId,
              weapon_index: safeWeaponIdx,
            })
          }
        >
          <span>{weapon?.weapon_action_name || 'ท่าไม้ตายอาวุธ'}</span>
          <span className="combat-btn-hint">
            {combat.weapon_actions_available ? 'Action' : 'คูลดาวน์'}
          </span>
        </button>
      </div>

      {/* Tactical Bonus Actions + Real Class Abilities */}
      <div className="combat-secondary-row">
        <button
          type="button"
          className="btn-ghost combat-chip-btn"
          disabled={!canShove}
          aria-disabled={!canShove}
          title={econ.bonus_remaining <= 0 ? 'Bonus Action ใช้ไปแล้ว' : 'ผลักศัตรูถอยหลัง 5 ฟุต (Athletics)'}
          onClick={() =>
            onAction({ action_type: 'shove', target_id: selectedTargetId, shove_type: 'push' })
          }
        >
          <span>ผลัก 5 ฟุต</span>
          <span className="combat-btn-hint">Bonus</span>
        </button>

        <button
          type="button"
          className="btn-ghost combat-chip-btn"
          disabled={!canShove}
          aria-disabled={!canShove}
          title={econ.bonus_remaining <= 0 ? 'Bonus Action ใช้ไปแล้ว' : 'ผลักศัตรูล้มคว่ำ (Prone)'}
          onClick={() =>
            onAction({ action_type: 'shove', target_id: selectedTargetId, shove_type: 'prone' })
          }
        >
          <span>ผลักล้มคว่ำ</span>
          <span className="combat-btn-hint">Bonus</span>
        </button>

        {combat.class_abilities.map((ab) => {
          const disabled = busy || !ab.available || (ab.needs_enemy_target && !hasLivingTarget);
          const costLabel =
            ab.action_cost === 'free' ? 'Free' : ab.action_cost === 'action' ? 'Action' : 'Bonus';
          return (
            <button
              key={ab.id}
              type="button"
              className="btn-ghost combat-chip-btn"
              disabled={disabled}
              aria-disabled={disabled}
              title={disabled ? ab.disabled_reason || ab.description_th : ab.description_th}
              onClick={() =>
                onAction({
                  action_type: 'class_ability',
                  class_action_id: ab.id,
                  target_id: ab.needs_enemy_target ? selectedTargetId : undefined,
                })
              }
            >
              <span>
                {ab.name}
                {ab.charges_max !== null && ab.charges_current !== null
                  ? ` (${ab.charges_current}/${ab.charges_max})`
                  : ''}
              </span>
              <span className="combat-btn-hint">
                {disabled && ab.disabled_reason ? ab.disabled_reason : costLabel}
              </span>
            </button>
          );
        })}

        <button
          type="button"
          className={`btn-ghost combat-chip-btn ${menuOpen ? 'combat-chip-btn--active' : ''}`}
          aria-expanded={menuOpen}
          onClick={() => setMenuOpen((v) => !v)}
        >
          <span>{menuLabel}</span>
          <span className="combat-btn-hint tabular-nums">
            {combat.has_spells ? combat.spells.length + combat.consumables.length : combat.consumables.length} รายการ
          </span>
        </button>
      </div>

      {/* Expandable Spells / Items Menu */}
      {menuOpen && (
        <div className="combat-drawer-menu">
          <div className="combat-menu-group">
            <div className="combat-menu-group__title">ไอเทมที่ใช้ในการต่อสู้</div>
            {combat.consumables.length === 0 ? (
              <div className="combat-menu-empty">ไม่มีไอเทมที่ใช้ในการต่อสู้</div>
            ) : (
              combat.consumables.map((item) => (
                <div key={item.item_id} className="combat-menu-row">
                  <div className="combat-menu-row__info">
                    <div className="combat-menu-row__title">
                      <span>{item.name} ×{item.quantity}</span>
                      <span className="tag-pill combat-bonus-pill">Bonus Action</span>
                    </div>
                    {item.description_th && (
                      <div className="combat-menu-row__desc">{item.description_th}</div>
                    )}
                    {!item.available && item.disabled_reason && (
                      <div className="combat-menu-row__reason">{item.disabled_reason}</div>
                    )}
                  </div>
                  <button
                    type="button"
                    className="btn-ghost btn-sm"
                    disabled={busy || !item.available}
                    aria-disabled={busy || !item.available}
                    title={item.disabled_reason || undefined}
                    onClick={() => onAction({ action_type: 'item', item_id: item.item_id })}
                  >
                    ใช้
                  </button>
                </div>
              ))
            )}
          </div>

          {combat.has_spells && (
            <div className="combat-menu-group">
              <div className="combat-menu-group__title">เวทมนตร์</div>
              {combat.spells.length === 0 ? (
                <div className="combat-menu-empty">ไม่มีเวทมนตร์ที่พร้อมใช้</div>
              ) : (
                combat.spells.map((sp) => {
                  const needsEnemy = sp.target_mode === 'single_enemy' && !hasLivingTarget;
                  const disabled = busy || !sp.available || needsEnemy;
                  return (
                    <div key={sp.spell_id} className="combat-menu-row">
                      <div className="combat-menu-row__info">
                        <div className="combat-menu-row__title">
                          <span>{sp.name}</span>
                          <span className="tag-pill">
                            {sp.level === 0 ? 'Cantrip' : `Lv.${sp.level}`}
                          </span>
                          <span className="tag-pill combat-bonus-pill">
                            {sp.action_cost === 'bonus_action' ? 'Bonus Action' : 'Action'}
                          </span>
                          {sp.concentration && <span className="tag-pill">สมาธิ</span>}
                        </div>
                        {sp.summary && <div className="combat-menu-row__desc">{sp.summary}</div>}
                        {sp.description_th && (
                          <div className="combat-menu-row__desc">{sp.description_th}</div>
                        )}
                        {!sp.available && sp.disabled_reason && (
                          <div className="combat-menu-row__reason">{sp.disabled_reason}</div>
                        )}
                      </div>

                      <div className="combat-menu-row__actions">
                        {sp.level > 0 && sp.available_slot_levels.length > 1 && (
                          <select
                            className="slot-select"
                            value={getSlotChoice(sp)}
                            onChange={(e) =>
                              setSpellSlotChoice((prev) => ({
                                ...prev,
                                [sp.spell_id]: Number(e.target.value),
                              }))
                            }
                            aria-label={`เลือกระดับสล็อตสำหรับ ${sp.name}`}
                          >
                            {sp.available_slot_levels.map((lvl) => (
                              <option key={lvl} value={lvl}>
                                Slot Lv.{lvl}
                              </option>
                            ))}
                          </select>
                        )}
                        <button
                          type="button"
                          className="btn-ghost btn-sm"
                          disabled={disabled}
                          aria-disabled={disabled}
                          title={disabled ? sp.disabled_reason || 'เลือกเป้าหมายศัตรู' : undefined}
                          onClick={() =>
                            onAction({
                              action_type: 'spell',
                              spell_id: sp.spell_id,
                              target_id: sp.target_mode === 'self_or_ally' ? undefined : selectedTargetId,
                              upcast_level: sp.level > 0 ? getSlotChoice(sp) : undefined,
                            })
                          }
                        >
                          ร่าย
                        </button>
                      </div>
                    </div>
                  );
                })
              )}
            </div>
          )}
        </div>
      )}

      {/* Bottom bar: D7 reserved slot (NO Flee button), §13.5 reserved slot (NO Parley), and End Turn */}
      <div className="combat-footer-row">
        <div className="combat-reserved-slots" aria-hidden="true">
          {/* D7: Flee button intentionally omitted until flee rules are approved in combat/. */}
          {/* §13.5: Parley button intentionally deferred to a later phase. */}
        </div>

        <button
          type="button"
          className={econ.actions_remaining === 0 ? 'btn-gold combat-end-turn-btn' : 'btn-ghost combat-end-turn-btn'}
          disabled={busy}
          onClick={onEndTurnClick}
        >
          {busy ? 'กำลังประมวลผล...' : 'จบเทิร์น'}
        </button>
      </div>
    </section>
  );
}
