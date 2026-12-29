import { useCallback, useEffect, useRef, useState } from 'react';
import { Navigate, useNavigate, useParams } from 'react-router-dom';
import {
  apiClient,
  NpcPageStateDTO,
  PickpocketResponse,
  SceneSseEvent,
  SseErrorInfo,
} from '../api/client';
import { SceneRunStatus, StreamStatusBanner } from '../components/scene/StreamStatusBanner';
import { D20Die } from '../components/shared/D20Die';
import { ProseText } from '../components/shared/ProseText';
import { useGame } from '../context/GameContext';

export function NpcPage() {
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const { session, setSession, setSceneState, initializing } = useGame();

  const [npcState, setNpcState] = useState<NpcPageStateDTO | null>(null);
  const [loading, setLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const [runStatus, setRunStatus] = useState<SceneRunStatus>('idle');
  const [elapsedSeconds, setElapsedSeconds] = useState(0);
  const [activeModel, setActiveModel] = useState('');
  const [streamingText, setStreamingText] = useState('');
  const [streamError, setStreamError] = useState<SseErrorInfo | null>(null);
  const [composerText, setComposerText] = useState('');

  // Pickpocket view state (§6.5 & D10 — full-page panel with D20Die result card, NO RollModal reroll)
  const [pickpocketMode, setPickpocketMode] = useState(false);
  const [selectedTargetItemId, setSelectedTargetItemId] = useState<string>('');
  const [ppBusy, setPpBusy] = useState(false);
  const [ppResult, setPpResult] = useState<PickpocketResponse | null>(null);
  const [ppRollKey, setPpRollKey] = useState(0);
  const [partyBusy, setPartyBusy] = useState(false);
  const [partyNotice, setPartyNotice] = useState<string | null>(null);

  const abortRef = useRef<AbortController | null>(null);
  const timerRef = useRef<number | null>(null);
  const startTimeRef = useRef<number>(0);
  const scrollAreaRef = useRef<HTMLDivElement | null>(null);
  const dialogueLen = npcState?.dialogue_log?.length ?? 0;

  useEffect(() => {
    const el = scrollAreaRef.current;
    if (!el) return;
    el.scrollTop = el.scrollHeight;
  }, [dialogueLen, streamingText, id]);

  const stopTimer = () => {
    if (timerRef.current !== null) {
      window.clearInterval(timerRef.current);
      timerRef.current = null;
    }
  };

  useEffect(() => {
    return () => {
      stopTimer();
      abortRef.current?.abort();
    };
  }, []);

  const loadNpc = useCallback(async () => {
    if (!id) return;
    setLoading(true);
    setErrorMsg(null);
    setPickpocketMode(false);
    setPpResult(null);
    try {
      const data = await apiClient.getNpcPage(id);
      setNpcState(data);
      setSession(data.session);
      setSelectedTargetItemId(data.npc.pickpocket_targets[0]?.item_id ?? '');
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'โหลดข้อมูล NPC ไม่สำเร็จ');
    } finally {
      setLoading(false);
    }
  }, [id, setSession]);

  useEffect(() => {
    if (session?.active && id) {
      void loadNpc();
    }
  }, [session?.active, id, loadNpc]);

  const handleSseEvent = useCallback(
    (ev: SceneSseEvent) => {
      if (ev.type === 'status') {
        setRunStatus(ev.status);
        setElapsedSeconds(ev.elapsed_s);
        if (ev.model) setActiveModel(ev.model);
        if (ev.status === 'updating_state') stopTimer();
      } else if (ev.type === 'chunk') {
        setStreamingText((prev) => prev + ev.text);
      } else if (ev.type === 'stopped') {
        stopTimer();
        setSceneState(ev.state);
        setSession(ev.state.session);
        setRunStatus('stopped');
      } else if (ev.type === 'error') {
        stopTimer();
        setStreamError(ev.error_info);
        setSceneState(ev.state);
        setSession(ev.state.session);
        setRunStatus(ev.error_info.stage === 'state_update' ? 'error_state_update' : 'error_narration');
      } else if (ev.type === 'done') {
        stopTimer();
        setStreamingText('');
        setStreamError(null);
        setSceneState(ev.state);
        setSession(ev.state.session);
        setRunStatus('idle');
        if (ev.state.session.context_flags.is_combat_active) {
          navigate('/combat');
          return;
        }
        if (id) {
          void apiClient.getNpcPage(id).then((updated) => setNpcState(updated)).catch(() => {});
        }
      }
    },
    [id, navigate, setSceneState, setSession],
  );

  const sendTalk = useCallback(
    async (text: string) => {
      const clean = text.trim();
      if (!clean || !id || runStatus !== 'idle') return;
      abortRef.current?.abort();
      const ctrl = new AbortController();
      abortRef.current = ctrl;
      setComposerText('');
      setStreamingText('');
      setStreamError(null);
      setRunStatus('narrating');
      startTimeRef.current = Date.now();
      stopTimer();
      timerRef.current = window.setInterval(() => {
        const sec = (Date.now() - startTimeRef.current) / 1000;
        setElapsedSeconds(sec);
        setRunStatus((prev) => (prev === 'narrating' && sec >= 8 ? 'long_wait' : prev));
      }, 500);
      try {
        await apiClient.streamNpcTalk(id, clean, handleSseEvent, ctrl.signal);
      } catch (err) {
        stopTimer();
        if (ctrl.signal.aborted) {
          setRunStatus('stopped');
          return;
        }
        setStreamError({
          type: 'network',
          message: err instanceof Error ? err.message : 'การเชื่อมต่อล้มเหลว',
          engine: 'server',
          retryable: true,
          stage: 'narration',
        });
        setRunStatus('error_narration');
      }
    },
    [id, runStatus, handleSseEvent],
  );

  const handleRecruit = async () => {
    if (!id) return;
    setPartyBusy(true);
    setErrorMsg(null);
    setPartyNotice(null);
    try {
      const res = await apiClient.recruitNpc(id);
      setSceneState(res.state);
      setSession(res.state.session);
      setNpcState((prev) => (prev ? { ...prev, npc: res.npc, session: res.state.session } : prev));
      setPartyNotice(res.message_th);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'ชวนเข้าปาร์ตี้ไม่สำเร็จ');
    } finally {
      setPartyBusy(false);
    }
  };

  const handleDismiss = async () => {
    if (!id) return;
    setPartyBusy(true);
    setErrorMsg(null);
    setPartyNotice(null);
    try {
      const res = await apiClient.dismissNpc(id);
      setSceneState(res.state);
      setSession(res.state.session);
      setNpcState((prev) => (prev ? { ...prev, npc: res.npc, session: res.state.session } : prev));
      setPartyNotice(res.message_th);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'ปลดออกจากปาร์ตี้ไม่สำเร็จ');
    } finally {
      setPartyBusy(false);
    }
  };

  const handleConfirmPickpocket = async () => {
    if (!id || !selectedTargetItemId) return;
    setPpBusy(true);
    setErrorMsg(null);
    try {
      const res = await apiClient.pickpocketNpc(id, selectedTargetItemId);
      setPpResult(res);
      setPpRollKey((k) => k + 1);
      setSceneState(res.state);
      setSession(res.state.session);
      setNpcState((prev) => (prev ? { ...prev, npc: res.npc, session: res.state.session } : prev));
      setSelectedTargetItemId(res.npc.pickpocket_targets[0]?.item_id ?? '');
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'ล้วงกระเป๋าไม่สำเร็จ');
    } finally {
      setPpBusy(false);
    }
  };

  if (initializing) return null;
  if (!session?.active || !session.player) return <Navigate to="/start" replace />;

  if (loading) {
    return (
      <div className="page-wrap">
        <div className="page-container">
          <div className="info-banner">กำลังโหลดข้อมูลการสนทนา...</div>
        </div>
      </div>
    );
  }

  if (!npcState) {
    return (
      <div className="page-wrap">
        <div className="page-container">
          <div className="stream-banner stream-banner--err">{errorMsg || 'ไม่พบ NPC'}</div>
          <div>
            <button type="button" className="btn-gold" onClick={() => navigate('/scene')}>
              กลับสู่ฉาก
            </button>
          </div>
        </div>
      </div>
    );
  }

  const { npc } = npcState;
  const secretPct = Math.round((npc.secret_progress / Math.max(1, npc.secret_threshold)) * 100);
  const selectedTarget = npc.pickpocket_targets.find((t) => t.item_id === selectedTargetItemId) ?? npc.pickpocket_targets[0];
  const isBusy =
    runStatus === 'loading_model' ||
    runStatus === 'narrating' ||
    runStatus === 'long_wait' ||
    runStatus === 'updating_state';

  // Full-page Pickpocket View (§6.5)
  if (pickpocketMode) {
    return (
      <div className="page-wrap">
        <div className="page-container page-container--narrow">
          <div className="page-topbar">
            <button
              type="button"
              className="btn-ghost btn-sm"
              onClick={() => {
                setPickpocketMode(false);
                setPpResult(null);
              }}
            >
              ← กลับไปคุยกับ {npc.name}
            </button>
            <span className="tag-pill">{npcState.location_name}</span>
          </div>

          <section className="panel-card">
            <div className="en-kicker" style={{ fontSize: 11, color: 'var(--accent-gold)' }}>
              SLEIGHT OF HAND
            </div>
            <h1 className="page-title">ล้วงกระเป๋า {npc.name}</h1>

            {errorMsg && (
              <div className="stream-banner stream-banner--err" role="alert">
                <span>{errorMsg}</span>
              </div>
            )}

            {ppResult && (
              <div
                className={`pp-result-card ${ppResult.success ? 'pp-result-card--ok' : 'pp-result-card--fail'}`}
                role="status"
              >
                <D20Die
                  value={ppResult.roll}
                  rollKey={ppRollKey}
                  rolling={ppBusy}
                  outcome={
                    ppResult.critical
                      ? 'crit'
                      : ppResult.fumble
                        ? 'fumble'
                        : ppResult.success
                          ? 'pass'
                          : 'fail'
                  }
                  size="md"
                />
                <div className="pp-result-card__info">
                  <div className="pp-result-card__title">
                    {ppResult.success ? 'ล้วงกระเป๋าสำเร็จ!' : 'ถูกจับได้!'}
                  </div>
                  <div className="pp-result-card__math tabular-nums">
                    d20 ({ppResult.roll}) {ppResult.modifier >= 0 ? `+ ${ppResult.modifier}` : `- ${Math.abs(ppResult.modifier)}`} = {ppResult.total} vs DC {ppResult.dc}
                  </div>
                  <div className="pp-result-card__msg">{ppResult.message_th}</div>
                  {session.context_flags.is_captive && (
                    <div style={{ marginTop: 8 }}>
                      <button
                        type="button"
                        className="btn-gold btn-sm"
                        onClick={() => navigate('/prison')}
                      >
                        ไปที่ห้องขัง
                      </button>
                    </div>
                  )}
                  {!session.context_flags.is_captive && session.context_flags.is_wanted && (
                    <div style={{ marginTop: 8 }}>
                      <button
                        type="button"
                        className="btn-gold btn-sm"
                        onClick={() => navigate('/prison')}
                      >
                        เผชิญหน้าทหารยาม / จ่ายค่าหัว
                      </button>
                    </div>
                  )}
                </div>
              </div>
            )}

            {npc.pickpocket_targets.length === 0 ? (
              <div className="empty-box">{npc.name} ไม่มีของให้ขโมย</div>
            ) : (
              <>
                <div className="pp-targets">
                  {npc.pickpocket_targets.map((t) => {
                    const active = (selectedTarget?.item_id ?? '') === t.item_id;
                    return (
                      <button
                        key={t.item_id}
                        type="button"
                        className={`pp-target-card ${active ? 'pp-target-card--active' : ''}`}
                        onClick={() => setSelectedTargetItemId(t.item_id)}
                      >
                        <div className="pp-target-card__name">
                          {t.name}
                          {t.quantity > 1 ? ` ×${t.quantity}` : ''}
                        </div>
                        <span className="choice-card__badge choice-card__badge--dc tabular-nums">
                          DC {t.dc} · {t.chance_pct}%
                        </span>
                      </button>
                    );
                  })}
                </div>

                {selectedTarget && (
                  <div className="pp-risk-box">
                    <strong>ความเสี่ยงหากพลาด:</strong>
                    <span>
                      ถูกหมายหัวทันที · ค่าหัวเพิ่ม +{selectedTarget.risk_bounty_gp} G และยามอาจเข้าจับกุม
                    </span>
                  </div>
                )}

                <div className="panel-card__actions">
                  <button
                    type="button"
                    className="btn-ghost"
                    disabled={ppBusy}
                    onClick={() => setPickpocketMode(false)}
                  >
                    ยกเลิก
                  </button>
                  <button
                    type="button"
                    className="btn-gold"
                    disabled={ppBusy || !npc.can_pickpocket || !selectedTarget}
                    aria-disabled={ppBusy || !npc.can_pickpocket || !selectedTarget}
                    onClick={() => void handleConfirmPickpocket()}
                  >
                    {ppBusy ? 'กำลังทอย...' : 'ยืนยัน ล้วงกระเป๋า'}
                  </button>
                </div>
              </>
            )}
          </section>
        </div>
      </div>
    );
  }

  return (
    <div className="page-wrap page-wrap--npc">
      <div className="npc-layout">
        <div className="npc-main">
          <div className="page-topbar">
            <button type="button" className="btn-ghost btn-sm" onClick={() => navigate('/scene')}>
              ← ออกจากการสนทนา
            </button>
            <span className="tag-pill">{npcState.location_name}</span>
          </div>

          <div className="npc-scroll-area" ref={scrollAreaRef}>
          {/* NpcHeader (D2 signed attitude + secret threshold from backend) */}
          <section className="npc-header-card">
            <div className="npc-header-card__top">
              <div>
                <h1 className="npc-header-card__name en-display">{npc.name}</h1>
                {npc.role && <div className="npc-header-card__role">{npc.role}</div>}
              </div>
              <div className="npc-header-card__badges">
                <span className="tag-pill tag-pill--gold tabular-nums">{npc.attitude_text}</span>
                {npc.is_companion && npc.companion_approval !== null && (
                  <span className="tag-pill tag-pill--safe tabular-nums">
                    ความสนิทสหาย {npc.companion_approval}/100
                  </span>
                )}
              </div>
            </div>

            {npc.memories?.length > 0 && <section className="world-notice">
              <strong>สิ่งที่{npc.name}จำได้</strong>
              {npc.memories.map(line => <div key={line}>{line}</div>)}
            </section>}
            {npc.has_secret && (
              <div className="npc-secret-box">
                <div className="npc-secret-box__head tabular-nums">
                  <span>
                    {npc.secret_unlocked
                      ? 'ปลดล็อกความลับแล้ว'
                      : `ความลับเปิดที่ ${npc.secret_threshold}`}
                  </span>
                  <span>
                    {npc.secret_progress}/{npc.secret_threshold}
                  </span>
                </div>
                <div className="npc-secret-track">
                  <div className="npc-secret-fill" style={{ width: `${secretPct}%` }} />
                </div>
                {npc.secret_unlocked && npc.secret_text && (
                  <div className="npc-secret-box__text th-prose">{npc.secret_text}</div>
                )}
              </div>
            )}
          </section>

          <StreamStatusBanner
            status={runStatus}
            elapsedSeconds={elapsedSeconds}
            modelName={activeModel}
            errorInfo={streamError}
            onStop={() => {
              abortRef.current?.abort();
              void apiClient.stopSceneStream();
            }}
            onRetryNarration={() => void apiClient.streamSceneRetry(handleSseEvent)}
            onRetryStateUpdate={() => {}}
            onSwitchEngine={() => navigate('/settings')}
          />

          {/* Dialogue Log */}
          <section className="narrative-card">
            <div className="narrative-card__head">
              <span className="narrative-card__label en-kicker">CONVERSATION</span>
            </div>
            {npcState.dialogue_log.slice(-6).map((entry, idx) =>
              entry.role === 'user' ? (
                <div key={idx} className="narrative-entry narrative-entry--user">
                  <span className="narrative-entry__speaker">เจ้า · </span>
                  <span>{entry.content}</span>
                </div>
              ) : (
                <p key={idx} className="narrative-entry__prose th-prose">
                  <ProseText text={entry.content} />
                </p>
              ),
            )}
            {streamingText && (
              <p className="narrative-entry__prose th-prose">
                <ProseText text={streamingText}>
                  <span className="stream-cursor">|</span>
                </ProseText>
              </p>
            )}
          </section>

          {/* Choice suggestions */}
          {npcState.choices.length > 0 && runStatus === 'idle' && (
            <div className="choices-list">
              {npcState.choices.map((ch) => (
                <button
                  key={ch.index}
                  type="button"
                  className="choice-card"
                  onClick={() => void sendTalk(ch.text)}
                >
                  <span className="choice-card__num">{ch.index}</span>
                  <div className="choice-card__body">
                    {ch.check && (
                      <span className="choice-card__skill">
                        {ch.check.skill_label_th} · {ch.check.stat}
                      </span>
                    )}
                    <span className="choice-card__text">{ch.text}</span>
                    {ch.advice && <span className="world-time">{ch.advice}</span>}
                  </div>
                  {ch.check ? (
                    <span className="choice-card__badge choice-card__badge--dc tabular-nums">
                      DC {ch.check.dc} · {ch.check.chance_pct}%
                    </span>
                  ) : (
                    <span className="choice-card__badge choice-card__badge--safe">ไม่ต้องทอย</span>
                  )}
                </button>
              ))}
            </div>
          )}
          </div>

          {/* Freeform talk composer (pinned cleanly at bottom, never overlaps prose) */}
          <form
            className="action-composer"
            onSubmit={(e) => {
              e.preventDefault();
              void sendTalk(composerText);
            }}
          >
            <input
              type="text"
              className="action-composer__input"
              placeholder={`พิมพ์คำพูดที่ต้องการคุยกับ ${npc.name}...`}
              value={composerText}
              disabled={isBusy}
              onChange={(e) => setComposerText(e.target.value)}
            />
            <button
              type="submit"
              className="btn-gold action-composer__btn"
              disabled={isBusy || !composerText.trim()}
            >
              ส่ง
            </button>
          </form>
        </div>

        {/* Right Panel: Room NPCs + Pickpocket button (ONLY on /npc/:id per §7) */}
        <aside className="npc-sidebar" aria-label="คนในฉาก">
          <div className="npc-sidebar__title">ในฉากนี้</div>
          <div className="npc-sidebar__list">
            {npcState.npcs_in_room.map((other) => (
              <button
                key={other.id}
                type="button"
                className={`npc-side-card ${other.id === npc.id ? 'npc-side-card--active' : ''}`}
                onClick={() => navigate(`/npc/${other.id}`)}
              >
                <div className="npc-side-card__name">{other.name}</div>
                {other.is_companion ? (
                  <div className="npc-side-card__role" style={{ color: 'var(--accent-gold)' }}>
                    สหายในปาร์ตี้
                  </div>
                ) : (
                  other.role && <div className="npc-side-card__role">{other.role}</div>
                )}
              </button>
            ))}
          </div>
          {(npcState.other_npcs_in_area?.length ?? 0) > 0 && (
            <>
              <div className="npc-sidebar__sub-title">คนอื่นในพื้นที่นี้</div>
              <div className="npc-sidebar__list">
                {(npcState.other_npcs_in_area ?? []).map((other) => (
                  <button
                    key={other.id}
                    type="button"
                    className={`npc-side-card ${other.id === npc.id ? 'npc-side-card--active' : ''}`}
                    onClick={() => navigate(`/npc/${other.id}`)}
                  >
                    <div className="npc-side-card__name">{other.name}</div>
                    {other.role && <div className="npc-side-card__role">{other.role}</div>}
                  </button>
                ))}
              </div>
            </>
          )}

          <div className="npc-sidebar__divider" />
          {partyNotice && (
            <div className="info-banner" role="status" style={{ fontSize: 12, padding: '8px 10px' }}>
              {partyNotice}
            </div>
          )}
          {npc.is_companion ? (
            <>
              <div className="tag-pill tag-pill--safe" style={{ justifyContent: 'center' }}>
                อยู่ในปาร์ตี้แล้ว
              </div>
              <button
                type="button"
                className="btn-ghost"
                disabled={!npc.can_dismiss || partyBusy}
                aria-disabled={!npc.can_dismiss || partyBusy}
                title={npc.dismiss_disabled_reason || `ปลด ${npc.name} ออกจากปาร์ตี้`}
                onClick={() => void handleDismiss()}
              >
                {partyBusy ? 'กำลังดำเนินการ...' : 'ปลดออกจากปาร์ตี้'}
              </button>
              {!npc.can_dismiss && npc.dismiss_disabled_reason && (
                <div className="npc-sidebar__hint">{npc.dismiss_disabled_reason}</div>
              )}
            </>
          ) : (
            <>
              <button
                type="button"
                className="btn-gold"
                disabled={!npc.can_recruit || partyBusy}
                aria-disabled={!npc.can_recruit || partyBusy}
                title={npc.recruit_disabled_reason || `ชวน ${npc.name} เข้าปาร์ตี้`}
                onClick={() => void handleRecruit()}
              >
                {partyBusy ? 'กำลังดำเนินการ...' : 'ชวนเข้าปาร์ตี้'}
              </button>
              {!npc.can_recruit && npc.recruit_disabled_reason && (
                <div className="npc-sidebar__hint">{npc.recruit_disabled_reason}</div>
              )}
            </>
          )}

          <div className="npc-sidebar__divider" />
          <button
            type="button"
            className="btn-danger-outline"
            disabled={!npc.can_pickpocket}
            aria-disabled={!npc.can_pickpocket}
            title={npc.pickpocket_disabled_reason || `ล้วงกระเป๋า ${npc.name}`}
            onClick={() => {
              setPpResult(null);
              setPickpocketMode(true);
            }}
          >
            ล้วงกระเป๋า {npc.name}
          </button>
          {!npc.can_pickpocket && npc.pickpocket_disabled_reason && (
            <div className="npc-sidebar__hint">{npc.pickpocket_disabled_reason}</div>
          )}
        </aside>
      </div>
    </div>
  );
}
