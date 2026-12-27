import { useEffect, useState } from 'react';
import { CombatLastRollDTO } from '../../api/client';
import { D20Die } from '../shared/D20Die';

interface CombatDiceOverlayProps {
  open: boolean;
  rolling: boolean;
  roll: CombatLastRollDTO | null;
  rollKey: number;
  onClose: () => void;
}

function prefersReducedMotion(): boolean {
  if (typeof window === 'undefined' || !window.matchMedia) return false;
  return window.matchMedia('(prefers-reduced-motion: reduce)').matches;
}

export function CombatDiceOverlay({
  open,
  rolling,
  roll,
  rollKey,
  onClose,
}: CombatDiceOverlayProps) {
  const [landed, setLanded] = useState(false);

  useEffect(() => {
    setLanded(Boolean(open && roll && !rolling && prefersReducedMotion()));
  }, [rollKey, rolling, open, roll]);

  useEffect(() => {
    if (!open || rolling || !roll || !landed) return;
    const holdMs = prefersReducedMotion() ? 650 : 1050;
    const timer = window.setTimeout(() => {
      onClose();
    }, holdMs);
    return () => window.clearTimeout(timer);
  }, [open, rolling, roll, landed, onClose]);

  if (!open) return null;

  const outcomeClass =
    !rolling && roll && landed
      ? roll.critical
        ? 'combat-dice-stage--crit'
        : roll.fumble
          ? 'combat-dice-stage--fumble'
          : roll.success
            ? 'combat-dice-stage--hit'
            : 'combat-dice-stage--miss'
      : '';

  const dieOutcome: 'neutral' | 'pass' | 'fail' | 'crit' | 'fumble' =
    rolling || !roll
      ? 'neutral'
      : roll.critical
        ? 'crit'
        : roll.fumble
          ? 'fumble'
          : roll.success
            ? 'pass'
            : 'fail';

  const verdictText =
    rolling || !roll || !landed
      ? 'กำลังทอย d20...'
      : roll.critical
        ? 'คริติคอล!'
        : roll.fumble
          ? 'Natural 1 · พลาด'
          : roll.success
            ? 'โดน!'
            : 'พลาด';

  return (
    <div
      className="combat-dice-overlay"
      role="status"
      aria-live="polite"
      onClick={onClose}
    >
      <div className={`combat-dice-stage ${outcomeClass}`}>
        <div className="combat-dice-stage__label">
          {roll?.label || 'ทอยโจมตี'}
        </div>

        <D20Die
          value={rolling ? null : roll?.raw_roll ?? null}
          rollKey={rollKey}
          rolling={rolling}
          outcome={dieOutcome}
          size="lg"
          onAnimationEnd={() => {
            if (rolling || !roll) return;
            setLanded(true);
          }}
        />

        <div className="combat-dice-stage__verdict">{verdictText}</div>

        {!rolling && roll && landed && (
          <>
            <div className="combat-dice-stage__math tabular-nums">
              d20 ({roll.raw_roll}){' '}
              {roll.modifier >= 0
                ? `+ ${roll.modifier}`
                : `- ${Math.abs(roll.modifier)}`}{' '}
              = {roll.total} vs {roll.target_label} {roll.target_number}
            </div>
            {roll.damage > 0 && (
              <div className="combat-dice-stage__dmg tabular-nums">
                ดาเมจ {roll.damage} {roll.damage_type}
              </div>
            )}
          </>
        )}

        <div className="combat-dice-stage__hint">คลิกที่ใดก็ได้เพื่อปิดทันที</div>
      </div>
    </div>
  );
}
