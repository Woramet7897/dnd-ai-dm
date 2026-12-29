import type { CombatSpellOptionDTO, CombatStateDTO } from '../../api/client';

export function spellRecipient(spell: CombatSpellOptionDTO, combat: CombatStateDTO, allyId: string, enemyId: string | null) {
  switch (spell.target_mode) {
    case 'self_or_ally': {
      const name = allyId === 'player' ? 'ตัวเอง' : combat.allies.find(a => a.id === allyId)?.name;
      return { id: allyId, label: name ? 'ให้ ' + name : 'เลือกผู้รับเวทใหม่', missing: !name };
    }
    case 'self': return { id: 'player', label: 'ใช้กับตัวเอง', missing: false };
    case 'all_allies': return { id: undefined, label: 'ใช้กับทั้งกลุ่ม', missing: false };
    default: return { id: enemyId, label: '', missing: spell.target_mode === 'single_enemy' && !enemyId };
  }
}

/** Missing enemy IDs are unreachable. Zero means the caster can touch without moving. */
export function spellTarget(spell: CombatSpellOptionDTO, targetId: string | null) {
  const costs = spell.touch_walk_ft;
  const walk = targetId ? costs?.[targetId] : undefined;
  const unreachable = costs != null && walk == null;
  const reason = spell.disabled_reason || (unreachable ? 'เดินเข้าไม่ถึงระยะสัมผัส 5 ฟุต' : '');
  const range = walk == null ? '' : walk > 0 ? `เดินให้ ${walk} ฟุต · สัมผัส 5 ฟุต` : 'อยู่ในระยะสัมผัส 5 ฟุต';
  return { disabled: !spell.available || unreachable, reason, range };
}
