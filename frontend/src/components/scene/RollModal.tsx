import { useEffect, useState } from 'react';
import {
  apiClient,
  PendingCheckResultDTO,
  PrepareCheckResponse,
  SceneStateDTO,
} from '../../api/client';

interface RollModalProps {
  open: boolean;
  prepared: PrepareCheckResponse | null;
  onCancel: () => void;
  onConfirmed: (nextState: SceneStateDTO, actionText: string) => void;
}

export function RollModal({ open, prepared, onCancel, onConfirmed }: RollModalProps) {
  const [selectedBonusIds, setSelectedBonusIds] = useState<string[]>([]);
  const [result, setResult] = useState<PendingCheckResultDTO | null>(null);
  const [busy, setBusy] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  useEffect(() => {
    if (open) {
      setSelectedBonusIds([]);
      setResult(null);
      setErrorMsg(null);
      setBusy(false);
    }
  }, [open, prepared?.action_text]);

  // Esc cancels ONLY before roll (§14)
  useEffect(() => {
    if (!open) return;
    const onKey = (ev: KeyboardEvent) => {
      if (ev.key === 'Escape' && !result && !busy) {
        ev.preventDefault();
        onCancel();
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open, result, busy, onCancel]);

  if (!open || !prepared || !prepared.check) {
    return null;
  }

  const chk = prepared.check;

  const toggleBonus = (id: string) => {
    setSelectedBonusIds((prev) =>
      prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id],
    );
  };

  const handleRoll = async () => {
    setBusy(true);
    setErrorMsg(null);
    try {
      const bonusDiceOpt = prepared.bonus_options.find(
        (b) => b.kind === 'bonus_dice' && selectedBonusIds.includes(b.id),
      );
      const hasAdv =
        chk.has_advantage ||
        prepared.bonus_options.some(
          (b) => b.kind === 'advantage' && selectedBonusIds.includes(b.id),
        );
      const rolled = await apiClient.beginCheck({
        action_text: prepared.action_text,
        stat: chk.stat,
        difficulty: chk.difficulty,
        skill: chk.skill_name,
        advantage: hasAdv,
        bonus_dice: bonusDiceOpt?.value ?? null,
      });
      setResult(rolled);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'ทอยเต๋าไม่สำเร็จ');
    } finally {
      setBusy(false);
    }
  };

  const handleReroll = async () => {
    setBusy(true);
    setErrorMsg(null);
    try {
      const next = await apiClient.rerollCheck();
      setResult(next);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'ทอยซ้ำไม่สำเร็จ');
    } finally {
      setBusy(false);
    }
  };

  const handleConfirm = async () => {
    setBusy(true);
    setErrorMsg(null);
    try {
      const nextState = await apiClient.confirmCheck();
      onConfirmed(nextState, prepared.action_text);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'ยืนยันผลทอยไม่สำเร็จ');
    } finally {
      setBusy(false);
    }
  };

  const totalBonus = result ? result.modifier + result.proficiency + result.bonus : chk.total_modifier;

  return (
    <div
      className="modal-backdrop"
      role="presentation"
      onClick={(e) => {
        if (e.target === e.currentTarget && !result && !busy) {
          onCancel();
        }
      }}
    >
      <div className="roll-modal" role="dialog" aria-modal="true" aria-labelledby="roll-modal-title">
        <div className="roll-modal__head">
          <h2 id="roll-modal-title" className="roll-modal__title">
            {result ? 'ผลทอยเต๋า' : 'เตรียมทอย'}
          </h2>
          <span className="tag-pill tag-pill--gold tabular-nums">
            DC {chk.dc} · {chk.chance_pct}%
          </span>
        </div>

        <div className="roll-modal__action">{prepared.action_text}</div>
        <div className="roll-modal__skill">
          {chk.skill_label_th} ({chk.skill_name}) · {chk.stat} {chk.total_modifier >= 0 ? `+${chk.total_modifier}` : chk.total_modifier}
        </div>

        {errorMsg && (
          <div className="roll-modal__error" role="alert">
            {errorMsg}
          </div>
        )}

        {!result ? (
          <>
            {prepared.bonus_options.length > 0 && (
              <div className="roll-modal__bonuses">
                <div className="roll-modal__bonus-title">ตัวเลือกเสริม</div>
                {prepared.bonus_options.map((opt) => (
                  <label key={opt.id} className="roll-bonus-row">
                    <input
                      type="checkbox"
                      checked={selectedBonusIds.includes(opt.id)}
                      onChange={() => toggleBonus(opt.id)}
                    />
                    <span>
                      <strong>{opt.label}</strong>
                      {opt.description && <span className="roll-bonus-row__desc"> — {opt.description}</span>}
                    </span>
                  </label>
                ))}
              </div>
            )}

            <div className="roll-modal__actions">
              <button type="button" className="btn-ghost" disabled={busy} onClick={onCancel}>
                ยกเลิก
              </button>
              <button type="button" className="btn-gold" disabled={busy} onClick={() => void handleRoll()}>
                {busy ? 'กำลังทอย...' : 'ทอย d20'}
              </button>
            </div>
          </>
        ) : (
          <>
            <div className="roll-result-box">
              <div className="roll-result-box__formula">
                d20 + โบนัส ({totalBonus >= 0 ? `+${totalBonus}` : totalBonus})
              </div>
              <div className="roll-result-box__numbers tabular-nums">
                {result.previous_roll !== null && (
                  <span className="roll-result-box__old">{result.previous_roll}</span>
                )}
                <span className="roll-result-box__big">
                  {result.roll} {totalBonus >= 0 ? `+ ${totalBonus}` : `- ${Math.abs(totalBonus)}`} = {result.total}
                </span>
              </div>

              {result.nat_badge && (
                <div
                  className={`roll-nat-badge ${result.critical ? 'roll-nat-badge--crit' : 'roll-nat-badge--fumble'}`}
                >
                  {result.nat_badge}
                </div>
              )}

              <div
                className={`roll-outcome ${result.success ? 'roll-outcome--pass' : 'roll-outcome--fail'}`}
              >
                รวม {result.total} · {result.success ? `ผ่าน DC ${result.dc}` : `พลาด DC ${result.dc}`}
              </div>
            </div>

            <div className="roll-reroll-row">
              <div className="roll-reroll-row__info">
                {result.rerolled
                  ? `ใช้ Heroic Inspiration แล้ว · แรงบันดาลใจ ${result.inspiration_current}/${result.inspiration_max} · ทอยซ้ำอีกไม่ได้`
                  : `แรงบันดาลใจ ${result.inspiration_current}/${result.inspiration_max}`}
              </div>
              <button
                type="button"
                className="btn-ghost btn-sm"
                disabled={busy || !result.can_reroll}
                aria-disabled={!result.can_reroll}
                title={
                  result.rerolled
                    ? 'ใช้สิทธิ์ทอยซ้ำแล้ว'
                    : result.success
                      ? 'ทอยผ่านแล้ว'
                      : result.inspiration_current <= 0
                        ? 'แรงบันดาลใจ 0/4'
                        : undefined
                }
                onClick={() => void handleReroll()}
              >
                ใช้ Heroic Inspiration ทอยซ้ำ
              </button>
            </div>

            <div className="roll-modal__note">
              หลังทอยแล้วยกเลิกไม่ได้ และหลังยืนยันทอยซ้ำไม่ได้
            </div>

            <div className="roll-modal__actions">
              <button type="button" className="btn-gold" disabled={busy} onClick={() => void handleConfirm()}>
                {busy ? 'กำลังยืนยัน...' : 'ยืนยันผลทอย'}
              </button>
            </div>
          </>
        )}
      </div>
    </div>
  );
}
