import { DeathSaveRollDTO, DeathSaveStateDTO } from '../../api/client';
import { D20Die } from '../shared/D20Die';

interface DeathSaveCardProps {
  playerName: string;
  deathSave: DeathSaveStateDTO;
  lastRoll: DeathSaveRollDTO | null;
  rollKey: number;
  busy: boolean;
  hasLivingAllies?: boolean;
  onRollDeathSave: () => void;
}

export function DeathSaveCard({
  playerName,
  deathSave,
  lastRoll,
  rollKey,
  busy,
  hasLivingAllies = false,
  onRollDeathSave,
}: DeathSaveCardProps) {
  const effectiveRoll = lastRoll ?? deathSave.last_roll;
  const succCount = Math.min(3, Math.max(0, deathSave.success_count));
  const failCount = Math.min(3, Math.max(0, deathSave.fail_count));

  return (
    <section className="death-save-card" aria-label="Death Save">
      <div className="death-save-card__head">
        <h2 className="death-save-card__title">{playerName} ล้มลงแล้ว</h2>
        <p className="death-save-card__sub">ทอย Death Save ต้องทอยให้ถึง DC 10</p>
        {hasLivingAllies && (
          <p className="death-save-card__sub">
            คุณยังสามารถสั่งสหายด้านล่างเพื่อโจมตี ใช้สกิล หรือกด &ldquo;พยุง/ป้อนยาฟื้นสติ&rdquo; เพื่อปลุกคุณก่อนทอย Death Save ได้
          </p>
        )}
      </div>

      {deathSave.stabilized && (
        <div className="death-save-stabilized" role="status">
          เสถียรแล้ว (สำเร็จครบ 3 ครั้ง)
        </div>
      )}

      <div className="death-save-meters">
        <div className="death-save-meter">
          <span className="death-save-meter__label">สำเร็จ ({succCount}/3)</span>
          <div className="death-dots" aria-label={`สำเร็จ ${succCount} จาก 3`}>
            {[0, 1, 2].map((idx) => (
              <span
                key={idx}
                className={`death-dot ${idx < succCount ? 'death-dot--success' : ''}`}
              />
            ))}
          </div>
        </div>

        <div className="death-save-meter">
          <span className="death-save-meter__label">พลาด ({failCount}/3)</span>
          <div className="death-dots" aria-label={`พลาด ${failCount} จาก 3`}>
            {[0, 1, 2].map((idx) => (
              <span
                key={idx}
                className={`death-dot ${idx < failCount ? 'death-dot--fail' : ''}`}
              />
            ))}
          </div>
        </div>
      </div>

      {effectiveRoll ? (
        <div
          className={`death-roll-card ${
            effectiveRoll.critical || effectiveRoll.success
              ? 'death-roll-card--ok'
              : 'death-roll-card--fail'
          }`}
          role="status"
        >
          <D20Die
            value={effectiveRoll.roll}
            rollKey={rollKey}
            rolling={busy}
            outcome={
              effectiveRoll.critical
                ? 'crit'
                : effectiveRoll.fumble
                  ? 'fumble'
                  : effectiveRoll.success
                    ? 'pass'
                    : 'fail'
            }
            size="md"
          />
          <div className="death-roll-card__info">
            <div className="death-roll-card__badge">
              {effectiveRoll.critical
                ? 'Natural 20 · ฟื้นคืนสติ'
                : effectiveRoll.fumble
                  ? 'Natural 1 · พลาด 2 จุด'
                  : effectiveRoll.success
                    ? `ผ่าน DC ${effectiveRoll.dc}`
                    : `พลาด DC ${effectiveRoll.dc}`}
            </div>
            <div className="death-roll-card__msg">{effectiveRoll.message_th}</div>
          </div>
        </div>
      ) : (
        <div className="roll-die-stage">
          <D20Die value={null} rollKey={rollKey} rolling={busy} outcome="neutral" size="md" />
        </div>
      )}

      <div className="death-save-card__actions">
        <button
          type="button"
          className="btn-gold"
          disabled={busy}
          onClick={onRollDeathSave}
        >
          {busy
            ? 'กำลังทอย...'
            : deathSave.stabilized
              ? 'ผ่านรอบ (เสถียรแล้ว)'
              : 'ทอย Death Save'}
        </button>
      </div>
    </section>
  );
}
