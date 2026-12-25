import { CombatVictoryDTO } from '../../api/client';
import { CurrencyBadge } from '../shared/CurrencyBadge';

interface VictoryOutcomeCardProps {
  victory: CombatVictoryDTO;
  onContinue: () => void;
}

export function VictoryOutcomeCard({ victory, onContinue }: VictoryOutcomeCardProps) {
  return (
    <section className="outcome-card outcome-card--victory" aria-label="ชัยชนะในการต่อสู้">
      <div className="outcome-card__kicker en-kicker">VICTORY</div>
      <h1 className="outcome-card__title">
        {victory.pacifist_victory ? 'ยุติการต่อสู้โดยสันติ!' : 'ชัยชนะ!'}
      </h1>
      <p className="outcome-card__summary th-prose">{victory.summary_th}</p>

      <div className="outcome-details">
        <div className="outcome-detail-row">
          <span className="outcome-detail-row__label">ค่าประสบการณ์</span>
          <span className="outcome-detail-row__val tabular-nums">+{victory.xp_gained} XP</span>
        </div>

        {victory.gold_looted > 0 && (
          <div className="outcome-detail-row">
            <span className="outcome-detail-row__label">ทองที่ได้รับ</span>
            <span className="outcome-detail-row__val">
              <CurrencyBadge
                currency={{ gp: victory.gold_looted, sp: 0, cp: 0, text: `${victory.gold_looted} G` }}
                showAll={false}
                compact
              />
            </span>
          </div>
        )}

        {victory.items_looted.length > 0 && (
          <div className="outcome-detail-row">
            <span className="outcome-detail-row__label">ไอเทมที่ได้รับ</span>
            <span className="outcome-detail-row__val">{victory.items_looted.join(', ')}</span>
          </div>
        )}

        {victory.leveled_up && (
          <div className="outcome-detail-row">
            <span className="outcome-detail-row__label">เลเวลอัป!</span>
            <span className="outcome-detail-row__val tag-pill tag-pill--gold">
              เลื่อนระดับเป็น Lv.{victory.new_level}
            </span>
          </div>
        )}
      </div>

      <div className="outcome-card__actions">
        <button type="button" className="btn-gold" onClick={onContinue}>
          กลับสู่ฉาก
        </button>
      </div>
    </section>
  );
}
