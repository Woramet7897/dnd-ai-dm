import { useState } from 'react';
import {
  CombatActionRequest,
  CombatSpellOptionDTO,
  CombatStateDTO,
} from '../../api/client';
import { ActionChips } from './ActionChips';
import { spellRecipient, spellTarget } from './spellTarget';
import { SpellRecipientPicker, type SpellRecipient } from './SpellRecipientPicker';

interface CombatActionPanelProps {
  combat: CombatStateDTO;
  recipient: SpellRecipient;
  selectedTargetId: string | null;
  selectedActorId?: string;
  onSelectActor?: (actorId: string) => void;
  busy: boolean;
  playerDowned?: boolean;
  onAction: (req: CombatActionRequest) => void;
  onCompanionAction?: (actionType: 'attack' | 'heal' | 'defend' | 'class_skill' | 'revive_player', reviveMethod?: 'help' | 'potion') => void;
  onEndTurnClick: () => void;
}

export function CombatActionPanel({
  combat, recipient,
  selectedTargetId,
  selectedActorId = 'player',
  onSelectActor,
  busy,
  playerDowned = false,
  onAction,
  onCompanionAction,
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
  const selectedEnemy = selectedTargetId
    ? livingEnemies.find((e) => e.id === selectedTargetId) ?? null
    : null;
  const hasLivingTarget = Boolean(selectedEnemy);
  const canAttack = !busy && econ.actions_remaining > 0 && hasLivingTarget;
  const canWeaponAction = canAttack && combat.weapon_actions_available;
  const canShove = !busy && econ.bonus_remaining > 0 && hasLivingTarget;

  const ctrlAlly =
    selectedActorId !== 'player'
      ? combat.allies.find((a) => a.id === selectedActorId && !a.downed) ?? null
      : playerDowned
        ? combat.allies.find((a) => !a.downed) ?? null
        : null;
  const hasHealingPotion = combat.consumables.some(
    (it) => it.item_id === 'healing_potion' && it.quantity > 0,
  );

  const readyAllies = combat.allies.filter((a) => !a.downed && (a.actions_remaining ?? 0) > 0);
  const allAlliesSpent = combat.allies.every((a) => a.downed || (a.actions_remaining ?? 0) <= 0);
  const allTeamSpent = econ.actions_remaining <= 0 && allAlliesSpent;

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

  let guideText = '';
  if (ctrlAlly) {
    const actRem = ctrlAlly.actions_remaining ?? 0;
    if (actRem <= 0) {
      guideText =
        econ.actions_remaining > 0
          ? `${ctrlAlly.name} ใช้ Action แล้ว · สลับกลับไปที่ ${combat.player_name} หรือกด "จบเทิร์น"`
          : readyAllies.length > 0
            ? `${ctrlAlly.name} ใช้ Action แล้ว · เลือกสหายที่ยังพร้อม หรือกด "จบเทิร์น"`
            : `${ctrlAlly.name} ใช้ Action แล้ว · ทุกคนใช้ครบแล้ว กด "จบเทิร์น" ได้เลย`;
    } else if (!hasLivingTarget) {
      guideText = `กำลังบังคับ ${ctrlAlly.name} · คลิกเลือกศัตรูด้านบนก่อนโจมตี`;
    } else {
      guideText = `กำลังบังคับ ${ctrlAlly.name} · เป้าหมาย: ${selectedEnemy?.name} · เลือกโจมตี สกิลคลาส หรือตั้งรับ`;
    }
  } else if (econ.actions_remaining <= 0) {
    guideText =
      readyAllies.length > 0
        ? `${combat.player_name} ใช้ Action แล้ว · สลับไปสั่ง ${readyAllies[0].name} หรือกด "จบเทิร์น" เพื่อให้สหายโจมตีอัตโนมัติ`
        : `${combat.player_name} ใช้ Action แล้ว · กด "จบเทิร์น" เพื่อเริ่มรอบศัตรู`;
  } else if (!hasLivingTarget) {
    guideText = `กำลังบังคับ ${combat.player_name} · คลิกเลือกศัตรูด้านบนก่อนโจมตี`;
  } else {
    guideText = `กำลังบังคับ ${combat.player_name} · เป้าหมาย: ${selectedEnemy?.name} · เลือกโจมตี ท่าอาวุธ หรือเวท/ไอเทม`;
  }

  return (
    <section className="combat-panel" aria-label="แผงคำสั่งต่อสู้">
      {/* Unified BG3-style Party Switcher */}
      {combat.allies.length > 0 && (
        <div className="combat-party-switcher" role="tablist" aria-label="เลือกตัวละครที่จะบังคับ">
          <div className="combat-party-switcher__label">เลือกตัวละครที่จะบังคับ:</div>
          <div className="combat-party-switcher__tabs">
            <button
              type="button"
              role="tab"
              aria-selected={!ctrlAlly}
              disabled={playerDowned}
              className={`combat-actor-tab ${!ctrlAlly ? 'combat-actor-tab--active' : ''} ${
                playerDowned
                  ? 'combat-actor-tab--downed'
                  : econ.actions_remaining <= 0
                    ? 'combat-actor-tab--spent'
                    : ''
              }`}
              onClick={() => {
                if (!playerDowned) onSelectActor?.('player');
              }}
            >
              <span className="combat-actor-tab__top">
                <span>{combat.player_name} (คุณ)</span>
                <span
                  className={`combat-actor-tab__badge ${
                    playerDowned
                      ? 'combat-actor-tab__badge--downed'
                      : econ.actions_remaining <= 0
                        ? 'combat-actor-tab__badge--spent'
                        : ''
                  }`}
                >
                  {playerDowned ? 'ล้มลง (0 HP)' : econ.actions_remaining > 0 ? 'Action พร้อม' : 'ใช้ Action แล้ว'}
                </span>
              </span>
              <span className="combat-actor-tab__meta tabular-nums">
                <span>
                  HP {combat.player_hp_current}/{combat.player_hp_max} · AC {combat.player_ac}
                </span>
                <span>เดิน {econ.movement_ft}ft</span>
              </span>
            </button>

            {combat.allies.map((ally) => {
              const isActive = ctrlAlly?.id === ally.id;
              const actRem = ally.actions_remaining ?? 0;
              return (
                <button
                  key={ally.id}
                  type="button"
                  role="tab"
                  aria-selected={isActive}
                  disabled={ally.downed}
                  className={`combat-actor-tab ${isActive ? 'combat-actor-tab--active' : ''} ${
                    ally.downed ? 'combat-actor-tab--downed' : actRem <= 0 ? 'combat-actor-tab--spent' : ''
                  }`}
                  onClick={() => {
                    if (!ally.downed) onSelectActor?.(ally.id);
                  }}
                >
                  <span className="combat-actor-tab__top">
                    <span>{ally.name}</span>
                    <span
                      className={`combat-actor-tab__badge ${
                        ally.downed
                          ? 'combat-actor-tab__badge--downed'
                          : actRem <= 0
                            ? 'combat-actor-tab__badge--spent'
                            : ''
                      }`}
                    >
                      {ally.downed ? 'ล้มลง' : actRem > 0 ? 'Action พร้อม' : 'ใช้ Action แล้ว'}
                    </span>
                  </span>
                  <span className="combat-actor-tab__meta tabular-nums">
                    <span>
                      {ally.class_name || 'สหาย'} Lv.{ally.level ?? 1} · HP {ally.hp_current}/{ally.hp_max}
                    </span>
                    <span>AC {ally.ac}</span>
                  </span>
                </button>
              );
            })}
          </div>
        </div>
      )}

      {/* Next-Step Guide Bar + Active Economy Chips */}
      <div className="combat-guide-bar" role="status">
        <span className="combat-guide-bar__text">{guideText}</span>
        {!ctrlAlly ? (
          <ActionChips economy={econ} />
        ) : (
          <div className="action-chips" aria-label="ทรัพยากรของสหาย">
            <span
              className={`action-chip ${
                (ctrlAlly.actions_remaining ?? 0) > 0 ? 'action-chip--ready' : 'action-chip--spent'
              }`}
            >
              <span>Action</span>
              <strong className="tabular-nums">
                {(ctrlAlly.actions_remaining ?? 0) > 0 ? '✓ พร้อม' : 'ใช้แล้ว'}
              </strong>
            </span>
            <span className="action-chip action-chip--move">
              <span>เดิน</span>
              <strong className="tabular-nums">{ctrlAlly.movement_ft ?? 30}ft</strong>
            </span>
          </div>
        )}
      </div>

      {/* ── Companion Controls View ────────────────────────────────────────── */}
      {ctrlAlly ? (
        (() => {
          const actRem = ctrlAlly.actions_remaining ?? 0;
          const skRem = ctrlAlly.class_skill_remaining ?? 0;
          const skMax = ctrlAlly.class_skill_max ?? 0;
          const skNeedsEnemy = ctrlAlly.class_skill_needs_enemy ?? true;
          const atkDisabled = busy || actRem <= 0 || !hasLivingTarget;
          const skillDisabled = busy || actRem <= 0 || skRem <= 0 || (skNeedsEnemy && !hasLivingTarget);
          const healDisabled = busy || actRem <= 0 || (ctrlAlly.heals_remaining ?? 0) <= 0;
          const defendDisabled = busy || actRem <= 0;

          return (
            <div className="combat-ally-actions-grid" aria-label={`คำสั่งบังคับ ${ctrlAlly.name}`}>
              {playerDowned && (
                <button
                  type="button"
                  className="btn-gold combat-ally-card-btn"
                  disabled={busy || actRem <= 0}
                  aria-disabled={busy || actRem <= 0}
                  onClick={() => onCompanionAction?.('revive_player', hasHealingPotion ? 'potion' : 'help')}
                >
                  <span className="combat-ally-card-btn__head">
                    <span>
                      {hasHealingPotion ? 'ป้อนยาฟื้นสติ (Healing Potion)' : 'พยุงฟื้นสติ (Help)'}
                    </span>
                    <span className="combat-btn-hint">{actRem <= 0 ? 'Action ใช้แล้ว' : 'Action'}</span>
                  </span>
                  <span className="combat-btn-desc">
                    {hasHealingPotion
                      ? 'ใช้ Healing Potion ปลุกผู้เล่นฟื้นคืนสติ (+2d4+2 HP)'
                      : 'ช่วยพยุงผู้เล่นฟื้นคืนสติทันที (1 HP) เพื่อกลับมาสู้ต่อ'}
                  </span>
                </button>
              )}
              {playerDowned && hasHealingPotion && (
                <button type="button" className="btn-ghost combat-ally-card-btn"
                  disabled={busy || actRem <= 0}
                  onClick={() => onCompanionAction?.('revive_player', 'help')}>
                  พยุงฟื้นสติ (Help) · 1 HP โดยไม่ใช้ยา
                </button>
              )}

              <button
                type="button"
                className={`${playerDowned ? 'btn-ghost' : 'btn-gold'} combat-ally-card-btn`}
                disabled={atkDisabled}
                aria-disabled={atkDisabled}
                onClick={() => onCompanionAction?.('attack')}
              >
                <span className="combat-ally-card-btn__head">
                  <span>โจมตี ({ctrlAlly.primary_attack_label || 'อาวุธหลัก'})</span>
                  <span className="combat-btn-hint">
                    {actRem <= 0 ? 'Action ใช้แล้ว' : !hasLivingTarget ? 'เลือกศัตรูก่อน' : 'Action'}
                  </span>
                </span>
                <span className="combat-btn-desc">เมื่อใช้อาวุธประชิด สหายจะเดินเข้าหาเป้าหมายโดยใช้ระยะเดินที่เหลือ</span>
              </button>

              {skMax > 0 && ctrlAlly.class_skill_name && (
                <button
                  type="button"
                  className="btn-ghost combat-ally-card-btn"
                  disabled={skillDisabled}
                  aria-disabled={skillDisabled}
                  onClick={() => onCompanionAction?.('class_skill')}
                >
                  <span className="combat-ally-card-btn__head">
                    <span>
                      {ctrlAlly.class_skill_name} ({skRem}/{skMax})
                    </span>
                    <span className="combat-btn-hint">
                      {actRem <= 0
                        ? 'Action ใช้แล้ว'
                        : skRem <= 0
                          ? 'ใช้ครบแล้ว'
                          : skNeedsEnemy && !hasLivingTarget
                            ? 'เลือกศัตรูก่อน'
                            : 'Action'}
                    </span>
                  </span>
                  <span className="combat-btn-desc">{ctrlAlly.class_skill_desc_th}</span>
                </button>
              )}

              {ctrlAlly.can_heal && (
                <button
                  type="button"
                  className="btn-ghost combat-ally-card-btn"
                  disabled={healDisabled}
                  aria-disabled={healDisabled}
                  onClick={() => onCompanionAction?.('heal')}
                >
                  <span className="combat-ally-card-btn__head">
                    <span>รักษาพันธมิตร (เหลือ {ctrlAlly.heals_remaining ?? 0})</span>
                    <span className="combat-btn-hint">
                      {actRem <= 0
                        ? 'Action ใช้แล้ว'
                        : (ctrlAlly.heals_remaining ?? 0) <= 0
                          ? 'หมดโควตา'
                          : 'Action'}
                    </span>
                  </span>
                  <span className="combat-btn-desc">ฟื้นฟู HP ให้พันธมิตรที่บาดเจ็บมากที่สุด</span>
                </button>
              )}

              <button
                type="button"
                className="btn-ghost combat-ally-card-btn"
                disabled={defendDisabled}
                aria-disabled={defendDisabled}
                onClick={() => onCompanionAction?.('defend')}
              >
                <span className="combat-ally-card-btn__head">
                  <span>ตั้งรับ (Dodge)</span>
                  <span className="combat-btn-hint">{actRem <= 0 ? 'Action ใช้แล้ว' : 'Action'}</span>
                </span>
                <span className="combat-btn-desc">ศัตรูโจมตีใส่ {ctrlAlly.name} เสียเปรียบ 1 รอบ</span>
              </button>
            </div>
          );
        })()
      ) : (
        /* ── Player Controls View ──────────────────────────────────────────── */
        <>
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
                  <span>Defensive Flourish (+{mods.bardic_die} ดาเมจ &amp; +3 AC · เหลือ {mods.bardic_inspiration_current})</span>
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
                    : weapon?.ranged ? 'โจมตีระยะไกล' : 'เดินเข้าประชิดอัตโนมัติโดยใช้ระยะเดินที่เหลือ'
              }
              onClick={handlePrimaryAttack}
            >
              <span>โจมตี ({weapon?.name ?? 'Attack'})</span>
              <span className="combat-attack-btn__meta tabular-nums">
                {econ.actions_remaining <= 0
                  ? 'Action ใช้แล้ว'
                  : !hasLivingTarget
                    ? 'คลิกเลือกศัตรูก่อน'
                    : weapon
                      ? `+${weapon.attack_bonus} · ${weapon.damage}${mods.has_extra_attack ? ' · Extra Attack ×2' : ''}`
                      : 'Action'}
              </span>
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
              {weapon?.weapon_action_desc && (
                <span className="combat-btn-desc">{weapon.weapon_action_desc}</span>
              )}
              <span className="combat-btn-hint">
                {!combat.weapon_actions_available
                  ? 'คูลดาวน์ (พักสั้น)'
                  : econ.actions_remaining <= 0
                    ? 'Action ใช้แล้ว'
                    : 'Action'}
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
              <span className="combat-btn-desc">ดันศัตรูถอยหลัง (Athletics)</span>
              <span className="combat-btn-hint">
                {econ.bonus_remaining <= 0 ? 'Bonus ใช้แล้ว' : 'Bonus'}
              </span>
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
              <span className="combat-btn-desc">ทำให้ศัตรูล้ม (Prone)</span>
              <span className="combat-btn-hint">
                {econ.bonus_remaining <= 0 ? 'Bonus ใช้แล้ว' : 'Bonus'}
              </span>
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
                  {ab.description_th && <span className="combat-btn-desc">{ab.description_th}</span>}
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
              <span className="combat-btn-desc">
                {combat.has_spells ? 'เปิดรายการร่ายเวทและใช้ของ' : 'เปิดรายการของในสนามรบ'}
              </span>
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
                  <SpellRecipientPicker combat={combat} recipient={recipient} busy={busy} />
                  {combat.spells.length === 0 ? (
                    <div className="combat-menu-empty">ไม่มีเวทมนตร์ที่พร้อมใช้</div>
                  ) : (
                    combat.spells.map((sp) => {
                      const receiver = spellRecipient(sp, combat, recipient.id, selectedTargetId);
                      const needsEnemy = sp.target_mode === 'single_enemy' && !hasLivingTarget;
                      const availability = spellTarget(sp, receiver.id ?? null);
                      const disabled = busy || availability.disabled || needsEnemy || receiver.missing;
                      return (
                        <div key={sp.spell_id} className="combat-menu-row">
                          <div className="combat-menu-row__info">
                            <div className="combat-menu-row__title">
                              <span>{sp.name}</span>
                              <span className="tag-pill">
                                {sp.level === 0 ? 'Cantrip' : `Lv.${sp.level}`}
                              </span>
                              <span className="tag-pill combat-bonus-pill">
                                {sp.action_cost === 'reaction' ? 'Reaction' : sp.action_cost === 'bonus_action' ? 'Bonus Action' : 'Action'}
                              </span>
                              {sp.concentration && <span className="tag-pill">สมาธิ</span>}
                            </div>
                            {receiver.label && <div className="combat-menu-row__desc">{receiver.label}</div>}
                            {availability.range && <div className="combat-menu-row__desc">{availability.range}</div>}
                            {sp.summary && <div className="combat-menu-row__desc">{sp.summary}</div>}
                            {sp.description_th && (
                              <div className="combat-menu-row__desc">{sp.description_th}</div>
                            )}
                            {availability.reason && (
                              <div className="combat-menu-row__reason">{availability.reason}</div>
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
                              title={disabled ? availability.reason || 'เลือกเป้าหมายศัตรู' : undefined}
                              onClick={() =>
                                onAction({
                                  action_type: 'spell',
                                  spell_id: sp.spell_id,
                                  target_id: receiver.id,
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
        </>
      )}

      {/* Bottom bar: Shared End Turn + team readiness hint */}
      <div className="combat-footer-row">
        <div className="combat-footer-hint">
          {playerDowned
            ? 'สั่งสหายเสร็จแล้ว กด "ทอย Death Save" ด้านบนเพื่อดำเนินรอบต่อ (ศัตรูจะโจมตีสหายที่ยังยืนอยู่)'
            : allTeamSpent
              ? 'ทุกคนใช้ Action ครบแล้ว กด "จบเทิร์น" ได้เลย'
              : readyAllies.length > 0
                ? 'สหายที่ยังไม่ได้สั่งจะโจมตีอัตโนมัติเมื่อจบเทิร์น'
                : ''}
        </div>

        {!playerDowned && (
          <button
            type="button"
            className={econ.actions_remaining === 0 ? 'btn-gold combat-end-turn-btn' : 'btn-ghost combat-end-turn-btn'}
            disabled={busy}
            onClick={onEndTurnClick}
          >
            {busy ? 'กำลังประมวลผล...' : 'จบเทิร์น'}
          </button>
        )}
      </div>
    </section>
  );
}
