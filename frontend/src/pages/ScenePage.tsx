import { useCallback, useEffect, useRef, useState } from 'react';
import { Navigate, useNavigate } from 'react-router-dom';
import {
  apiClient,
  AskDmHistoryItem,
  PrepareCheckResponse,
  SceneChoiceDTO,
  SceneSseEvent,
  SseErrorInfo,
} from '../api/client';
import { DmWhisperPanel } from '../components/scene/DmWhisperPanel';
import { RollModal } from '../components/scene/RollModal';
import { SceneRunStatus, StreamStatusBanner } from '../components/scene/StreamStatusBanner';
import { ConfirmDialog } from '../components/shared/ConfirmDialog';
import { ProseText } from '../components/shared/ProseText';
import { useGame } from '../context/GameContext';

const THAI_CHAR_RE = /[\u0E00-\u0E7F]/;

export function ScenePage() {
  const navigate = useNavigate();
  const { session, setSession, sceneState, setSceneState, refreshSceneState, initializing } = useGame();

  const [runStatus, setRunStatus] = useState<SceneRunStatus>('idle');
  const [elapsedSeconds, setElapsedSeconds] = useState(0);
  const [activeModel, setActiveModel] = useState('');
  const [streamingText, setStreamingText] = useState('');
  const [errorInfo, setErrorInfo] = useState<SseErrorInfo | null>(null);
  const [composerText, setComposerText] = useState('');
  const [recapOpen, setRecapOpen] = useState(false);
  const [copiedIdx, setCopiedIdx] = useState<number | null>(null);
  const [toast, setToast] = useState<string | null>(null);
  const [rollModalOpen, setRollModalOpen] = useState(false);
  const [preparedCheck, setPreparedCheck] = useState<PrepareCheckResponse | null>(null);
  const [whisperOpen, setWhisperOpen] = useState(false);
  const [whisperMessages, setWhisperMessages] = useState<AskDmHistoryItem[]>([]);
  const [undoConfirmOpen, setUndoConfirmOpen] = useState(false);
  const [undoBusy, setUndoBusy] = useState(false);

  const abortRef = useRef<AbortController | null>(null);
  const timerRef = useRef<number | null>(null);
  const startTimeRef = useRef<number>(0);
  const scrollAreaRef = useRef<HTMLDivElement | null>(null);
  const autoNarratedKeyRef = useRef<string | null>(null);
  const logLen = sceneState?.narrative_log?.length ?? 0;

  useEffect(() => {
    const el = scrollAreaRef.current;
    if (!el) return;
    el.scrollTop = el.scrollHeight;
  }, [logLen, streamingText]);

  useEffect(() => {
    if (session?.active) {
      void refreshSceneState();
    }
  }, [session?.active, refreshSceneState]);

  useEffect(() => {
    setWhisperMessages([]);
  }, [session?.character_name]);

  useEffect(() => {
    if (sceneState?.pending_state_extraction && runStatus === 'idle') {
      setRunStatus('error_state_update');
    }
  }, [sceneState?.pending_state_extraction, runStatus]);

  const stopElapsedTimer = () => {
    if (timerRef.current !== null) {
      window.clearInterval(timerRef.current);
      timerRef.current = null;
    }
  };

  useEffect(() => {
    return () => {
      stopElapsedTimer();
      abortRef.current?.abort();
    };
  }, []);

  const handleSseEvent = useCallback(
    (ev: SceneSseEvent) => {
      if (ev.type === 'status') {
        setRunStatus(ev.status);
        setElapsedSeconds(ev.elapsed_s);
        if (ev.model) setActiveModel(ev.model);
        if (ev.status === 'updating_state') {
          stopElapsedTimer();
        }
      } else if (ev.type === 'chunk') {
        setStreamingText((prev) => prev + ev.text);
      } else if (ev.type === 'stopped') {
        stopElapsedTimer();
        setSceneState(ev.state);
        setSession(ev.state.session);
        setRunStatus('stopped');
      } else if (ev.type === 'error') {
        stopElapsedTimer();
        setErrorInfo(ev.error_info);
        setSceneState(ev.state);
        setSession(ev.state.session);
        if (ev.error_info.stage === 'state_update') {
          setStreamingText('');
          setRunStatus('error_state_update');
        } else {
          setRunStatus('error_narration');
        }
      } else if (ev.type === 'done') {
        stopElapsedTimer();
        setStreamingText('');
        setErrorInfo(null);
        setSceneState(ev.state);
        setSession(ev.state.session);
        setRunStatus('idle');
        if (ev.state.session.context_flags.is_combat_active) {
          navigate('/combat');
        } else if (ev.state.session.context_flags.is_captive) {
          navigate('/prison');
        }
      }
    },
    [setSceneState, setSession, navigate],
  );

  const startStream = useCallback(
    async (mode: 'action' | 'retry', actionText = '', usePending = false) => {
      abortRef.current?.abort();
      const ctrl = new AbortController();
      abortRef.current = ctrl;
      setStreamingText('');
      setErrorInfo(null);
      setToast(null);
      setRunStatus('narrating');
      startTimeRef.current = Date.now();
      stopElapsedTimer();
      timerRef.current = window.setInterval(() => {
        const sec = (Date.now() - startTimeRef.current) / 1000;
        setElapsedSeconds(sec);
        setRunStatus((prev) => (prev === 'narrating' && sec >= 8 ? 'long_wait' : prev));
      }, 500);

      try {
        let terminalEventSeen = false;
        const onEvent = (ev: SceneSseEvent) => {
          if (ev.type === 'done' || ev.type === 'error' || ev.type === 'stopped') {
            terminalEventSeen = true;
          }
          handleSseEvent(ev);
        };
        if (mode === 'retry') {
          await apiClient.streamSceneRetry(onEvent, ctrl.signal);
        } else {
          await apiClient.streamSceneAction(actionText, usePending, onEvent, ctrl.signal);
        }
        if (!terminalEventSeen && !ctrl.signal.aborted) {
          stopElapsedTimer();
          setErrorInfo({
            type: 'network',
            message: 'การเชื่อมต่อสตรีมสิ้นสุดก่อนได้รับผลลัพธ์',
            engine: 'server',
            retryable: true,
            stage: 'narration',
          });
          setRunStatus('error_narration');
        }
      } catch (err) {
        stopElapsedTimer();
        if (ctrl.signal.aborted) {
          setRunStatus('stopped');
          return;
        }
        setErrorInfo({
          type: 'network',
          message: err instanceof Error ? err.message : 'การเชื่อมต่อล้มเหลว',
          engine: 'server',
          retryable: true,
          stage: 'narration',
        });
        setRunStatus('error_narration');
      }
    },
    [handleSseEvent],
  );

  useEffect(() => {
    const pn = sceneState?.pending_narration;
    if (runStatus === 'idle' && pn?.auto_narrate && pn.round_result) {
      const key = pn.round_result;
      if (autoNarratedKeyRef.current !== key) {
        autoNarratedKeyRef.current = key;
        void startStream('retry');
      }
    }
  }, [sceneState?.pending_narration, runStatus, startStream]);

  const submitActionText = useCallback(
    async (text: string, isFreeform = false) => {
      const clean = text.trim();
      if (!clean || runStatus !== 'idle') return;
      setToast(null);
      try {
        const prep = await apiClient.prepareCheck(clean, isFreeform);
        if (prep.requires_check && prep.check) {
          setPreparedCheck(prep);
          setRollModalOpen(true);
          return;
        }
        setComposerText('');
        await startStream('action', clean, false);
      } catch (err) {
        setToast(err instanceof Error ? err.message : 'ส่งการกระทำไม่สำเร็จ');
      }
    },
    [runStatus, startStream],
  );

  const handleChoiceSelect = useCallback(
    (choice: SceneChoiceDTO) => {
      void submitActionText(choice.text, false);
    },
    [submitActionText],
  );

  // Keyboard shortcuts 1 / 2 / 3 (disabled when typing inside input/textarea)
  useEffect(() => {
    const onKey = (ev: KeyboardEvent) => {
      if (rollModalOpen || undoConfirmOpen || runStatus !== 'idle') return;
      const tag = (ev.target as HTMLElement | null)?.tagName;
      if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return;
      const choices = sceneState?.choices ?? [];
      if (ev.key === '1' && choices[0]) handleChoiceSelect(choices[0]);
      if (ev.key === '2' && choices[1]) handleChoiceSelect(choices[1]);
      if (ev.key === '3' && choices[2]) handleChoiceSelect(choices[2]);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [rollModalOpen, undoConfirmOpen, runStatus, sceneState?.choices, handleChoiceSelect]);

  const handleConfirmUndo = async () => {
    setUndoConfirmOpen(false);
    setUndoBusy(true);
    setToast(null);
    try {
      const res = await apiClient.undoSceneTurn();
      abortRef.current?.abort();
      stopElapsedTimer();
      setStreamingText('');
      setErrorInfo(null);
      setRunStatus('idle');
      setSceneState(res.state);
      setSession(res.state.session);
      setToast(res.message);
    } catch (err) {
      setToast(err instanceof Error ? err.message : 'ย้อนเทิร์นไม่สำเร็จ');
    } finally {
      setUndoBusy(false);
    }
  };

  const handleStopStream = async () => {
    abortRef.current?.abort();
    try {
      await apiClient.stopSceneStream();
    } catch {
      // ignore
    }
    stopElapsedTimer();
    setRunStatus('stopped');
  };

  const handleRetryStateUpdate = async () => {
    setToast(null);
    try {
      const res = await apiClient.retryStateExtraction();
      setSceneState(res.state);
      setSession(res.state.session);
      setErrorInfo(null);
      setRunStatus('idle');
      setToast(res.message);
    } catch (err) {
      setErrorInfo({
        type: 'invalid_response',
        message: err instanceof Error ? err.message : 'อัปเดตสถานะไม่สำเร็จ',
        engine: 'server',
        retryable: true,
        stage: 'state_update',
      });
      setRunStatus('error_state_update');
    }
  };

  const handleCopy = async (text: string, idx: number) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopiedIdx(idx);
      window.setTimeout(() => setCopiedIdx(null), 1500);
    } catch {
      setToast('คัดลอกข้อความไม่สำเร็จ');
    }
  };

  if (initializing) {
    return null;
  }

  if (!session?.active || !session.player) {
    return <Navigate to="/start" replace />;
  }

  const isBusyOrError =
    runStatus === 'loading_model' ||
    runStatus === 'narrating' ||
    runStatus === 'long_wait' ||
    runStatus === 'updating_state' ||
    runStatus === 'error_narration' ||
    runStatus === 'error_state_update';

  const locName = sceneState?.session.location_name || session.location_name;
  const isThaiLoc = THAI_CHAR_RE.test(locName);
  const logEntries = sceneState?.narrative_log ?? [];
  const choices = sceneState?.choices ?? [];

  const showPendingBar = Boolean(sceneState?.pending_narration && runStatus === 'idle');
  const showStatusDock = Boolean(toast || showPendingBar || runStatus !== 'idle');

  return (
    <div className="scene-page">
      <div className="scene-container">
        <div className="scene-scroll-area" ref={scrollAreaRef}>
          <header className="scene-header">
          <h1 className={`scene-header__title ${isThaiLoc ? '' : 'en-display'}`}>
            {locName}
          </h1>
          <div className="scene-header__pills">
            {sceneState && (
              <span
                className={`tag-pill ${sceneState.is_safe_location ? 'tag-pill--safe' : 'tag-pill--danger'}`}
              >
                {sceneState.is_safe_location ? 'ปลอดภัย' : 'อันตราย'} · {sceneState.location_type_th}
              </span>
            )}
            <span className="tag-pill">
              วันที่ {sceneState?.session.day ?? session.day} · {sceneState?.session.period_th ?? session.period_th}
              {(sceneState?.session.weather_th ?? session.weather_th)
                ? ` · ${sceneState?.session.weather_th ?? session.weather_th}`
                : ''}
            </span>
          </div>
        </header>

        {sceneState?.last_trap_message && (
          <div className="stream-banner stream-banner--warn" role="status">
            <span>{sceneState.last_trap_message}</span>
          </div>
        )}

        {/* RecapBar strictly shown ONLY when real recap_text exists (§9.9) */}
        {sceneState?.recap_text && (
          <div className="recap-bar">
            <button
              type="button"
              className="recap-bar__toggle"
              onClick={() => setRecapOpen((v) => !v)}
            >
              <span>สรุปเหตุการณ์ล่าสุด {recapOpen ? '▴' : '▾'}</span>
            </button>
            {recapOpen && <p className="recap-bar__body th-prose">{sceneState.recap_text}</p>}
          </div>
        )}

        {/* Active combat banner when viewing /scene during an ongoing fight */}
        {(sceneState?.session.context_flags.is_combat_active ?? session.context_flags.is_combat_active) && (
          <div className="stream-banner stream-banner--err" role="alert">
            <div className="stream-banner__text">
              <strong>กำลังอยู่ในการต่อสู้</strong>
              <div className="stream-banner__sub">เข้าสู่หน้าจอการต่อสู้เพื่อเลือกคำสั่งและจบเทิร์น</div>
            </div>
            <button
              type="button"
              className="btn-gold btn-sm"
              onClick={() => navigate('/combat')}
            >
              เข้าสู่หน้าต่อสู้
            </button>
          </div>
        )}

        {/* Captive banner when viewing /scene while imprisoned/captured */}
        {(sceneState?.session.context_flags.is_captive ?? session.context_flags.is_captive) && (
          <div className="stream-banner stream-banner--err" role="alert">
            <div className="stream-banner__text">
              <strong>กำลังถูกคุมขัง</strong>
              <div className="stream-banner__sub">เข้าสู่หน้าห้องขังเพื่อชดใช้โทษหรือหาทางหลบหนี</div>
            </div>
            <button
              type="button"
              className="btn-gold btn-sm"
              onClick={() => navigate('/prison')}
            >
              ไปที่ห้องขัง
            </button>
          </div>
        )}

        {/* Wanted banner when player has an active bounty */}
        {!(sceneState?.session.context_flags.is_captive ?? session.context_flags.is_captive) &&
          (sceneState?.session.context_flags.is_wanted ?? session.context_flags.is_wanted) && (
            <div className="stream-banner stream-banner--warn" role="alert">
              <div className="stream-banner__text">
                <strong>ถูกหมายหัว · ค่าหัว {(sceneState?.session.context_flags.bounty ?? session.context_flags.bounty)} G</strong>
                <div className="stream-banner__sub">คุณสามารถไปเผชิญหน้าทหารยามเพื่อเจรจาหรือจ่ายค่าหัว</div>
              </div>
              <button
                type="button"
                className="btn-gold btn-sm"
                onClick={() => navigate('/prison')}
              >
                จัดการค่าหัว
              </button>
            </div>
          )}

        {/* Narrative Card */}
        <article className="narrative-card">
          <div className="narrative-card__head">
            <span className="narrative-card__label en-kicker">DUNGEON MASTER</span>
          </div>

          {logEntries.length === 0 && !streamingText && (
            <p className="narrative-entry__prose th-prose">
              <ProseText text={sceneState?.room_description || session.room_description} />
            </p>
          )}

          {logEntries.map((entry, idx) =>
            entry.role === 'user' ? (
              <div key={idx} className="narrative-entry narrative-entry--user">
                <span className="narrative-entry__speaker">เจ้า · </span>
                <span>{entry.content}</span>
              </div>
            ) : (
              <div key={idx} className="narrative-entry">
                <p className="narrative-entry__prose th-prose">
                  <ProseText text={entry.content} />
                </p>
                <div className="narrative-entry__tools">
                  <button
                    type="button"
                    className="link-btn"
                    onClick={() => void handleCopy(entry.content, idx)}
                  >
                    {copiedIdx === idx ? 'คัดลอกแล้ว ✓' : 'คัดลอก'}
                  </button>
                </div>
              </div>
            ),
          )}

          {streamingText && (
            <div className="narrative-entry">
              <p className="narrative-entry__prose th-prose">
                <ProseText text={streamingText}>
                  {(runStatus === 'narrating' || runStatus === 'long_wait') && (
                    <span className="stream-cursor" aria-hidden="true">▍</span>
                  )}
                </ProseText>
              </p>
            </div>
          )}

          {sceneState && sceneState.npcs_in_room.length > 0 && (
            <div className="scene-npcs">
              <span className="scene-npcs__label">ในฉากนี้:</span>
              {sceneState.npcs_in_room.map((npc) => (
                <button
                  key={npc.id}
                  type="button"
                  className={`tag-pill ${npc.is_companion ? 'tag-pill--gold' : ''} scene-npc-pill`}
                  onClick={() => navigate(`/npc/${npc.id}`)}
                >
                  {npc.is_companion
                    ? `${npc.name} · สหาย`
                    : `${npc.name}${npc.role ? ` · ${npc.role}` : ''}`}
                </button>
              ))}
            </div>
          )}
          {sceneState && (sceneState.other_npcs_in_area?.length ?? 0) > 0 && (
            <div className="scene-npcs scene-npcs--other">
              <span className="scene-npcs__label">คนอื่นในพื้นที่นี้:</span>
              {(sceneState.other_npcs_in_area ?? []).map((npc) => (
                <button
                  key={npc.id}
                  type="button"
                  className="tag-pill scene-npc-pill"
                  onClick={() => navigate(`/npc/${npc.id}`)}
                >
                  {npc.name}
                  {npc.role ? ` · ${npc.role}` : ''}
                </button>
              ))}
            </div>
          )}
        </article>

        {/* Vertical Choices (D16: never show default 3 padded suggestions when missing) */}
        <section className="choices-section" aria-label="ตัวเลือกการกระทำ">
          {runStatus === 'narrating' || runStatus === 'long_wait' || runStatus === 'loading_model' ? (
            <div className="choices-placeholder-grid">
              <div className="choice-skeleton" />
              <div className="choice-skeleton" />
              <div className="choice-skeleton" />
            </div>
          ) : choices.length > 0 ? (
            <div className="choices-list">
              {choices.map((ch) => (
                <button
                  key={ch.index}
                  type="button"
                  className="choice-card"
                  disabled={isBusyOrError}
                  aria-disabled={isBusyOrError}
                  onClick={() => handleChoiceSelect(ch)}
                >
                  <span className="choice-card__num tabular-nums">{ch.index}</span>
                  <span className="choice-card__body">
                    {ch.requires_check && ch.check && (
                      <span className="choice-card__skill">
                        {ch.check.skill_label_th} ({ch.check.stat})
                      </span>
                    )}
                    <span className="choice-card__text">{ch.text}</span>
                  </span>
                  <span
                    className={`choice-card__badge tabular-nums ${
                      ch.requires_check ? 'choice-card__badge--dc' : 'choice-card__badge--safe'
                    }`}
                  >
                    {ch.requires_check && ch.check
                      ? `DC ${ch.check.dc} · ${ch.check.chance_pct}%`
                      : 'ปลอดภัย'}
                  </span>
                </button>
              ))}
            </div>
          ) : (
            <div className="choices-empty">
              {sceneState?.suggestions_notice || 'ไม่มีตัวเลือกแนะนำ พิมพ์เองได้'}
            </div>
          )}
        </section>
        </div>

        {/* Pinned status, error, toast, and pending-turn banners */}
        {showStatusDock && (
          <div className="scene-status-dock">
            {toast && (
              <div className="info-banner" role="status">
                <span>{toast}</span>
                <button type="button" className="btn-ghost btn-sm" onClick={() => setToast(null)}>
                  ปิด
                </button>
              </div>
            )}

            {showPendingBar && sceneState?.pending_narration && (
              <div className="stream-banner stream-banner--warn" role="status">
                <div className="stream-banner__text">
                  <strong>การกระทำล่าสุดยังไม่ได้เล่า</strong>
                  <div className="stream-banner__sub">
                    {sceneState.pending_narration.label_th ||
                      sceneState.pending_narration.user_input ||
                      'เล่าเรื่องต่อ'}
                  </div>
                </div>
                <button
                  type="button"
                  className="btn-gold btn-sm"
                  onClick={() => void startStream('retry')}
                >
                  เล่าต่อ
                </button>
              </div>
            )}

            <StreamStatusBanner
              status={runStatus}
              elapsedSeconds={elapsedSeconds}
              modelName={activeModel}
              errorInfo={errorInfo}
              onStop={() => void handleStopStream()}
              onRetryNarration={() => void startStream('retry')}
              onRetryStateUpdate={() => void handleRetryStateUpdate()}
              onSwitchEngine={() => navigate('/settings')}
              onDismissError={() => {
                setErrorInfo(null);
                setRunStatus('idle');
              }}
            />
          </div>
        )}

        {/* Pinned Bottom OOC Whisper Panel (when open) */}
        {whisperOpen && (
          <DmWhisperPanel
            messages={whisperMessages}
            onMessagesChange={setWhisperMessages}
            onClose={() => setWhisperOpen(false)}
          />
        )}

        {/* Always-visible quick controls right above composer */}
        <div className="scene-quick-bar">
          <button
            type="button"
            className={`scene-tool-btn ${whisperOpen ? 'scene-tool-btn--active' : ''}`}
            aria-expanded={whisperOpen}
            onClick={() => setWhisperOpen((v) => !v)}
          >
            ถาม DM (Hint)
          </button>
          <button
            type="button"
            className="scene-tool-btn"
            disabled={!sceneState?.undo_available || isBusyOrError || undoBusy}
            title={
              sceneState?.undo_available
                ? `ย้อนกลับก่อน: ${sceneState.undo_last_action || 'เทิร์นล่าสุด'}`
                : 'ยังไม่มีเทิร์นก่อนหน้าให้ย้อนกลับ'
            }
            onClick={() => setUndoConfirmOpen(true)}
          >
            ย้อนเทิร์น{(sceneState?.undo_depth ?? 0) > 0 ? ` (${sceneState?.undo_depth})` : ''}
          </button>
        </div>

        {/* Pinned Bottom Action Composer (never overlaps prose) */}
        <form
          className="action-composer"
          onSubmit={(ev) => {
            ev.preventDefault();
            void submitActionText(composerText, true);
          }}
        >
          <input
            type="text"
            className="action-composer__input"
            placeholder={
              isBusyOrError
                ? 'รอ DM ดำเนินการให้เสร็จก่อน...'
                : 'พิมพ์สิ่งที่คุณต้องการทำหรือพูด...'
            }
            value={composerText}
            disabled={isBusyOrError}
            onChange={(e) => setComposerText(e.target.value)}
          />
          <button
            type="submit"
            className="btn-gold"
            disabled={isBusyOrError || !composerText.trim()}
          >
            ส่ง
          </button>
        </form>
      </div>

      <ConfirmDialog
        open={undoConfirmOpen}
        title="ย้อนกลับ 1 เทิร์น?"
        description={
          sceneState?.undo_last_action
            ? `ระบบจะคืนค่า HP, เงิน, สิ่งของ, เวท และเนื้อเรื่องกลับไปก่อนการกระทำ: "${sceneState.undo_last_action}"`
            : 'ระบบจะคืนค่า HP, เงิน, สิ่งของ, เวท และเนื้อเรื่องกลับไปก่อนเทิร์นล่าสุด'
        }
        cancelLabel="ยกเลิก"
        confirmLabel="ย้อนกลับ 1 เทิร์น"
        confirmVariant="gold"
        safeDefault="cancel"
        busy={undoBusy}
        onCancel={() => setUndoConfirmOpen(false)}
        onConfirm={() => void handleConfirmUndo()}
      />

      <RollModal
        open={rollModalOpen}
        prepared={preparedCheck}
        onCancel={() => {
          setRollModalOpen(false);
          setPreparedCheck(null);
        }}
        onConfirmed={(nextState, actionText) => {
          setRollModalOpen(false);
          setPreparedCheck(null);
          setSceneState(nextState);
          setSession(nextState.session);
          setComposerText('');
          void startStream('action', actionText, true);
        }}
      />
    </div>
  );
}
