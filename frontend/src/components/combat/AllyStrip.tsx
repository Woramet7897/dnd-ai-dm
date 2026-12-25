import { CombatAllyDTO } from '../../api/client';

interface AllyStripProps {
  allies: CombatAllyDTO[];
}

export function AllyStrip({ allies }: AllyStripProps) {
  if (allies.length === 0) {
    return null;
  }

  return (
    <div className="ally-strip" role="region" aria-label="พันธมิตรในสนามรบ">
      <span className="ally-strip__label">พันธมิตร</span>
      <div className="ally-strip__items">
        {allies.map((ally) => (
          <span
            key={ally.id}
            className={`ally-chip ${ally.downed ? 'ally-chip--downed' : ''}`}
            title={`${ally.name} · AC ${ally.ac}`}
          >
            <strong>{ally.name}</strong>
            <span className="tabular-nums">
              {ally.hp_current}/{ally.hp_max} HP · AC {ally.ac}
            </span>
            {ally.conditions.map((c) => (
              <span key={c.id} className="combat-cond-pill">
                {c.label_th}
              </span>
            ))}
          </span>
        ))}
      </div>
    </div>
  );
}
