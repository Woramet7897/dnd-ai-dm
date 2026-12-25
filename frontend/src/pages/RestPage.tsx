import { useCallback, useEffect, useState } from 'react';
import { Navigate, useNavigate } from 'react-router-dom';
import { apiClient, RestPreviewDTO } from '../api/client';
import { ConfirmDialog } from '../components/shared/ConfirmDialog';
import { useGame } from '../context/GameContext';

const PERIODS = [
  { id: 'morning', label: 'เช้า' },
  { id: 'afternoon', label: 'บ่าย' },
  { id: 'evening', label: 'เย็น' },
  { id: 'night', label: 'กลางคืน' },
];

export function RestPage() {
  const navigate = useNavigate();
  const { session, setSession, setSceneState, initializing } = useGame();

  const [preview, setPreview] = useState<RestPreviewDTO | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [toast, setToast] = useState<string | null>(null);
  const [confirmLongOpen, setConfirmLongOpen] = useState(false);

  const loadPreview = useCallback(async () => {
    setLoading(true);
    setErrorMsg(null);
    try {
      const data = await apiClient.getRestPreview();
      setPreview(data);
      setSession(data.session);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'โหลดข้อมูลการพักผ่อนไม่สำเร็จ');
    } finally {
      setLoading(false);
    }
  }, [setSession]);

  useEffect(() => {
    if (session?.active) {
      void loadPreview();
    }
  }, [session?.active, loadPreview]);

  const handleShortRest = async () => {
    setBusy(true);
    setErrorMsg(null);
    setToast(null);
    try {
      const res = await apiClient.takeShortRest();
      setPreview(res.preview);
      setSceneState(res.state);
      setSession(res.state.session);
      setToast(res.message_th);
      if (res.ambushed) {
        navigate('/combat');
      }
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'พักสั้นไม่สำเร็จ');
    } finally {
      setBusy(false);
    }
  };

  const handleLongRest = async () => {
    setConfirmLongOpen(false);
    setBusy(true);
    setErrorMsg(null);
    setToast(null);
    try {
      const res = await apiClient.takeLongRest();
      setPreview(res.preview);
      setSceneState(res.state);
      setSession(res.state.session);
      setToast(res.message_th);
      if (res.ambushed) {
        navigate('/combat');
      }
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'พักยาวไม่สำเร็จ');
    } finally {
      setBusy(false);
    }
  };

  if (initializing) return null;
  if (!session?.active || !session.player) return <Navigate to="/start" replace />;

  if (loading) {
    return (
      <div className="page-wrap">
        <div className="page-container">
          <div className="info-banner">กำลังโหลดข้อมูลการพักผ่อน...</div>
        </div>
      </div>
    );
  }

  if (!preview) return null;

  return (
    <div className="page-wrap">
      <div className="page-container page-container--narrow">
        <header className="page-header">
          <div>
            <h1 className="page-title">{preview.is_town ? 'พักผ่อน' : 'ตั้งแคมป์'}</h1>
            <div className="page-subtitle">{preview.location_name}</div>
          </div>
          <span className={`tag-pill ${preview.is_safe ? 'tag-pill--safe' : 'tag-pill--danger'}`}>
            {preview.location_badge_th}
          </span>
        </header>

        {errorMsg && (
          <div className="stream-banner stream-banner--err" role="alert">
            <span>{errorMsg}</span>
          </div>
        )}
        {toast && !errorMsg && (
          <div className="info-banner" role="status">
            <span>{toast}</span>
            <button type="button" className="btn-ghost btn-sm" onClick={() => setToast(null)}>
              ปิด
            </button>
          </div>
        )}

        {!preview.can_rest && preview.locked_reason && (
          <div className="stream-banner stream-banner--warn" role="status">
            <span>{preview.locked_reason}</span>
            <button
              type="button"
              className="btn-gold btn-sm"
              onClick={() => navigate('/combat')}
            >
              เข้าสู่หน้าต่อสู้
            </button>
          </div>
        )}

        {/* 4 periods × 4 steps time bar (§6.7 & D3) */}
        <section className="panel-card" aria-label="แถบเวลาในเกม">
          <div className="rest-time-head">
            <strong>วันที่ {preview.day} · {preview.period_th}</strong>
            <span className="rest-time-step tabular-nums">
              ขั้น {preview.step_index + 1}/{preview.steps_per_period}
            </span>
          </div>
          <div className="rest-timeline">
            {PERIODS.map((p) => {
              const isCurrentPeriod = p.id === preview.period;
              return (
                <div key={p.id} className={`rest-period ${isCurrentPeriod ? 'rest-period--active' : ''}`}>
                  <div className="rest-period__label">{p.label}</div>
                  <div className="rest-steps">
                    {Array.from({ length: preview.steps_per_period }).map((_, idx) => {
                      const isCur = isCurrentPeriod && idx === preview.step_index;
                      const isNextShort =
                        p.id === preview.short_rest_after_period &&
                        idx === preview.short_rest_after_step;
                      return (
                        <span
                          key={idx}
                          className={[
                            'rest-step-dot',
                            isCur ? 'rest-step-dot--current' : '',
                            isNextShort && !isCur ? 'rest-step-dot--next-short' : '',
                          ]
                            .filter(Boolean)
                            .join(' ')}
                          title={
                            isCur
                              ? 'เวลาปัจจุบัน'
                              : isNextShort
                                ? 'หลังพักสั้น (+1 ขั้น)'
                                : undefined
                          }
                        />
                      );
                    })}
                  </div>
                </div>
              );
            })}
          </div>
        </section>

        <div className="rest-cards-grid">
          {/* Short Rest Card */}
          <article className="panel-card rest-card">
            <div className="rest-card__head">
              <h2 className="rest-card__title">
                {preview.short_rest.title_th} ({preview.short_rest.rule_duration_th})
              </h2>
              {preview.short_rest.ambush_warning_th && (
                <span className="tag-pill tag-pill--danger">
                  {preview.short_rest.ambush_warning_th}
                </span>
              )}
            </div>
            <div className="rest-card__time">{preview.short_rest.time_summary_th}</div>
            <ul className="rest-card__effects">
              {preview.short_rest.effects_th.map((eff, idx) => (
                <li key={idx}>{eff}</li>
              ))}
            </ul>
            <button
              type="button"
              className="btn-ghost"
              disabled={busy || !preview.short_rest.available}
              aria-disabled={busy || !preview.short_rest.available}
              title={preview.short_rest.disabled_reason || undefined}
              onClick={() => void handleShortRest()}
            >
              พักสั้น (+1 ขั้น)
            </button>
          </article>

          {/* Long Rest Card — Gold ONLY when recommended (§6.7) */}
          <article className="panel-card rest-card">
            <div className="rest-card__head">
              <h2 className="rest-card__title">
                {preview.long_rest.title_th} ({preview.long_rest.rule_duration_th})
              </h2>
              {preview.long_rest.ambush_warning_th && (
                <span className="tag-pill tag-pill--danger">
                  {preview.long_rest.ambush_warning_th}
                </span>
              )}
            </div>
            <div className="rest-card__time">{preview.long_rest.time_summary_th}</div>
            <ul className="rest-card__effects">
              {preview.long_rest.effects_th.map((eff, idx) => (
                <li key={idx}>{eff}</li>
              ))}
            </ul>
            <button
              type="button"
              className={preview.long_rest.recommended ? 'btn-gold' : 'btn-ghost'}
              disabled={busy || !preview.long_rest.available}
              aria-disabled={busy || !preview.long_rest.available}
              title={preview.long_rest.disabled_reason || undefined}
              onClick={() => setConfirmLongOpen(true)}
            >
              พักยาว
            </button>
          </article>
        </div>
      </div>

      <ConfirmDialog
        open={confirmLongOpen}
        title={preview.is_town ? 'พักยาวที่โรงเตี๊ยม?' : 'ตั้งแคมป์พักยาวกลางแจ้ง?'}
        description={`${preview.long_rest.time_summary_th}${
          preview.long_rest.ambush_warning_th ? ` · ${preview.long_rest.ambush_warning_th}` : ''
        }`}
        cancelLabel="ยกเลิก"
        confirmLabel="พักยาว"
        confirmVariant={preview.long_rest.recommended ? 'gold' : 'secondary'}
        safeDefault="cancel"
        busy={busy}
        onCancel={() => setConfirmLongOpen(false)}
        onConfirm={() => void handleLongRest()}
      />
    </div>
  );
}
