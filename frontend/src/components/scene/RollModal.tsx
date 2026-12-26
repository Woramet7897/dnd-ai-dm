import { useEffect, useState } from 'react';
import {
  apiClient,
  PendingCheckResultDTO,
  PrepareCheckResponse,
  SceneStateDTO,
} from '../../api/client';
import { D20Die } from '../shared/D20Die';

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
  const [rollKey, setRollKey] = useState(0);
  const [animating, setAnimating] = useState(false);
  const [revealed, setRevealed] = useState(false);
  const [rollerId, setRollerId] = useState<string>('player');

  useEffect(() => {
    if (open) {
      setRollerId('player');
      setSelectedBonusIds([]);
      setResult(null);
      setErrorMsg(null);
      setBusy(false);
      setAnimating(false);
      setRevealed(false);
      setRollKey(0);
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
  const rollers = prepared.roller_options ?? [];
  const activeRoller = rollers.find((r) => r.id === rollerId) ?? null;
  const companionRolling = !!activeRoller && !activeRoller.is_player;
  const shownMod = activeRoller ? activeRoller.total_modifier : chk.total_modifier;
  const shownChance = activeRoller ? activeRoller.chance_pct : chk.chance_pct;
  const visibleBonusOptions = companionRolling
    ? prepared.bonus_options.filter((b) => b.kind === 'bonus_dice')
    : prepared.bonus_options;

  const toggleBonus = (id: string) => {
    setSelectedBonusIds((prev) =>
      prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id],
    );
  };

  const handleRoll = async () => {
    setBusy(true);
    setErrorMsg(null);
    try {
      const hasAdv = companionRolling
        ? false
        : chk.has_advantage ||
          prepared.bonus_options.some(
            (b) => b.kind === 'advantage' && selectedBonusIds.includes(b.id),
          );
      const rolled = await apiClient.beginCheck({
        action_text: prepared.action_text,
        stat: chk.stat,
        difficulty: chk.difficulty,
        skill: chk.skill_name,
        advantage: hasAdv,
        bonus_dice: null,
        bonus_ids: selectedBonusIds.filter((id) => visibleBonusOptions.some((b) => b.id === id)),
        roller_id: rollerId,
        dc_adjustment: chk.dc_adjustment ?? 0,
        dc_adjustment_reason: chk.dc_adjustment_reason ?? null,
      });
      setResult(rolled);
      setRevealed(false);
      setAnimating(true);
      setRollKey((k) => k + 1);
    } catch (err) {
      setAnimating(false);
      setErrorMsg(err instanceof Error ? err.message : 'ทอยเต๋าไม่สำเร็จ');
    } finally {
      setBusy(false);
    }
  };

  const handleReroll = async () => {
    setBusy(true);
    setErrorMsg(null);
    setRevealed(false);
    setAnimating(true);
    try {
      const next = await apiClient.rerollCheck();
      setResult(next);
      setRollKey((k) => k + 1);
    } catch (err) {
      setAnimating(false);
      setRevealed(true);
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

  // Ordered dice breakdown terms: d20 -> Bardic Inspiration -> Guidance -> Other -> Stat/Skill
  const breakdownTerms: { label: string; value: number; isFirst?: boolean; kind: string }[] = [];
  if (result) {
    const statMod = result.stat_total_modifier ?? result.modifier + result.proficiency;
    const bardicBonus = result.bardic_bonus ?? 0;
    const guidanceBonus = result.guidance_bonus ?? 0;
    const otherBonus =
      result.other_bonus ?? result.bonus - bardicBonus - guidanceBonus;

    breakdownTerms.push({ label: 'd20', value: result.roll, isFirst: true, kind: 'd20' });
    if (bardicBonus > 0) {
      breakdownTerms.push({ label: 'Bardic Inspiration', value: bardicBonus, kind: 'bardic' });
    }
    if (guidanceBonus > 0) {
      breakdownTerms.push({ label: 'Guidance', value: guidanceBonus, kind: 'guidance' });
    }
    if (otherBonus !== 0) {
      breakdownTerms.push({ label: 'โบนัสอื่น', value: otherBonus, kind: 'other' });
    }
    breakdownTerms.push({ label: result.stat, value: statMod, kind: 'stat' });
  }

  const equationText = breakdownTerms
    .map((t, idx) =>
      idx === 0 ? `${t.value}` : t.value >= 0 ? `+ ${t.value}` : `- ${Math.abs(t.value)}`,
    )
    .join(' ');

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
            DC {chk.dc} · {shownChance}%
          </span>
        </div>

        <div className="roll-modal__action">{prepared.action_text}</div>
        <div className="roll-modal__skill">
          {chk.skill_label_th} ({chk.skill_name}) · {chk.stat} {shownMod >= 0 ? `+${shownMod}` : shownMod}
        </div>
        {result?.roller_name && (
          <div className="roll-dc-bonus-pill">{result.roller_name} เป็นคนทอยแทนคุณ</div>
        )}
        {(chk.dc_adjustment ?? 0) < 0 && chk.dc_adjustment_reason && (
          <div className="roll-dc-bonus-pill">{chk.dc_adjustment_reason}</div>
        )}

        {errorMsg && (
          <div className="roll-modal__error" role="alert">
            {errorMsg}
          </div>
        )}

        {!result ? (
          <>
            <div className="roll-die-stage">
              <D20Die
                value={null}
                rollKey={rollKey}
                rolling={busy}
                outcome="neutral"
                size="lg"
              />
            </div>

            {rollers.length > 1 && (
              <div className="roll-modal__bonuses">
                <div className="roll-modal__bonus-title">ใครเป็นคนทอย</div>
                <div className="roll-roller-grid">
                  {rollers.map((r) => (
                    <button
                      key={r.id}
                      type="button"
                      className={`roll-roller-btn ${rollerId === r.id ? 'roll-roller-btn--active' : ''}`}
                      disabled={busy}
                      aria-pressed={rollerId === r.id}
                      onClick={() => setRollerId(r.id)}
                    >
                      <span className="roll-roller-btn__name">{r.is_player ? `${r.name} (คุณ)` : r.name}</span>
                      <span className="roll-roller-btn__meta tabular-nums">
                        {r.class_name} · {r.total_modifier >= 0 ? `+${r.total_modifier}` : r.total_modifier}
                        {r.proficiency > 0 ? ' · ชำนาญ' : ''} · {r.chance_pct}%
                      </span>
                    </button>
                  ))}
                </div>
                {companionRolling && activeRoller?.note_th && (
                  <div className="roll-bonus-row__desc">{activeRoller.note_th}</div>
                )}
              </div>
            )}

            {visibleBonusOptions.length > 0 && (
              <div className="roll-modal__bonuses">
                <div className="roll-modal__bonus-title">
                  {companionRolling ? 'บัพช่วยเพื่อน (จากตัวคุณ)' : 'ตัวเลือกเสริม'}
                </div>
                {visibleBonusOptions.map((opt) => (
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
              <div className="roll-die-stage">
                <D20Die
                  value={result.roll}
                  rollKey={rollKey}
                  rolling={busy}
                  outcome={
                    result.critical
                      ? 'crit'
                      : result.fumble
                        ? 'fumble'
                        : result.success
                          ? 'pass'
                          : 'fail'
                  }
                  size="lg"
                  onAnimationEnd={() => {
                    setAnimating(false);
                    setRevealed(true);
                  }}
                />
              </div>

              {revealed ? (
                <>
                  <div className="roll-breakdown-chips" aria-label="รายละเอียดการบวกเต๋า">
                    {breakdownTerms.map((t, idx) => (
                      <span
                        key={`${t.kind}-${idx}`}
                        className={`roll-breakdown-chip roll-breakdown-chip--${t.kind} tabular-nums`}
                      >
                        <span className="roll-breakdown-chip__label">{t.label}</span>
                        <strong className="roll-breakdown-chip__val">
                          {t.isFirst ? t.value : t.value >= 0 ? `+${t.value}` : `${t.value}`}
                        </strong>
                      </span>
                    ))}
                  </div>
                  <div className="roll-result-box__numbers tabular-nums">
                    {result.previous_roll !== null && (
                      <span className="roll-result-box__old">{result.previous_roll}</span>
                    )}
                    <span className="roll-result-box__big">
                      {equationText} = {result.total}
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
                </>
              ) : (
                <div className="roll-result-box__formula">กำลังทอยลูกเต๋า d20...</div>
              )}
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
                disabled={busy || animating || !result.can_reroll}
                aria-disabled={busy || animating || !result.can_reroll}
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
              <button type="button" className="btn-gold" disabled={busy || animating} onClick={() => void handleConfirm()}>
                {busy ? 'กำลังยืนยัน...' : 'ยืนยันผลทอย'}
              </button>
            </div>
          </>
        )}
      </div>
    </div>
  );
}
