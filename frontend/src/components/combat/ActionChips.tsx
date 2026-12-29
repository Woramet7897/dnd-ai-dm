import { ActionEconomyDTO } from '../../api/client';

interface ActionChipsProps {
  economy: ActionEconomyDTO;
}

export function ActionChips({ economy }: ActionChipsProps) {
  const actReady = economy.actions_remaining > 0;
  const bonusReady = economy.bonus_remaining > 0;
  const reactionReady = economy.reaction_remaining > 0;

  return (
    <div className="action-chips" role="status" aria-label="ทรัพยากรในเทิร์น">
      <span className={`action-chip ${actReady ? 'action-chip--ready' : 'action-chip--spent'}`}>
        <span>Action</span>
        <strong className="tabular-nums">
          {actReady
            ? economy.actions_max > 1
              ? `✓ พร้อม (${economy.actions_remaining}/${economy.actions_max})`
              : '✓ พร้อม'
            : 'ใช้แล้ว'}
        </strong>
      </span>
      <span className={`action-chip ${bonusReady ? 'action-chip--bonus' : 'action-chip--spent'}`}>
        <span>Bonus</span>
        <strong className="tabular-nums">
          {bonusReady
            ? economy.bonus_max > 1
              ? `พร้อม (${economy.bonus_remaining}/${economy.bonus_max})`
              : 'พร้อม'
            : 'ใช้แล้ว'}
        </strong>
      </span>
      <span className={`action-chip ${reactionReady ? 'action-chip--ready' : 'action-chip--spent'}`}>
        <span>Reaction</span>
        <strong>{reactionReady ? 'พร้อม' : 'ไม่พร้อม'}</strong>
      </span>
      <span className="action-chip action-chip--move">
        <span>เดิน</span>
        <strong className="tabular-nums">{economy.movement_ft}ft</strong>
      </span>
    </div>
  );
}
