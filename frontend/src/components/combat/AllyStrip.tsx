import { CombatAllyDTO } from '../../api/client';

interface AllyStripProps {
  allies: CombatAllyDTO[];
  selectedActorId?: string;
  onSelectActor?: (actorId: string) => void;
}

export function AllyStrip({ allies, selectedActorId = 'player', onSelectActor }: AllyStripProps) {
  if (allies.length === 0) {
    return null;
  }

  return (
    <div className="ally-strip" role="region" aria-label="พันธมิตรในสนามรบ">
      <span className="ally-strip__label">พันธมิตร (คลิกเพื่อบังคับ)</span>
      <div className="ally-strip__items">
        {allies.map((ally) => {
          const active = selectedActorId === ally.id;
          const clickable = Boolean(onSelectActor && !ally.downed);
          return (
            <button
              key={ally.id}
              type="button"
              className={`ally-chip ${ally.downed ? 'ally-chip--downed' : ''} ${active ? 'ally-chip--active' : ''}`}
              disabled={!clickable}
              aria-pressed={active}
              title={`${ally.name} · ${ally.class_name || ''} Lv.${ally.level ?? 1} · AC ${ally.ac}`}
              onClick={() => onSelectActor?.(active ? 'player' : ally.id)}
            >
              <strong>{ally.name}</strong>
              <span className="tabular-nums">
                {ally.hp_current}/{ally.hp_max} HP · AC {ally.ac}
                {typeof ally.actions_remaining === 'number' && !ally.downed
                  ? ` · Act ${ally.actions_remaining}`
                  : ''}
              </span>
              {ally.conditions.map((c) => (
                <span key={c.id} className="combat-cond-pill">
                  {c.label_th}
                </span>
              ))}
            </button>
          );
        })}
      </div>
    </div>
  );
}
