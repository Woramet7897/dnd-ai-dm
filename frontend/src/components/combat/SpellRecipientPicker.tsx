import type { CombatStateDTO } from '../../api/client';

export interface SpellRecipient {
  id: string;
  select: (id: string) => void;
}

export function SpellRecipientPicker({ combat, recipient, busy }: {
  combat: CombatStateDTO;
  recipient: SpellRecipient;
  busy: boolean;
}) {
  if (!combat.spells.some(spell => spell.target_mode === 'self_or_ally')) return null;
  return (
    <label className="spell-recipient">
      ผู้รับเวทรักษา / บัฟเดี่ยว
      <select className="slot-select" value={recipient.id} disabled={busy}
        onChange={e => recipient.select(e.target.value)}>
        <option value="player">ตัวเอง · HP {combat.player_hp_current}/{combat.player_hp_max}</option>
        {combat.allies.map((ally, index) => (
          <option key={ally.id} value={ally.id}>
            {index + 1}. {ally.name} · HP {ally.hp_current}/{ally.hp_max}{ally.downed ? ' · ล้ม' : ''}
          </option>
        ))}
      </select>
    </label>
  );
}
