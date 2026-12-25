import { useEffect, useRef, useState } from 'react';

export interface D20DieProps {
  value: number | null;
  rollKey: number;
  rolling?: boolean;
  outcome?: 'neutral' | 'pass' | 'fail' | 'crit' | 'fumble';
  size?: 'md' | 'lg';
  onAnimationEnd?: () => void;
}

function prefersReducedMotion(): boolean {
  if (typeof window === 'undefined' || !window.matchMedia) return false;
  return window.matchMedia('(prefers-reduced-motion: reduce)').matches;
}

export function D20Die({
  value,
  rollKey,
  rolling = false,
  outcome = 'neutral',
  size = 'lg',
  onAnimationEnd,
}: D20DieProps) {
  const [displayVal, setDisplayVal] = useState<string>(value !== null ? String(value) : '20');
  const [animPhase, setAnimPhase] = useState<'idle' | 'spinning' | 'landed'>('idle');
  const onEndRef = useRef(onAnimationEnd);
  onEndRef.current = onAnimationEnd;

  useEffect(() => {
    const reduced = prefersReducedMotion();

    // While waiting on the network request
    if (rolling && value === null) {
      if (reduced) {
        setDisplayVal('...');
        setAnimPhase('idle');
        return;
      }
      setAnimPhase('spinning');
      const iv = window.setInterval(() => {
        setDisplayVal(String(Math.floor(Math.random() * 20) + 1));
      }, 55);
      return () => window.clearInterval(iv);
    }

    // No roll yet — idle preview face
    if (value === null) {
      setDisplayVal('20');
      setAnimPhase('idle');
      return;
    }

    // Reduced motion or initial mount without new rollKey
    if (reduced || rollKey === 0) {
      setDisplayVal(String(value));
      setAnimPhase('landed');
      onEndRef.current?.();
      return;
    }

    // Spin rapidly then land on the EXACT Python engine roll value
    setAnimPhase('spinning');
    let tick = 0;
    const iv = window.setInterval(() => {
      tick += 1;
      setDisplayVal(String(((value + tick * 7) % 20) + 1));
    }, 55);

    const timer = window.setTimeout(() => {
      window.clearInterval(iv);
      setDisplayVal(String(value));
      setAnimPhase('landed');
      onEndRef.current?.();
    }, 480);

    return () => {
      window.clearInterval(iv);
      window.clearTimeout(timer);
    };
  }, [value, rollKey, rolling]);

  const cls = [
    'd20-die',
    `d20-die--${size}`,
    animPhase === 'spinning' ? 'd20-die--spinning' : '',
    animPhase === 'landed' ? `d20-die--landed d20-die--${outcome}` : '',
  ]
    .filter(Boolean)
    .join(' ');

  return (
    <div
      className={cls}
      aria-label={value !== null && animPhase === 'landed' ? `ลูกเต๋า d20 ออก ${value}` : 'ลูกเต๋า d20'}
    >
      <svg className="d20-die__svg" viewBox="0 0 100 100" aria-hidden="true">
        <polygon
          className="d20-die__outer"
          points="50,4 92,27 92,73 50,96 8,73 8,27"
        />
        <polygon
          className="d20-die__inner"
          points="50,22 76,66 24,66"
        />
        <line className="d20-die__facet" x1="50" y1="4" x2="50" y2="22" />
        <line className="d20-die__facet" x1="92" y1="27" x2="50" y2="22" />
        <line className="d20-die__facet" x1="8" y1="27" x2="50" y2="22" />
        <line className="d20-die__facet" x1="92" y1="27" x2="76" y2="66" />
        <line className="d20-die__facet" x1="8" y1="27" x2="24" y2="66" />
        <line className="d20-die__facet" x1="92" y1="73" x2="76" y2="66" />
        <line className="d20-die__facet" x1="8" y1="73" x2="24" y2="66" />
        <line className="d20-die__facet" x1="50" y1="96" x2="76" y2="66" />
        <line className="d20-die__facet" x1="50" y1="96" x2="24" y2="66" />
      </svg>
      <span className="d20-die__value tabular-nums">{displayVal}</span>
    </div>
  );
}
