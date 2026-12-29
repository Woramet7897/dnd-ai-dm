import { useCallback, useEffect, useRef, useState } from 'react';
import { Navigate, useNavigate } from 'react-router-dom';
import {
  apiClient,
  CombatActionRequest,
  CombatActionResponse,
  CombatDefeatDTO,
  CombatLastRollDTO,
  CombatStateDTO,
  CombatVictoryDTO,
  DeathSaveRollDTO,
} from '../api/client';
import { rollVerdict } from '../components/combat/rollVerdict';
import { GuidedCombat } from '../components/combat/GuidedCombat';
import { ActionChips } from '../components/combat/ActionChips';
import { BattlemapGrid } from '../components/combat/BattlemapGrid';
import { CombatActionPanel } from '../components/combat/CombatActionPanel';
import { CombatDiceOverlay } from '../components/combat/CombatDiceOverlay';
import { DeathSaveCard } from '../components/combat/DeathSaveCard';
import { DefeatOutcomeView } from '../components/combat/DefeatOutcomeView';
import { EnemyGrid } from '../components/combat/EnemyGrid';
import { RoundSummary } from '../components/combat/RoundSummary';
import { TurnOrderBar } from '../components/combat/TurnOrderBar';
import { VictoryOutcomeCard } from '../components/combat/VictoryOutcomeCard';
import { ConfirmDialog } from '../components/shared/ConfirmDialog';
import { D20Die } from '../components/shared/D20Die';
import { useGame } from '../context/GameContext';

