import { CombatDefeatDTO } from '../../api/client';
import { CurrencyBadge } from '../shared/CurrencyBadge';

interface DefeatOutcomeViewProps {
  defeat: CombatDefeatDTO;
  onContinue: () => void;
}

export function DefeatOutcomeView({ defeat, onContinue }: DefeatOutcomeViewProps) {
  return (
    <section className="outcome-card outcome-card--defeat" aria-label={defeat.title_th}>
      <div className="outcome-card__kicker en-kicker">COMBAT OUTCOME</div>
      <h1 className="outcome-card__title">{defeat.title_th}</h1>
      <p className="outcome-card__summary th-prose">{defeat.summary_th}</p>

      <div className="outcome-details">
        <div className="outcome-detail-row">
          <span className="outcome-detail-row__label">พลังชีวิตหลังเหตุการณ์</span>
          <span className="outcome-detail-row__val tabular-nums">
            {defeat.hp_after}/{defeat.hp_max} HP
          </span>
        </div>

        {defeat.outcome === 'robbed_and_left' && (
          <>
            {defeat.relocated_to_name && (
              <div className="outcome-detail-row">
                <span className="outcome-detail-row__label">สถานที่ที่ฟื้น</span>
                <span className="outcome-detail-row__val">{defeat.relocated_to_name}</span>
              </div>
            )}
            <div className="outcome-detail-row">
              <span className="outcome-detail-row__label">ทองที่สูญเสีย</span>
              <span className="outcome-detail-row__val">
                {defeat.gold_lost > 0 ? (
                  <CurrencyBadge
                    currency={{ gp: defeat.gold_lost, sp: 0, cp: 0, text: `${defeat.gold_lost} G` }}
                    showAll={false}
                    compact
                  />
                ) : (
                  'ไม่เสียทอง'
                )}
              </span>
            </div>
            <div className="outcome-detail-row">
              <span className="outcome-detail-row__label">ไอเทมที่สูญหาย (ที่ไม่ได้สวมใส่)</span>
              <span className="outcome-detail-row__val">
                {defeat.items_lost.length > 0 ? defeat.items_lost.join(', ') : 'ไม่มีไอเทมสูญหาย'}
              </span>
            </div>
          </>
        )}

        {defeat.outcome === 'captured' && (
          <div className="outcome-detail-row">
            <span className="outcome-detail-row__label">สถานะปัจจุบัน</span>
            <span className="outcome-detail-row__val tag-pill tag-pill--danger">ถูกจับเป็นเชลย</span>
          </div>
        )}

        {defeat.outcome === 'rescued_by_npc' && (
          <div className="outcome-detail-row">
            <span className="outcome-detail-row__label">ผลลัพธ์</span>
            <span className="outcome-detail-row__val tag-pill tag-pill--safe">
              ได้รับการช่วยเหลือและฟื้นฟูแล้ว
            </span>
          </div>
        )}
      </div>

      <div className="outcome-card__actions">
        <button type="button" className="btn-gold" onClick={onContinue}>
          ไปต่อ
        </button>
      </div>
    </section>
  );
}
