import { useState } from 'react';
import { SseErrorInfo } from '../../api/client';

export type SceneRunStatus =
  | 'idle'
  | 'loading_model'
  | 'narrating'
  | 'long_wait'
  | 'updating_state'
  | 'stopped'
  | 'error_narration'
  | 'error_state_update';

interface StreamStatusBannerProps {
  status: SceneRunStatus;
  elapsedSeconds: number;
  modelName?: string;
  errorInfo?: SseErrorInfo | null;
  onStop: () => void;
  onRetryNarration: () => void;
  onRetryStateUpdate: () => void;
  onSwitchEngine: () => void;
}

export function StreamStatusBanner({
  status,
  elapsedSeconds,
  modelName,
  errorInfo,
  onStop,
  onRetryNarration,
  onRetryStateUpdate,
  onSwitchEngine,
}: StreamStatusBannerProps) {
  const [showDetails, setShowDetails] = useState(false);

  if (status === 'idle') {
    return null;
  }

  if (status === 'loading_model') {
    return (
      <div className="stream-banner" role="status">
        <div className="stream-banner__text">
          <strong>กำลังโหลดโมเดล {modelName || ''}</strong>
          <div className="stream-banner__sub">
            ครั้งแรกอาจใช้เวลานานกว่าปกติ การกระทำของคุณบันทึกแล้ว
          </div>
        </div>
      </div>
    );
  }

  if (status === 'narrating') {
    return (
      <div className="stream-banner" role="status">
        <div className="stream-banner__text">
          <strong>กำลังเล่าเรื่อง ●●●</strong>
        </div>
        <button type="button" className="btn-ghost btn-sm" onClick={onStop}>
          หยุด
        </button>
      </div>
    );
  }

  if (status === 'long_wait') {
    return (
      <div className="stream-banner stream-banner--warn" role="status">
        <div className="stream-banner__text">
          <strong>ยังทำงานอยู่ · ผ่านไป {Math.round(elapsedSeconds)} วินาที</strong>
        </div>
        <div className="stream-banner__actions">
          <button type="button" className="btn-ghost btn-sm" onClick={onStop}>
            หยุด
          </button>
          <button type="button" className="btn-ghost btn-sm" onClick={onSwitchEngine}>
            สลับ engine
          </button>
        </div>
      </div>
    );
  }

  if (status === 'updating_state') {
    return (
      <div className="stream-banner" role="status">
        <div className="stream-banner__text">
          <strong>กำลังอัปเดตสถานะ…</strong>
        </div>
      </div>
    );
  }

  if (status === 'stopped') {
    return (
      <div className="stream-banner stream-banner--warn" role="status">
        <div className="stream-banner__text">
          <strong>หยุดการเล่าแล้ว</strong>
          <div className="stream-banner__sub">
            เนื้อเรื่องที่มาแล้วยังอยู่ · สถานะเกมยังไม่ถูกอัปเดต
          </div>
        </div>
        <button type="button" className="btn-gold btn-sm" onClick={onRetryNarration}>
          เล่าใหม่
        </button>
      </div>
    );
  }

  if (status === 'error_narration') {
    return (
      <div className="stream-banner stream-banner--err" role="alert">
        <div className="stream-banner__text">
          <strong>DM เล่าไม่ได้</strong>
          <div className="stream-banner__sub">
            การกระทำของคุณถูกบันทึกแล้ว ไม่มีการทอยซ้ำ แต่ DM ยังเล่าต่อไม่ได้
          </div>
          {showDetails && errorInfo && (
            <div className="stream-banner__details">
              [{errorInfo.engine} · {errorInfo.type}] {errorInfo.message}
            </div>
          )}
        </div>
        <div className="stream-banner__actions">
          <button type="button" className="btn-gold btn-sm" onClick={onRetryNarration}>
            ลองใหม่
          </button>
          <button type="button" className="btn-ghost btn-sm" onClick={onSwitchEngine}>
            สลับ engine
          </button>
          {errorInfo && (
            <button
              type="button"
              className="link-btn"
              onClick={() => setShowDetails((v) => !v)}
            >
              ดูรายละเอียดข้อผิดพลาด {showDetails ? '▴' : '▾'}
            </button>
          )}
        </div>
      </div>
    );
  }

  // error_state_update (D8)
  return (
    <div className="stream-banner stream-banner--err" role="alert">
      <div className="stream-banner__text">
        <strong>อัปเดตสถานะไม่สำเร็จ</strong>
        <div className="stream-banner__sub">
          เนื้อเรื่องมาแล้ว แต่อัปเดตสถานะไม่สำเร็จ ลองอีกครั้งหรือดำเนินต่อด้วยตนเอง
        </div>
        {showDetails && errorInfo && (
          <div className="stream-banner__details">
            [{errorInfo.engine} · {errorInfo.type}] {errorInfo.message}
          </div>
        )}
      </div>
      <div className="stream-banner__actions">
        <button type="button" className="btn-gold btn-sm" onClick={onRetryStateUpdate}>
          ลองอัปเดตสถานะใหม่
        </button>
        {errorInfo && (
          <button
            type="button"
            className="link-btn"
            onClick={() => setShowDetails((v) => !v)}
          >
            ดูรายละเอียดข้อผิดพลาด {showDetails ? '▴' : '▾'}
          </button>
        )}
      </div>
    </div>
  );
}
