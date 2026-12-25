import { TurnOrderChipDTO } from '../../api/client';

interface TurnOrderBarProps {
  round: number;
  turnOrder: TurnOrderChipDTO[];
}

export function TurnOrderBar({ round, turnOrder }: TurnOrderBarProps) {
  return (
    <div className="turn-order-bar" role="region" aria-label="ลำดับเทิร์นการต่อสู้">
      <span className="turn-order-bar__round en-kicker tabular-nums">ROUND {round}</span>
      <div className="turn-order-bar__list">
        {turnOrder.map((chip) => {
          const sideLabel =
            chip.side === 'player' ? 'คุณ' : chip.side === 'ally' ? 'พันธมิตร' : 'ศัตรู';
          const cls = [
            'turn-chip',
            chip.is_current ? 'turn-chip--current' : '',
            chip.is_downed ? 'turn-chip--downed' : '',
            `turn-chip--${chip.side}`,
          ]
            .filter(Boolean)
            .join(' ');
          return (
            <span
              key={chip.id}
              className={cls}
              title={`${chip.name} (${sideLabel}) · Initiative ${chip.initiative}`}
            >
              <span className="turn-chip__name">{chip.name}</span>
              {chip.is_downed && <span className="turn-chip__state">ล้ม</span>}
            </span>
          );
        })}
      </div>
    </div>
  );
}