export function CombatPage() {
  const navigate = useNavigate();
  const { session, setSession, setSceneState, initializing } = useGame();

  const [combat, setCombat] = useState<CombatStateDTO | null>(null);
  const storyRequest = useRef<{ key: string; result: ReturnType<typeof apiClient.battleGuide> } | null>(null);
  const [narrate, setNarrate] = useState(true);
  const [guided, setGuided] = useState(true);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [toast, setToast] = useState<string | null>(null);
  const [selectedTargetId, setSelectedTargetId] = useState<string | null>(null);
  const [recipientId, setRecipientId] = useState('player');
  const [selectedActorId, setSelectedActorId] = useState<string>('player');
  const [endTurnConfirmOpen, setEndTurnConfirmOpen] = useState(false);

  const [victory, setVictory] = useState<CombatVictoryDTO | null>(null);
  const [pendingVictory, setPendingVictory] = useState<CombatVictoryDTO | null>(null);
  const [defeat, setDefeat] = useState<CombatDefeatDTO | null>(null);
  const [lastDeathSaveRoll, setLastDeathSaveRoll] = useState<DeathSaveRollDTO | null>(null);
  const [deathSaveRollKey, setDeathSaveRollKey] = useState(0);
  const [lastCombatRoll, setLastCombatRoll] = useState<CombatLastRollDTO | null>(null);
  const [combatRollKey, setCombatRollKey] = useState(0);
  const [rollingAttack, setRollingAttack] = useState(false);
  const [diceOverlayOpen, setDiceOverlayOpen] = useState(false);

  const syncDefaultTarget = useCallback((nextCombat: CombatStateDTO | null) => {
    if (!nextCombat) return;
    const living = nextCombat.enemies.filter((e) => !e.downed);
    setSelectedTargetId((prev) => {
      if (prev && living.some((e) => e.id === prev)) return prev;
      return nextCombat.guide?.nearest_id ?? living[0]?.id ?? null;
    });
  }, []);

  const loadCombat = useCallback(async () => {
    setLoading(true);
    setErrorMsg(null);
    try {
      const data = await apiClient.getCombatState();
      setCombat(data);
      setSession(data.session);
      syncDefaultTarget(data);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'โหลดข้อมูลการต่อสู้ไม่สำเร็จ');
    } finally {
      setLoading(false);
    }
  }, [setSession, syncDefaultTarget]);

  useEffect(() => {
    if (session?.active) {
      void loadCombat();
    }
  }, [session?.active, loadCombat]);

  const handleCloseDiceOverlay = useCallback(() => {
    setDiceOverlayOpen(false);
    if (pendingVictory) {
      setVictory(pendingVictory);
      setPendingVictory(null);
      setCombat(null);
    }
  }, [pendingVictory]);

  const applyResponse = useCallback(
    (res: CombatActionResponse) => {
      // Immediately synchronize StatusBar & SideRail combat lock (§9.6)
      setSceneState(res.state);
      setSession(res.state.session);
      if (res.death_save_roll) {
        setLastDeathSaveRoll(res.death_save_roll);
        setDeathSaveRollKey((k) => k + 1);
      }
      if (res.last_roll) {
        setLastCombatRoll(res.last_roll);
        setCombatRollKey((k) => k + 1);
        setDiceOverlayOpen(true);
        // Avoid duplicating the same roll message above CombatRollBanner
        setToast(null);
      } else {
        setLastCombatRoll(null);
        setDiceOverlayOpen(false);
        setToast(res.message_th || null);
      }
      if (res.combat_ended) {
        if (res.outcome === 'player_victory' && res.victory) {
          if (res.last_roll) {
            setPendingVictory(res.victory);
            return;
          }
          setCombat(null);
          setVictory(res.victory);
        } else if (res.outcome === 'player_defeat' && res.defeat) {
          setCombat(null);
          setDefeat(res.defeat);
        } else {
          setCombat(null);
        }
        return;
      }
      if (res.combat) {
        setCombat(res.combat);
        syncDefaultTarget(res.combat);
      }
    },
    [setSceneState, setSession, syncDefaultTarget],
  );

  const handleAction = async (req: CombatActionRequest) => {
    setBusy(true);
    setErrorMsg(null);
    const usesDie =
      req.action_type === 'attack' ||
      req.action_type === 'weapon_action' ||
      req.action_type === 'shove' || req.tactic_id === 'rope';
    if (usesDie) {
      setLastCombatRoll(null);
      setRollingAttack(true);
      setDiceOverlayOpen(true);
    }
    try {
      const res = await apiClient.performCombatAction(req);
      applyResponse(res);
    } catch (err) {
      setDiceOverlayOpen(false);
      setErrorMsg(err instanceof Error ? err.message : 'ดำเนินการไม่สำเร็จ');
    } finally {
      setRollingAttack(false);
      setBusy(false);
    }
  };

  const handleMoveTile = async (x: number, y: number) => {
    setBusy(true);
    setErrorMsg(null);
    try {
      const res = await apiClient.moveCombat(x, y, selectedActorId);
      applyResponse(res);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'เคลื่อนที่บนแผนที่ไม่สำเร็จ');
    } finally {
      setBusy(false);
    }
  };

  const handleCompanionAction = async (
    actionType: 'attack' | 'heal' | 'defend' | 'class_skill' | 'revive_player',
    reviveMethod?: 'potion' | 'help',
  ) => {
    if (selectedActorId === 'player' || !combat) return;
    const ally = combat.allies.find((a) => a.id === selectedActorId);
    const needsEnemy =
      actionType === 'attack' ||
      (actionType === 'class_skill' && (ally?.class_skill_needs_enemy ?? true));
    setBusy(true);
    setErrorMsg(null);
    if (needsEnemy) {
      setLastCombatRoll(null);
      setRollingAttack(true);
      setDiceOverlayOpen(true);
    }
    try {
      const res = await apiClient.performCompanionCombatAction(
        selectedActorId,
        actionType,
        needsEnemy ? selectedTargetId : undefined,
        reviveMethod,
      );
      applyResponse(res);
    } catch (err) {
      setDiceOverlayOpen(false);
      setErrorMsg(err instanceof Error ? err.message : 'สั่งสหายไม่สำเร็จ');
    } finally {
      setRollingAttack(false);
      setBusy(false);
    }
  };

  useEffect(() => {
    if (!combat) return;
    const downedNow = combat.player_hp_current <= 0;
    if (downedNow && selectedActorId === 'player') {
      const firstLiving = combat.allies.find((a) => !a.downed);
      if (firstLiving) {
        setSelectedActorId(firstLiving.id);
      }
      return;
    }
    if (selectedActorId === 'player') return;
    const alive = combat.allies.some((a) => a.id === selectedActorId && !a.downed);
    if (!alive) {
      setSelectedActorId('player');
    }
  }, [combat, selectedActorId]);

  const executeEndTurn = async () => {
    setEndTurnConfirmOpen(false);
    setBusy(true);
    setErrorMsg(null);
    try {
      const res = await apiClient.endCombatTurn();
      applyResponse(res);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'จบเทิร์นไม่สำเร็จ');
    } finally {
      setBusy(false);
    }
  };

  const handleEndTurnClick = () => {
    if (!combat) return;
    if (combat.action_economy.actions_remaining > 0) {
      setEndTurnConfirmOpen(true);
    } else {
      void executeEndTurn();
    }
  };

  const handleRollDeathSave = async () => {
    setBusy(true);
    setErrorMsg(null);
    try {
      const res = await apiClient.rollDeathSave();
      applyResponse(res);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'ทอย Death Save ไม่สำเร็จ');
    } finally {
      setBusy(false);
    }
  };

  if (initializing) {
    return null;
  }

  if (!session?.active || !session.player) {
    return <Navigate to="/start" replace />;
  }

  if (victory) {
    return (
      <div className="combat-page">
        <div className="combat-container">
          <VictoryOutcomeCard victory={victory} onContinue={() => navigate('/scene')} />
        </div>
      </div>
    );
  }

  if (defeat) {
    return (
      <div className="combat-page">
        <div className="combat-container">
          <DefeatOutcomeView
            defeat={defeat}
            onContinue={() =>
              navigate(
                defeat.outcome === 'captured' || session.context_flags.is_captive
                  ? '/prison'
                  : '/scene',
              )
            }
          />
        </div>
      </div>
    );
  }

  if (loading) {
    return (
      <div className="combat-page">
        <div className="combat-container">
          <div className="info-banner" role="status">
            <span>กำลังโหลดสนามรบ...</span>
          </div>
        </div>
      </div>
    );
  }

  if (!combat || !combat.active) {
    return (
      <div className="combat-page">
        <div className="combat-container">
          <section className="outcome-card">
            <h1 className="outcome-card__title">ไม่มีการต่อสู้ในขณะนี้</h1>
            <p className="outcome-card__summary">คุณสามารถกลับไปยังฉากเนื้อเรื่องได้ทันที</p>
            <div className="outcome-card__actions">
              <button type="button" className="btn-gold" onClick={() => navigate('/scene')}>
                กลับสู่ฉาก
              </button>
            </div>
          </section>
        </div>
      </div>
    );
  }

  const isDowned = combat.player_hp_current <= 0;
  const hasLivingAllies = combat.allies.some((a) => !a.downed);
  const recipient = { id: recipientId, select: setRecipientId };
  const simple = guided && !isDowned && combat.guide && combat.battlemap;

  return (
    <div className="combat-page">
      <div className="combat-container">
        {simple && combat.guide && combat.battlemap ? (
          <GuidedCombat
            recipient={recipient}
            combat={combat} guide={combat.guide} map={combat.battlemap}
            actorId={selectedActorId} targetId={selectedTargetId}
            pickActor={setSelectedActorId} pickTarget={setSelectedTargetId}
            busy={busy || diceOverlayOpen} onAction={handleAction} onMove={handleMoveTile}
            onAlly={handleCompanionAction} onEnd={handleEndTurnClick}
            onDetail={() => setGuided(false)} error={errorMsg} toast={toast}
            roll={lastCombatRoll} storyRequest={storyRequest} narrate={narrate} setNarrate={setNarrate}
          />
        ) : (
          <>
        {!isDowned && combat.guide && <button type="button" className="btn-ghost btn-sm" onClick={() => setGuided(true)}>กลับไปโหมดเล่นง่าย</button>}
        <TurnOrderBar round={combat.round} turnOrder={combat.turn_order} />

        {/* Surface / Smoke / Hazard banners (only when genuinely active) */}
        {(combat.room_surface || combat.smoke_active || combat.room_hazards.length > 0) && (
          <div className="combat-env-bar">
            {combat.room_surface && (
              <span className="tag-pill tag-pill--danger">
                พื้นผิว: {combat.room_surface} ({combat.room_surface_duration} รอบ)
              </span>
            )}
            {combat.smoke_active && (
              <span className="tag-pill">มีควันปกคลุม (โจมตีไกลเสียเปรียบ)</span>
            )}
            {combat.room_hazards.map((hz) => (
              <span key={hz} className="tag-pill tag-pill--danger">
                อันตราย: {hz}
              </span>
            ))}
          </div>
        )}

        {errorMsg && (
          <div className="stream-banner stream-banner--err" role="alert">
            <span>{errorMsg}</span>
            <button type="button" className="btn-ghost btn-sm" onClick={() => setErrorMsg(null)}>
              ปิด
            </button>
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

        {/* Player combat status strip */}
        <div className="combat-player-strip">
          <div className="combat-player-strip__main">
            <strong className="en-display">{combat.player_name}</strong>
            <span className="tabular-nums">
              HP {combat.player_hp_current}/{combat.player_hp_max}
              {combat.player_hp_temp > 0 ? ` (+${combat.player_hp_temp} Temp)` : ''} · AC {combat.player_ac}
            </span>
            {combat.player_concentration && (
              <span className="tag-pill">สมาธิ: {combat.player_concentration}</span>
            )}
            {combat.player_conditions.map((c) => (
              <span key={c.id} className="combat-cond-pill">
                {c.label_th}
                {c.duration ? ` ${c.duration}` : ''}
              </span>
            ))}
          </div>
          {!isDowned && <ActionChips economy={combat.action_economy} />}
        </div>

        {combat.battlemap && (() => {
          const ctrlAlly =
            selectedActorId !== 'player'
              ? combat.allies.find((a) => a.id === selectedActorId && !a.downed) ?? null
              : null;
          return (
            <BattlemapGrid
              battlemap={combat.battlemap}
              selectedTargetId={selectedTargetId}
              busy={busy}
              canMove={ctrlAlly ? true : !isDowned}
              onMoveTile={(x, y) => void handleMoveTile(x, y)}
              onSelectTarget={setSelectedTargetId}
              reachableOverride={ctrlAlly ? combat.battlemap.companion_reachable?.[ctrlAlly.id] ?? [] : undefined}
              movementRemainingOverride={ctrlAlly ? ctrlAlly.movement_ft ?? 30 : undefined}
              activeActorLabel={ctrlAlly ? ctrlAlly.name : undefined}
              actorId={selectedActorId}
              onActor={isDowned ? undefined : setSelectedActorId}
            />
          );
        })()}

        <EnemyGrid
          enemies={combat.enemies}
          selectedTargetId={selectedTargetId}
          onSelectTarget={setSelectedTargetId}
        />

        <RoundSummary
          roundSummary={combat.round_summary}
          pendingActions={combat.pending_actions_summary}
        />

        {(lastCombatRoll || rollingAttack) && (
          <div
            className={`combat-roll-banner ${
              lastCombatRoll
                ? lastCombatRoll.critical
                  ? 'combat-roll-banner--crit'
                  : lastCombatRoll.fumble
                    ? 'combat-roll-banner--fumble'
                    : lastCombatRoll.success
                      ? 'combat-roll-banner--hit'
                      : 'combat-roll-banner--miss'
                : ''
            }`}
            role="status"
          >
            <D20Die
              value={rollingAttack ? null : lastCombatRoll?.raw_roll ?? null}
              rollKey={combatRollKey}
              rolling={rollingAttack}
              outcome={
                !lastCombatRoll
                  ? 'neutral'
                  : lastCombatRoll.critical
                    ? 'crit'
                    : lastCombatRoll.fumble
                      ? 'fumble'
                      : lastCombatRoll.success
                        ? 'pass'
                        : 'fail'
              }
              size="md"
            />
            <div className="combat-roll-banner__info">
              <div className="combat-roll-banner__title">
                {rollingAttack
                  ? 'กำลังทอย d20...'
                  : lastCombatRoll
                    ? `${lastCombatRoll.label} · ${
                        rollVerdict(lastCombatRoll)
                      }`
                    : ''}
              </div>
              {!rollingAttack && lastCombatRoll && (
                <div className="combat-roll-banner__math tabular-nums">
                  d20 ({lastCombatRoll.raw_roll}){' '}
                  {lastCombatRoll.modifier >= 0
                    ? `+ ${lastCombatRoll.modifier}`
                    : `- ${Math.abs(lastCombatRoll.modifier)}`}{' '}
                  = {lastCombatRoll.total} vs {lastCombatRoll.target_label}{' '}
                  {lastCombatRoll.target_number}
                  {lastCombatRoll.damage > 0
                    ? ` · ดาเมจ ${lastCombatRoll.damage} ${lastCombatRoll.damage_type}`.trimEnd()
                    : ''}
                </div>
              )}
            </div>
          </div>
        )}

        {isDowned ? (
          <>
            <DeathSaveCard
              playerName={combat.player_name}
              deathSave={combat.death_save}
              lastRoll={lastDeathSaveRoll}
              rollKey={deathSaveRollKey}
              busy={busy}
              hasLivingAllies={hasLivingAllies}
              onRollDeathSave={() => void handleRollDeathSave()}
            />
            {hasLivingAllies && (
              <CombatActionPanel
                recipient={recipient}
                combat={combat}
                selectedTargetId={selectedTargetId}
                selectedActorId={selectedActorId}
                onSelectActor={setSelectedActorId}
                busy={busy}
                playerDowned={true}
                onAction={(req) => void handleAction(req)}
                onCompanionAction={handleCompanionAction}
                onEndTurnClick={handleEndTurnClick}
              />
            )}
          </>
        ) : (
          <CombatActionPanel
            recipient={recipient}
            combat={combat}
            selectedTargetId={selectedTargetId}
            selectedActorId={selectedActorId}
            onSelectActor={setSelectedActorId}
            busy={busy}
            onAction={(req) => void handleAction(req)}
            onCompanionAction={handleCompanionAction}
            onEndTurnClick={handleEndTurnClick}
          />
        )}
          </>
        )}
      </div>

      {/* §9.2 ConfirmDialog: gold safe button MUST be "กลับไปเลือก", secondary = "จบเทิร์น" */}
      <ConfirmDialog
        open={endTurnConfirmOpen}
        title="จบเทิร์นเลยไหม?"
        description="คุณยังมี Action ที่ไม่ได้ใช้ในเทิร์นนี้ หากจบเทิร์น ศัตรูจะเริ่มโจมตีทันที"
        cancelLabel="กลับไปเลือก"
        cancelVariant="gold"
        confirmLabel="จบเทิร์น"
        confirmVariant="secondary"
        safeDefault="cancel"
        busy={busy}
        onCancel={() => setEndTurnConfirmOpen(false)}
        onConfirm={() => void executeEndTurn()}
      />

      <CombatDiceOverlay
        open={diceOverlayOpen}
        rolling={rollingAttack}
        roll={lastCombatRoll}
        rollKey={combatRollKey}
        onClose={handleCloseDiceOverlay}
      />
    </div>
  );
}
