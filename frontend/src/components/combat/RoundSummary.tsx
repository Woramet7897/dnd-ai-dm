import { useState } from 'react';
import { CombatRoundSummaryDTO } from '../../api/client';

interface RoundSummaryProps {
  roundSummary: CombatRoundSummaryDTO | null;
  pendingActions: string[];
}

export function RoundSummary({ roundSummary, pendingActions }: RoundSummaryProps) {
  const [expanded, setExpanded] = useState(false);

  if (!roundSummary && pendingActions.length === 0) {
    return null;
  }

  return (
    <div className="round-summary-stack">
      {pendingActions.length > 0 && (
        <div className="round-pending-bar" role="status">
          <strong className="round-pending-bar__title">ทำแล้วในเทิร์นนี้:</strong>
          <span>{pendingActions.join(' · ')}</span>
        </div>
      )}

      {roundSummary && (
        <section className="round-summary" aria-label={`ผลรอบที่ ${roundSummary.round_num}`}>
          <div className="round-summary__head">
            <span className="round-summary__title">ผลรอบที่ {roundSummary.round_num}</span>
            {roundSummary.details.length > 0 && (
              <button
                type="button"
                className="round-summary__toggle"
                onClick={() => setExpanded((v) => !v)}
              >
                {expanded ? 'ซ่อนรายละเอียดการทอย ▴' : 'แสดงรายละเอียดการทอย ▾'}
              </button>
            )}
          </div>
          <p className="round-summary__paragraph">{roundSummary.paragraph}</p>
          {expanded && roundSummary.details.length > 0 && (
            <ul className="round-summary__details">
              {roundSummary.details.map((d, idx) => (
                <li key={idx} className={`round-detail round-detail--${d.category}`}>
                  {d.text}
                </li>
              ))}
            </ul>
          )}
        </section>
      )}
    </div>
  );
}
