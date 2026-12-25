import { ShellPlayerDTO } from '../../api/client';
import { CurrencyBadge } from '../shared/CurrencyBadge';

const THAI_CHAR_RE = /[\u0E00-\u0E7F]/;

interface StatusBarProps {
  player: ShellPlayerDTO;
  pendingLevelUpChoices?: number;
  onOpenLevelUp?: () => void;
}

export function StatusBar({ player, pendingLevelUpChoices = 0, onOpenLevelUp }: StatusBarProps) {
  const hpPct =
    player.hp_max > 0 ? Math.max(0, Math.min(100, Math.round((player.hp_current / player.hp_max) * 100))) : 0;

  const xpPct =
    player.xp_next && player.xp_next > 0
      ? Math.max(0, Math.min(100, Math.round((player.xp_current / player.xp_next) * 100)))
      : 100;

  const isThaiName = THAI_CHAR_RE.test(player.name);
  const identityMeta = [
    `Lv.${player.level}`,
    player.race_th || player.race_name,
    player.class_th || player.class_name,
  ]
    .filter(Boolean)
    .join(' ');

  return (
    <header className="status-bar" aria-label="สถานะตัวละคร">
      <div className="status-bar__identity">
        <span className={isThaiName ? 'status-bar__name' : 'status-bar__name en-crest'}>
          {isThaiName ? player.name : player.name.toUpperCase()}
        </span>
        <span className="status-bar__meta">{identityMeta}</span>
      </div>

      <div className="status-bar__meter" title="พลังชีวิต (HP)">
        <svg
          width="16"
          height="16"
          viewBox="0 0 24 24"
          fill="none"
          stroke="#e0705f"
          strokeWidth="2"
          aria-hidden="true"
        >
          <path d="M12 21s-8-5-8-11a4.5 4.5 0 0 1 8-2.8A4.5 4.5 0 0 1 20 10c0 6-8 11-8 11z" />
        </svg>
        <div className="status-bar__track" role="progressbar" aria-valuenow={player.hp_current} aria-valuemax={player.hp_max}>
          <div className="status-bar__fill-hp" style={{ width: `${hpPct}%` }} />
        </div>
        <span className="tabular-nums">
          {player.hp_current}/{player.hp_max}
          {player.hp_temp > 0 ? ` (+${player.hp_temp})` : ''}
        </span>
      </div>

      <div className="status-bar__stat" title="ระดับเกราะป้องกัน (AC)">
        <svg
          width="16"
          height="16"
          viewBox="0 0 24 24"
          fill="none"
          stroke="#7fa6d6"
          strokeWidth="2"
          aria-hidden="true"
        >
          <path d="M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6z" />
        </svg>
        <span className="tabular-nums">AC {player.ac}</span>
      </div>

      <div className="status-bar__meter status-bar__meter--xp" title="ค่าประสบการณ์ (XP)">
        <span style={{ color: 'var(--text-muted)' }}>XP</span>
        <div className="status-bar__track">
          <div className="status-bar__fill-xp" style={{ width: `${xpPct}%` }} />
        </div>
        <span className="tabular-nums">
          {player.xp_next ? `${player.xp_current}/${player.xp_next}` : `${player.xp_current} · MAX`}
        </span>
      </div>

      <div className="status-bar__gold" title="เงินตรา (Gold / Silver / Copper)">
        <CurrencyBadge currency={player.currency} showAll />
      </div>

      {pendingLevelUpChoices > 0 && onOpenLevelUp && (
        <button
          type="button"
          className="status-bar__levelup-btn"
          onClick={onOpenLevelUp}
        >
          เลเวลอัป!
        </button>
      )}
    </header>
  );
}
