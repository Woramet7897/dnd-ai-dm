import { CombatEnemyDTO } from '../../api/client';

interface EnemyGridProps {
  enemies: CombatEnemyDTO[];
  selectedTargetId: string | null;
  onSelectTarget: (enemyId: string) => void;
}

function formatCR(cr: number): string {
  if (cr === 0.125) return '1/8';
  if (cr === 0.25) return '1/4';
  if (cr === 0.5) return '1/2';
  return Number.isInteger(cr) ? String(cr) : String(cr);
}

export function EnemyGrid({ enemies, selectedTargetId, onSelectTarget }: EnemyGridProps) {
  if (enemies.length === 0) {
    return null;
  }
  const scrollable = enemies.length > 8;

  return (
    <section aria-label="ศัตรูในฉาก">
      <div className="combat-section-head">
        <span className="combat-section-head__title">ศัตรู ({enemies.filter((e) => !e.downed).length}/{enemies.length})</span>
        {scrollable && <span className="combat-section-head__hint">เลื่อนดูศัตรูทั้งหมดได้</span>}
      </div>
      <div className={`enemy-grid ${scrollable ? 'enemy-grid--scrollable' : ''}`}>
        {enemies.map((enemy) => {
          const isSelected = !enemy.downed && enemy.id === selectedTargetId;
          const pct = Math.max(0, Math.min(100, Math.round((enemy.hp_current / Math.max(1, enemy.hp_max)) * 100)));
          const cls = [
            'enemy-card',
            isSelected ? 'enemy-card--selected' : '',
            enemy.downed ? 'enemy-card--downed' : '',
          ]
            .filter(Boolean)
            .join(' ');

          return (
            <button
              key={enemy.id}
              type="button"
              className={cls}
              disabled={enemy.downed}
              aria-disabled={enemy.downed}
              aria-pressed={isSelected}
              onClick={() => {
                if (!enemy.downed) onSelectTarget(enemy.id);
              }}
            >
              <div className="enemy-card__head">
                <span className="enemy-card__name" title={enemy.name}>
                  {enemy.name}
                </span>
                {enemy.is_boss && !enemy.downed && (
                  <span className="combat-cond-pill combat-cond-pill--gold">
                    {enemy.phase2_active ? 'บอส · เฟส 2' : 'บอส'}
                  </span>
                )}
                {isSelected && <span className="enemy-card__target-badge">เป้าหมาย</span>}
                {enemy.downed && <span className="enemy-card__down-badge">พ่ายแพ้</span>}
              </div>

              <div className="enemy-card__stats tabular-nums">
                <span>
                  HP {enemy.hp_current}/{enemy.hp_max}
                  {(enemy.temp_hp ?? 0) > 0 ? ` +${enemy.temp_hp}` : ''}
                </span>
                <span>
                  AC {enemy.ac}
                  {enemy.challenge_rating != null ? ` · CR ${formatCR(enemy.challenge_rating)}` : ''}
                </span>
              </div>

              <div className="enemy-card__hp-track" role="progressbar" aria-valuenow={enemy.hp_current} aria-valuemin={0} aria-valuemax={enemy.hp_max}>
                <div className="enemy-card__hp-fill" style={{ width: `${pct}%` }} />
              </div>

              {(enemy.has_high_ground || enemy.conditions.length > 0) && (
                <div className="enemy-card__conds">
                  {enemy.has_high_ground && (
                    <span className="combat-cond-pill combat-cond-pill--gold">ที่สูง</span>
                  )}
                  {enemy.conditions.map((cond) => (
                    <span key={cond.id} className="combat-cond-pill" title={cond.duration ? `${cond.label_th} (${cond.duration} รอบ)` : cond.label_th}>
                      {cond.label_th}
                      {cond.duration ? ` ${cond.duration}` : ''}
                    </span>
                  ))}
                </div>
              )}
            </button>
          );
        })}
      </div>
    </section>
  );
}
