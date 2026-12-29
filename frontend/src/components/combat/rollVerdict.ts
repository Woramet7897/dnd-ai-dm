import type { CombatLastRollDTO } from '../../api/client';

export function rollVerdict(roll: CombatLastRollDTO) {
  if (roll.opposed) {
    if (roll.success) return 'ชนะการทอย';
    return roll.total === roll.target_number ? 'เสมอ · ไม่สำเร็จ' : 'แพ้การทอย';
  }
  if (roll.critical) return 'คริติคอล!';
  if (roll.fumble) return 'Natural 1 · พลาด';
  return roll.success ? 'โดน!' : 'พลาด';
}
