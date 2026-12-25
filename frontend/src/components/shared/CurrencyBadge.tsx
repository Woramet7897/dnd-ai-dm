import { CurrencyDTO } from '../../api/client';

export interface CurrencyBadgeProps {
  currency: CurrencyDTO;
  showAll?: boolean;
  compact?: boolean;
}

function CoinIcon({ fill }: { fill: string }) {
  return (
    <svg
      className="currency-coin__icon"
      width="13"
      height="13"
      viewBox="0 0 16 16"
      aria-hidden="true"
    >
      <circle cx="8" cy="8" r="6.5" fill={fill} fillOpacity="0.24" stroke={fill} strokeWidth="1.6" />
      <circle cx="8" cy="8" r="2.6" fill={fill} fillOpacity="0.72" />
    </svg>
  );
}

export function CurrencyBadge({ currency, showAll = true, compact = false }: CurrencyBadgeProps) {
  const gp = currency.gp ?? 0;
  const sp = currency.sp ?? 0;
  const cp = currency.cp ?? 0;

  const showG = showAll || gp > 0 || (sp === 0 && cp === 0);
  const showS = showAll || sp > 0;
  const showC = showAll || cp > 0;

  return (
    <span
      className={`currency-badge ${compact ? 'currency-badge--compact' : ''}`}
      title="ทอง (Gold / G) · เงิน (Silver / S) · ทองแดง (Copper / C)"
      aria-label={`${gp} ทอง ${sp} เงิน ${cp} ทองแดง`}
    >
      {showG && (
        <span className="currency-coin currency-coin--gold tabular-nums">
          <CoinIcon fill="#d9b45a" />
          <span>{gp} G</span>
        </span>
      )}
      {showS && (
        <span className="currency-coin currency-coin--silver tabular-nums">
          <CoinIcon fill="#c4ccd6" />
          <span>{sp} S</span>
        </span>
      )}
      {showC && (
        <span className="currency-coin currency-coin--copper tabular-nums">
          <CoinIcon fill="#cd8354" />
          <span>{cp} C</span>
        </span>
      )}
    </span>
  );
}
