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
  const [watch, setWatch] = useState('');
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

  const camp = preview?.camp;
  const guard = camp?.guards.find(g => g.id === watch);
  const risk = (pct: number) => 'เสี่ยงถูกซุ่มโจมตี ' + Math.max(0, pct - (guard?.reduction ?? 0)) + '%';

  const activity = async (recipe?: [string, string]) => {
    setBusy(true);
    setErrorMsg(null);
    setToast(null);
    try {
      const res = await (recipe ? apiClient.cook(...recipe) : apiClient.forage());
      setPreview(res.preview);
      setSceneState(res.state);
      setSession(res.state.session);
      setToast(res.message_th);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'ทำกิจกรรมไม่สำเร็จ');
    } finally {
      setBusy(false);
    }
  };

  const handleShortRest = async () => {
    setBusy(true);
    setErrorMsg(null);
    setToast(null);
    try {
      const res = await apiClient.takeShortRest(guard?.id);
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
      const res = await apiClient.takeLongRest(guard?.id);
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

  const handleStartCampTalk = async (companionId: string) => {
    setBusy(true);
    setErrorMsg(null);
    setToast(null);
    try {
      const res = await apiClient.startCampTalk(companionId);
      setPreview(res.preview);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'สร้างบทสนทนารอบกองไฟไม่สำเร็จ');
    } finally {
      setBusy(false);
    }
  };

  const handleCampRespond = async (
    companionId: string,
    responseType: 'comfort' | 'agree' | 'neutral' | 'disagree',
  ) => {
    setBusy(true);
    setErrorMsg(null);
    setToast(null);
    try {
      const res = await apiClient.respondCampTalk(companionId, responseType);
      setPreview(res.preview);
      setSceneState(res.state);
      setSession(res.state.session);
      setToast(res.message_th);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'ส่งคำตอบรอบกองไฟไม่สำเร็จ');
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

  if (!preview || !camp) return null;
  const shortRisk = risk(preview.short_rest.ambush_risk_pct);
  const longRisk = risk(preview.long_rest.ambush_risk_pct);
  const shortage = !camp.stews && camp.needed > camp.rations;
  const recipes = camp.ingredients.flatMap((a, index) =>
    camp.ingredients.slice(index).filter(b => a.id !== b.id || a.quantity >= 2)
      .map(b => ({a, b}))
  );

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

        {!!preview.due_today?.length && <div className="world-notice" role="alert">
          <strong>พักข้ามวันแล้วงานต่อไปนี้จะหมดเวลา</strong>
          {preview.due_today.map((q, i) => <div key={i}>{q}</div>)}
        </div>}
        {preview.patrol_note && <div className="world-notice">{preview.patrol_note}</div>}
        <section className="world-notice" aria-label="เสบียงและเวรยาม">
          <strong>เสบียง {camp.rations} ชุด · สตูว์ {camp.stews} หม้อ</strong>
          <div>{preview.is_town ? 'ในเมืองพักได้โดยไม่เสียเสบียง' :
            'เมื่อเปลี่ยนช่วงเวลาหรือพักยาว ใช้สตูว์ก่อน 1 หม้อ หรือเสบียง ' + camp.needed + ' ชุด'}</div>
          {shortage && <span className="tag-pill tag-pill--danger">อาหารไม่พอ เสี่ยงอ่อนล้า</span>}
          {!preview.is_safe && camp.guards.length > 0 && (
            <div className="world-notice__actions">
              <label>เวรยาม{' '}
                <select className="slot-select" disabled={busy || !preview.can_rest}
                  value={guard?.id ?? ''} onChange={e => setWatch(e.target.value)}>
                  <option value="">ไม่จัดเวร</option>
                  {camp.guards.map(g => <option key={g.id} value={g.id}>{g.name} (ลด {g.reduction} จุดเปอร์เซ็นต์)</option>)}
                </select>
              </label>
            </div>
          )}
          <div className="world-notice__actions">
            {!preview.is_town && <button className="btn-ghost btn-sm" disabled={busy || !preview.can_rest || !camp.can_forage}
              onClick={() => activity()}>{camp.can_forage ? 'เก็บผักป่า 2 หน่วย' : 'วันนี้เก็บผักแล้ว'}</button>}
            {camp.ingredients.map(i => <span key={i.id} className="tag-pill">{i.name} × {i.quantity}</span>)}
          </div>
          {recipes.length > 0 ? <>
            <div>ปรุงสตูว์ · Survival DC 12 · สำเร็จได้ HP ชั่วคราว 5 · พลาดเสียวัตถุดิบ</div>
            <div className="world-notice__actions">
              {recipes.map(({a, b}) => <button key={a.id + ':' + b.id}
                className="btn-ghost btn-sm" disabled={busy || !preview.can_rest}
                onClick={() => activity([a.id, b.id])}>ปรุง {a.name} + {b.name}</button>)}
            </div>
          </> : <div>ใช้เนื้อหรือผักรวม 2 หน่วยเพื่อปรุงสตูว์</div>}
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
                  {shortRisk}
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
                  {longRisk}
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

        {(preview.camp_companions?.length ?? 0) > 0 && (
          <section className="panel-card camp-section" aria-label="คุยรอบกองไฟ">
            <div className="camp-section__head">
              <h2 className="rest-card__title">คุยรอบกองไฟ</h2>
              <span className="rest-time-step">กระชับความสัมพันธ์และปลดล็อกเควสส่วนตัว (ความสนิท 75+)</span>
            </div>
            <div className="camp-list">
              {(preview.camp_companions ?? []).map((comp) => (
                <div key={comp.id} className="camp-card">
                  <div className="camp-card__head">
                    <div>
                      <div className="party-card__name">{comp.name}</div>
                      {comp.role && <div className="party-card__role">{comp.role}</div>}
                    </div>
                    <div className="camp-badges">
                      {!comp.talked_today && (comp.camp_dialogue_pending || comp.invitation) && (
                        <span className="tag-pill tag-pill--gold">อยากคุยด้วย</span>
                      )}
                      {comp.personal_quest_title && (
                        <span className="tag-pill tag-pill--safe">เควสส่วนตัวปลดล็อกแล้ว</span>
                      )}
                    </div>
                  </div>

                  <div className="party-meter-row">
                    <span className="party-meter-row__label">ความสนิท</span>
                    <div className="party-meter-track">
                      <div
                        className="party-meter-fill party-meter-fill--approval"
                        style={{ width: `${comp.approval}%` }}
                      />
                    </div>
                    <span className="party-meter-row__val tabular-nums">
                      {comp.approval}/100 · {comp.approval_label_th}
                    </span>
                  </div>

                  {comp.personal_quest_title && (
                    <div className="camp-quest-note">ภารกิจส่วนตัว: {comp.personal_quest_title}</div>
                  )}

                  {comp.invitation && <p className="party-card__persona">{comp.invitation}</p>}
                  {comp.talked_today ? <div>วันนี้คุยกันแล้ว · คุยได้อีกครั้งพรุ่งนี้</div> : comp.active_dialogue ? (
                    <div className="camp-dialogue-box">
                      <div className="camp-dialogue-box__topic">{comp.active_dialogue.topic}</div>
                      <p className="camp-dialogue-box__text th-prose">
                        {comp.active_dialogue.statement}
                      </p>
                      <div className="camp-options">
                        {(
                          [
                            ['comfort', 'เข้าใจลึกซึ้ง (+10)', 'btn-gold'],
                            ['agree', 'เห็นด้วย (+5)', 'btn-ghost'],
                            ['neutral', 'วางตัวเป็นกลาง (+0)', 'btn-ghost'],
                            ['disagree', 'คัดค้าน (-5)', 'btn-ghost'],
                          ] as const
                        ).map(([key, label, btnCls]) => (
                          <button
                            key={key}
                            type="button"
                            className={`${btnCls} camp-option-btn`}
                            disabled={busy || !preview.can_rest}
                            onClick={() => void handleCampRespond(comp.id, key)}
                          >
                            <span className="camp-option-btn__tag">{label}</span>
                            <span className="camp-option-btn__txt">
                              {comp.active_dialogue?.options[key] || label}
                            </span>
                          </button>
                        ))}
                      </div>
                    </div>
                  ) : (
                    <button
                      type="button"
                      className={comp.camp_dialogue_pending ? 'btn-gold btn-sm' : 'btn-ghost btn-sm'}
                      disabled={busy || !preview.can_rest}
                      onClick={() => void handleStartCampTalk(comp.id)}
                    >
                      {busy ? 'กำลังเปิดบทสนทนา...' : 'เริ่มคุยรอบกองไฟ'}
                    </button>
                  )}
                </div>
              ))}
            </div>
          </section>
        )}
      </div>

      <ConfirmDialog
        open={confirmLongOpen}
        title={preview.is_town ? 'พักยาวที่โรงเตี๊ยม?' : 'ตั้งแคมป์พักยาวกลางแจ้ง?'}
        description={`${preview.long_rest.time_summary_th}${
          (preview.long_rest.ambush_warning_th ? ' · ' + longRisk : '') + (shortage ? ' · อาหารไม่พอ หลังพักจะอ่อนล้า' : '')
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
