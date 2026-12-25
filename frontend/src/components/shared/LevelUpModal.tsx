import { useEffect, useState } from 'react';
import { apiClient, LevelUpStatusDTO } from '../../api/client';
import { useGame } from '../../context/GameContext';

interface LevelUpModalProps {
  open: boolean;
  onClose: () => void;
}

function calcMod(score: number): number {
  return Math.floor((score - 10) / 2);
}

function fmtMod(mod: number): string {
  return mod >= 0 ? `+${mod}` : `${mod}`;
}

export function LevelUpModal({ open, onClose }: LevelUpModalProps) {
  const { setSession, setSceneState } = useGame();
  const [status, setStatus] = useState<LevelUpStatusDTO | null>(null);
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const [tab, setTab] = useState<'asi' | 'feat'>('asi');
  const [asiMode, setAsiMode] = useState<'plus2' | 'plus1x2'>('plus2');
  const [stat1, setStat1] = useState<string>('');
  const [stat2, setStat2] = useState<string>('');
  const [selectedFeatId, setSelectedFeatId] = useState<string>('');

  useEffect(() => {
    if (!open) return;
    let active = true;
    setLoading(true);
    setErrorMsg(null);
    void apiClient
      .getLevelUpStatus()
      .then((data) => {
        if (!active) return;
        setStatus(data);
        const firstPlus2 = data.stats.find((s) => s.can_add_2)?.stat ?? data.stats.find((s) => s.can_add_1)?.stat ?? '';
        setStat1(firstPlus2);
        const secondPlus1 = data.stats.find((s) => s.can_add_1 && s.stat !== firstPlus2)?.stat ?? '';
        setStat2(secondPlus1);
        const firstFeat = data.feats.find((f) => !f.already_owned)?.id ?? '';
        setSelectedFeatId(firstFeat);
      })
      .catch((err) => {
        if (!active) return;
        setErrorMsg(err instanceof Error ? err.message : 'โหลดข้อมูลเลเวลอัปไม่สำเร็จ');
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [open]);

  if (!open) return null;

  const canConfirmAsi = (() => {
    if (!status) return false;
    const s1 = status.stats.find((s) => s.stat === stat1);
    if (!s1) return false;
    if (asiMode === 'plus2') return s1.can_add_2;
    const s2 = status.stats.find((s) => s.stat === stat2);
    return Boolean(s2 && s1.stat !== s2.stat && s1.can_add_1 && s2.can_add_1);
  })();

  const canConfirmFeat = (() => {
    if (!status || !selectedFeatId) return false;
    const feat = status.feats.find((f) => f.id === selectedFeatId);
    return Boolean(feat && !feat.already_owned);
  })();

  const handleConfirm = async () => {
    if (!status) return;
    setBusy(true);
    setErrorMsg(null);
    try {
      const req =
        tab === 'asi'
          ? asiMode === 'plus2'
            ? { choice_type: 'asi' as const, stat_1: stat1, stat_2: null }
            : { choice_type: 'asi' as const, stat_1: stat1, stat_2: stat2 }
          : { choice_type: 'feat' as const, feat_id: selectedFeatId };
      const res = await apiClient.applyLevelUpChoice(req);
      setStatus(res.levelup);
      setSceneState(res.state);
      setSession(res.state.session);
      if (res.levelup.pending_choices <= 0) {
        onClose();
      }
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'บันทึกการเลเวลอัปไม่สำเร็จ');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true" aria-labelledby="levelup-title">
      <div className="levelup-modal">
        <div className="levelup-modal__header">
          <div>
            <div className="en-kicker" style={{ fontSize: 11, color: 'var(--accent-gold)' }}>
              LEVEL UP · {status ? `LEVEL ${status.level}` : 'LOADING'}
            </div>
            <h2 id="levelup-title" className="levelup-modal__title">
              เลือกการพัฒนาตัวละคร {status ? `(เลเวล ${status.level})` : ''}
            </h2>
          </div>
          <button type="button" className="btn-ghost btn-sm" onClick={onClose}>
            เลือกภายหลัง
          </button>
        </div>

        {loading && <div className="info-banner">กำลังโหลดข้อมูลเลเวลอัป...</div>}

        {errorMsg && (
          <div className="stream-banner stream-banner--err" role="alert">
            <span>{errorMsg}</span>
          </div>
        )}

        {status && !loading && (
          <>
            <div className="levelup-summary">
              <div className="prison-stat-box">
                <div className="prison-stat-box__label">เลเวล / สายย่อย</div>
                <div className="prison-stat-box__val">
                  Lv.{status.level}
                  {status.subclass_name ? ` · ${status.subclass_name}` : ''}
                </div>
              </div>
              <div className="prison-stat-box">
                <div className="prison-stat-box__label">พลังชีวิต (HP)</div>
                <div className="prison-stat-box__val tabular-nums">
                  {status.hp_current}/{status.hp_max}
                </div>
              </div>
              <div className="prison-stat-box">
                <div className="prison-stat-box__label">โบนัสความชำนาญ</div>
                <div className="prison-stat-box__val tabular-nums">+{status.proficiency_bonus}</div>
              </div>
            </div>

            <div className="levelup-tabs" role="tablist">
              <button
                type="button"
                role="tab"
                aria-selected={tab === 'asi'}
                className={`levelup-tab ${tab === 'asi' ? 'levelup-tab--active' : ''}`}
                onClick={() => setTab('asi')}
              >
                +2 ค่าพลัง (ASI)
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={tab === 'feat'}
                className={`levelup-tab ${tab === 'feat' ? 'levelup-tab--active' : ''}`}
                onClick={() => setTab('feat')}
              >
                เลือก Feat ({status.feats.length})
              </button>
            </div>

            {tab === 'asi' && (
              <div className="levelup-body">
                <div className="levelup-mode-row">
                  <button
                    type="button"
                    className={`drawer-filter-pill ${asiMode === 'plus2' ? 'drawer-filter-pill--active' : ''}`}
                    onClick={() => setAsiMode('plus2')}
                  >
                    +2 ค่าเดียว (เพดาน 20)
                  </button>
                  <button
                    type="button"
                    className={`drawer-filter-pill ${asiMode === 'plus1x2' ? 'drawer-filter-pill--active' : ''}`}
                    onClick={() => {
                      setAsiMode('plus1x2');
                      if (stat1 === stat2) {
                        const alt = status.stats.find((s) => s.can_add_1 && s.stat !== stat1)?.stat ?? '';
                        setStat2(alt);
                      }
                    }}
                  >
                    +1 สองค่า (เพดาน 20)
                  </button>
                </div>

                <div className="levelup-stats-grid">
                  {status.stats.map((s) => {
                    const isPrimary = stat1 === s.stat;
                    const isSecondary = asiMode === 'plus1x2' && stat2 === s.stat;
                    const bonus = isPrimary ? (asiMode === 'plus2' ? 2 : 1) : isSecondary ? 1 : 0;
                    const afterVal = s.current + bonus;
                    const disabled = asiMode === 'plus2' ? !s.can_add_2 : !s.can_add_1;

                    return (
                      <button
                        key={s.stat}
                        type="button"
                        disabled={disabled}
                        className={`levelup-stat-card ${
                          bonus > 0 ? 'levelup-stat-card--selected' : ''
                        }`}
                        onClick={() => {
                          if (asiMode === 'plus2') {
                            setStat1(s.stat);
                          } else {
                            if (stat1 === s.stat) return;
                            if (!stat1) {
                              setStat1(s.stat);
                            } else if (stat2 === s.stat) {
                              setStat2('');
                            } else if (!stat2) {
                              setStat2(s.stat);
                            } else {
                              setStat1(stat2);
                              setStat2(s.stat);
                            }
                          }
                        }}
                      >
                        <div className="levelup-stat-card__top">
                          <span className="levelup-stat-card__code">{s.stat}</span>
                          {bonus > 0 && (
                            <span className="tag-pill tag-pill--gold tabular-nums">+{bonus}</span>
                          )}
                          {disabled && <span className="tag-pill">เต็ม 20</span>}
                        </div>
                        <div className="levelup-stat-card__label">{s.label_th}</div>
                        <div className="levelup-stat-card__vals tabular-nums">
                          {s.current} ({fmtMod(s.modifier)})
                          {bonus > 0 && (
                            <span className="levelup-stat-card__after">
                              {' '}
                              → {afterVal} ({fmtMod(calcMod(afterVal))})
                            </span>
                          )}
                        </div>
                      </button>
                    );
                  })}
                </div>
              </div>
            )}

            {tab === 'feat' && (
              <div className="levelup-feats-grid">
                {status.feats.map((f) => {
                  const selected = selectedFeatId === f.id;
                  return (
                    <button
                      key={f.id}
                      type="button"
                      disabled={f.already_owned}
                      className={`levelup-feat-card ${selected ? 'levelup-feat-card--selected' : ''}`}
                      onClick={() => setSelectedFeatId(f.id)}
                    >
                      <div className="levelup-feat-card__top">
                        <strong>{f.name}</strong>
                        {f.already_owned && <span className="tag-pill tag-pill--safe">มีแล้ว</span>}
                      </div>
                      <p className="levelup-feat-card__desc">{f.description_th}</p>
                    </button>
                  );
                })}
              </div>
            )}

            <div className="levelup-modal__footer">
              <span className="stream-banner__sub">
                สิทธิ์คงเหลือ {status.pending_choices} รายการ
              </span>
              <button
                type="button"
                className="btn-gold"
                disabled={busy || (tab === 'asi' ? !canConfirmAsi : !canConfirmFeat)}
                onClick={() => void handleConfirm()}
              >
                {busy ? 'กำลังบันทึก...' : 'ยืนยันการเลือก'}
              </button>
            </div>
          </>
        )}
      </div>
    </div>
  );
}
