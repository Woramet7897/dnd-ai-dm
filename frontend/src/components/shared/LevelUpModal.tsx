import { useEffect, useMemo, useState } from 'react';
import { apiClient, LevelUpChoiceResponse, LevelUpSpellOptionDTO, LevelUpStatusDTO } from '../../api/client';
import { useGame } from '../../context/GameContext';

interface LevelUpModalProps {
  open: boolean;
  onClose: () => void;
}

type ModalTab = 'spells' | 'swap' | 'asi' | 'feat';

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
  const [noticeMsg, setNoticeMsg] = useState<string | null>(null);

  const [tab, setTab] = useState<ModalTab>('asi');
  const [spellTierFilter, setSpellTierFilter] = useState<number | 'all'>('all');
  const [swapForgetId, setSwapForgetId] = useState<string>('');
  const [swapLearnId, setSwapLearnId] = useState<string>('');
  const [asiMode, setAsiMode] = useState<'plus2' | 'plus1x2'>('plus2');
  const [stat1, setStat1] = useState<string>('');
  const [stat2, setStat2] = useState<string>('');
  const [selectedFeatId, setSelectedFeatId] = useState<string>('');

  const syncDefaults = (data: LevelUpStatusDTO) => {
    const firstPlus2 =
      data.stats.find((s) => s.can_add_2)?.stat ?? data.stats.find((s) => s.can_add_1)?.stat ?? '';
    setStat1(firstPlus2);
    const secondPlus1 = data.stats.find((s) => s.can_add_1 && s.stat !== firstPlus2)?.stat ?? '';
    setStat2(secondPlus1);
    const firstFeat = data.feats.find((f) => !f.already_owned)?.id ?? '';
    setSelectedFeatId(firstFeat);
    setSwapForgetId(data.swappable_known_spells?.[0]?.id ?? '');
    setSwapLearnId(data.available_spells?.[0]?.id ?? '');

    const spellPicks = (data.pending_spell_picks ?? 0) + (data.pending_cantrip_picks ?? 0);
    if (spellPicks > 0) {
      setTab('spells');
    } else if (data.pending_choices > 0) {
      setTab('asi');
    } else if ((data.pending_spell_swaps ?? 0) > 0) {
      setTab('swap');
    } else {
      setTab('feat');
    }
  };

  useEffect(() => {
    if (!open) return;
    let active = true;
    setLoading(true);
    setErrorMsg(null);
    setNoticeMsg(null);
    void apiClient
      .getLevelUpStatus()
      .then((data) => {
        if (!active) return;
        setStatus(data);
        syncDefaults(data);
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

  const availableCantrips = status?.available_cantrips ?? [];
  const availableSpells = status?.available_spells ?? [];
  const swappableKnown = status?.swappable_known_spells ?? [];
  const pendingSpellPicks = status?.pending_spell_picks ?? 0;
  const pendingCantripPicks = status?.pending_cantrip_picks ?? 0;
  const pendingSpellSwaps = status?.pending_spell_swaps ?? 0;
  const pendingAsiFeat = status?.pending_choices ?? 0;
  const totalRequiredPending = pendingAsiFeat + pendingSpellPicks + pendingCantripPicks;

  const spellTiers = useMemo(() => {
    const s = new Set<number>();
    for (const sp of availableSpells) s.add(sp.level);
    return Array.from(s).sort((a, b) => a - b);
  }, [availableSpells]);

  const filteredSpells = useMemo(() => {
    if (spellTierFilter === 'all') return availableSpells;
    return availableSpells.filter((s) => s.level === spellTierFilter);
  }, [availableSpells, spellTierFilter]);

  if (!open) return null;

  const canConfirmAsi = (() => {
    if (!status || pendingAsiFeat <= 0) return false;
    const s1 = status.stats.find((s) => s.stat === stat1);
    if (!s1) return false;
    if (asiMode === 'plus2') return s1.can_add_2;
    const s2 = status.stats.find((s) => s.stat === stat2);
    return Boolean(s2 && s1.stat !== s2.stat && s1.can_add_1 && s2.can_add_1);
  })();

  const canConfirmFeat = (() => {
    if (!status || pendingAsiFeat <= 0 || !selectedFeatId) return false;
    const feat = status.feats.find((f) => f.id === selectedFeatId);
    return Boolean(feat && !feat.already_owned);
  })();

  const applyUpdate = (res: LevelUpChoiceResponse) => {
    setStatus(res.levelup);
    setSceneState(res.state);
    setSession(res.state.session);
    setNoticeMsg(res.message_th);
    setSwapForgetId(res.levelup.swappable_known_spells?.[0]?.id ?? '');
    setSwapLearnId(res.levelup.available_spells?.[0]?.id ?? '');
    const rem =
      res.levelup.pending_choices +
      (res.levelup.pending_spell_picks ?? 0) +
      (res.levelup.pending_cantrip_picks ?? 0);
    if (rem <= 0 && (res.levelup.pending_spell_swaps ?? 0) <= 0) {
      onClose();
    }
  };

  const handleConfirmAsiFeat = async () => {
    if (!status) return;
    setBusy(true);
    setErrorMsg(null);
    setNoticeMsg(null);
    try {
      const req =
        tab === 'asi'
          ? asiMode === 'plus2'
            ? { choice_type: 'asi' as const, stat_1: stat1, stat_2: null }
            : { choice_type: 'asi' as const, stat_1: stat1, stat_2: stat2 }
          : { choice_type: 'feat' as const, feat_id: selectedFeatId };
      const res = await apiClient.applyLevelUpChoice(req);
      applyUpdate(res);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'บันทึกการเลเวลอัปไม่สำเร็จ');
    } finally {
      setBusy(false);
    }
  };

  const handleLearnSpell = async (sp: LevelUpSpellOptionDTO, isCantrip: boolean) => {
    setBusy(true);
    setErrorMsg(null);
    setNoticeMsg(null);
    try {
      const res = await apiClient.learnLevelUpSpell(sp.id, isCantrip);
      applyUpdate(res);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'เลือกเวทไม่สำเร็จ');
    } finally {
      setBusy(false);
    }
  };

  const handleSwapSpell = async () => {
    if (!swapForgetId || !swapLearnId) return;
    setBusy(true);
    setErrorMsg(null);
    setNoticeMsg(null);
    try {
      const res = await apiClient.swapLevelUpSpell(swapForgetId, swapLearnId);
      applyUpdate(res);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'เปลี่ยนเวทไม่สำเร็จ');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true" aria-labelledby="levelup-title">
      <div className="levelup-modal levelup-modal--wide">
        <div className="levelup-modal__header">
          <div>
            <div className="en-kicker" style={{ fontSize: 11, color: 'var(--accent-gold)' }}>
              LEVEL UP · {status ? `LEVEL ${status.level} / 12` : 'LOADING'}
            </div>
            <h2 id="levelup-title" className="levelup-modal__title">
              เลือกการพัฒนาตัวละคร {status ? `(เลเวล ${status.level})` : ''}
            </h2>
          </div>
          <button type="button" className="btn-ghost btn-sm" onClick={onClose}>
            ปิด / เลือกภายหลัง
          </button>
        </div>

        {loading && <div className="info-banner">กำลังโหลดข้อมูลเลเวลอัป...</div>}

        {errorMsg && (
          <div className="stream-banner stream-banner--err" role="alert">
            <span>{errorMsg}</span>
          </div>
        )}

        {noticeMsg && !errorMsg && (
          <div className="info-banner" role="status">
            <span>{noticeMsg}</span>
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
                <div className="prison-stat-box__label">โควตาเลือกเวท</div>
                <div className="prison-stat-box__val tabular-nums">
                  เวท {pendingSpellPicks} · Cantrip {pendingCantripPicks} · สลับ {pendingSpellSwaps}
                </div>
              </div>
            </div>

            <div className="levelup-tabs" role="tablist">
              {(pendingSpellPicks > 0 || pendingCantripPicks > 0 || availableSpells.length > 0) && (
                <button
                  type="button"
                  role="tab"
                  aria-selected={tab === 'spells'}
                  className={`levelup-tab ${tab === 'spells' ? 'levelup-tab--active' : ''}`}
                  onClick={() => setTab('spells')}
                >
                  เลือกเวทใหม่ ({pendingSpellPicks + pendingCantripPicks})
                </button>
              )}
              {(pendingSpellSwaps > 0 || swappableKnown.length > 0) && (
                <button
                  type="button"
                  role="tab"
                  aria-selected={tab === 'swap'}
                  className={`levelup-tab ${tab === 'swap' ? 'levelup-tab--active' : ''}`}
                  onClick={() => setTab('swap')}
                >
                  เปลี่ยนเวทเดิม ({pendingSpellSwaps})
                </button>
              )}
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

            {tab === 'spells' && (
              <div className="levelup-spells-pane">
                {pendingCantripPicks > 0 && (
                  <div className="levelup-spell-section">
                    <div className="levelup-spell-section__title">
                      Cantrip (เหลือโควตา {pendingCantripPicks})
                    </div>
                    <div className="levelup-feats-grid levelup-scroll-grid">
                      {availableCantrips.map((sp) => (
                        <div key={sp.id} className="levelup-spell-card">
                          <div className="levelup-feat-card__top">
                            <strong>{sp.name}</strong>
                            <span className="tag-pill">Lv.0</span>
                          </div>
                          <p className="levelup-feat-card__desc">{sp.description}</p>
                          <button
                            type="button"
                            className="btn-gold btn-sm"
                            disabled={busy || pendingCantripPicks <= 0}
                            onClick={() => void handleLearnSpell(sp, true)}
                          >
                            เรียน Cantrip นี้
                          </button>
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                <div className="levelup-spell-section">
                  <div className="levelup-spell-header-row">
                    <div className="levelup-spell-section__title">
                      เวทระดับ 1–{status.max_spell_level ?? 1} (เหลือโควตา {pendingSpellPicks})
                    </div>
                    <div className="levelup-mode-row">
                      <button
                        type="button"
                        className={`drawer-filter-pill ${spellTierFilter === 'all' ? 'drawer-filter-pill--active' : ''}`}
                        onClick={() => setSpellTierFilter('all')}
                      >
                        ทั้งหมด
                      </button>
                      {spellTiers.map((tier) => (
                        <button
                          key={tier}
                          type="button"
                          className={`drawer-filter-pill ${spellTierFilter === tier ? 'drawer-filter-pill--active' : ''}`}
                          onClick={() => setSpellTierFilter(tier)}
                        >
                          Lv.{tier}
                        </button>
                      ))}
                    </div>
                  </div>
                  <div className="levelup-feats-grid levelup-scroll-grid">
                    {filteredSpells.map((sp) => (
                      <div key={sp.id} className="levelup-spell-card">
                        <div className="levelup-feat-card__top">
                          <strong>{sp.name}</strong>
                          <span className="tag-pill tag-pill--gold">Lv.{sp.level}</span>
                        </div>
                        <p className="levelup-feat-card__desc">{sp.description}</p>
                        <button
                          type="button"
                          className="btn-gold btn-sm"
                          disabled={busy || pendingSpellPicks <= 0}
                          onClick={() => void handleLearnSpell(sp, false)}
                        >
                          เลือกเวทนี้
                        </button>
                      </div>
                    ))}
                    {filteredSpells.length === 0 && (
                      <div className="info-banner">ไม่มีเวทใหม่เพิ่มเติมในระดับนี้</div>
                    )}
                  </div>
                </div>
              </div>
            )}

            {tab === 'swap' && (
              <div className="levelup-swap-pane">
                <div className="info-banner">
                  สิทธิ์สลับเวทเหลือ {pendingSpellSwaps} ครั้ง (เปลี่ยนเวทระดับ 1+ เดิมออก 1 บท แล้วเลือกเวทใหม่แทน 1 บท)
                </div>
                <div className="levelup-swap-grid">
                  <label className="levelup-swap-field">
                    <span>เวทเดิมที่ต้องการเปลี่ยนออก</span>
                    <select
                      className="whisper-panel__input"
                      value={swapForgetId}
                      disabled={pendingSpellSwaps <= 0 || busy}
                      onChange={(e) => setSwapForgetId(e.target.value)}
                    >
                      {swappableKnown.map((sp) => (
                        <option key={sp.id} value={sp.id}>
                          Lv.{sp.level} · {sp.name}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label className="levelup-swap-field">
                    <span>เวทใหม่ที่ต้องการนำเข้ามาแทน</span>
                    <select
                      className="whisper-panel__input"
                      value={swapLearnId}
                      disabled={pendingSpellSwaps <= 0 || busy}
                      onChange={(e) => setSwapLearnId(e.target.value)}
                    >
                      {availableSpells.map((sp) => (
                        <option key={sp.id} value={sp.id}>
                          Lv.{sp.level} · {sp.name}
                        </option>
                      ))}
                    </select>
                  </label>
                </div>
              </div>
            )}

            {tab === 'asi' && (
              <div className="levelup-body">
                {pendingAsiFeat <= 0 && (
                  <div className="info-banner">
                    ไม่มีสิทธิ์เลือก ASI / Feat ที่ค้างอยู่ (ปลดล็อกที่ Lv.4, Lv.8, Lv.12 และ Lv.6 สำหรับ Fighter)
                  </div>
                )}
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
              <div className="levelup-feats-grid levelup-scroll-grid">
                {status.feats.map((f) => {
                  const selected = selectedFeatId === f.id;
                  return (
                    <button
                      key={f.id}
                      type="button"
                      disabled={f.already_owned || pendingAsiFeat <= 0}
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
                คงเหลือ ASI/Feat {pendingAsiFeat} · เวท {pendingSpellPicks} · Cantrip {pendingCantripPicks} (รวม {totalRequiredPending})
              </span>
              {(tab === 'asi' || tab === 'feat') && (
                <button
                  type="button"
                  className="btn-gold"
                  disabled={busy || (tab === 'asi' ? !canConfirmAsi : !canConfirmFeat)}
                  onClick={() => void handleConfirmAsiFeat()}
                >
                  {busy ? 'กำลังบันทึก...' : 'ยืนยันการเลือก'}
                </button>
              )}
              {tab === 'swap' && (
                <button
                  type="button"
                  className="btn-gold"
                  disabled={busy || pendingSpellSwaps <= 0 || !swapForgetId || !swapLearnId}
                  onClick={() => void handleSwapSpell()}
                >
                  {busy ? 'กำลังสลับ...' : 'ยืนยันการเปลี่ยนเวท'}
                </button>
              )}
              {tab === 'spells' && (
                <button type="button" className="btn-ghost" onClick={onClose}>
                  เสร็จสิ้น
                </button>
              )}
            </div>
          </>
        )}
      </div>
    </div>
  );
}
