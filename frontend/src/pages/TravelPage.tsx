import { useCallback, useEffect, useState } from 'react';
import { Navigate, useNavigate } from 'react-router-dom';
import { apiClient, TravelExitDTO, TravelStateDTO } from '../api/client';
import { ConfirmDialog } from '../components/shared/ConfirmDialog';
import { WorldNodeMap } from '../components/travel/WorldNodeMap';
import { useGame } from '../context/GameContext';

export function TravelPage() {
  const navigate = useNavigate();
  const { session, setSession, setSceneState, initializing } = useGame();

  const [travel, setTravel] = useState<TravelStateDTO | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [pendingExit, setPendingExit] = useState<TravelExitDTO | null>(null);

  const loadTravel = useCallback(async () => {
    setLoading(true);
    setErrorMsg(null);
    try {
      const data = await apiClient.getTravelState();
      setTravel(data);
      setSession(data.session);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'โหลดข้อมูลการเดินทางไม่สำเร็จ');
    } finally {
      setLoading(false);
    }
  }, [setSession]);

  useEffect(() => {
    if (session?.active) {
      void loadTravel();
    }
  }, [session?.active, loadTravel]);

  const executeMove = async (direction: string) => {
    setPendingExit(null);
    setBusy(true);
    setErrorMsg(null);
    try {
      const res = await apiClient.moveTravel(direction);
      setSceneState(res.state);
      setSession(res.state.session);
      setTravel(res.travel);
      if (res.combat_started) {
        navigate('/combat');
      } else {
        navigate('/scene');
      }
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'เดินทางไม่สำเร็จ');
    } finally {
      setBusy(false);
    }
  };

  const handleExitClick = (exit: TravelExitDTO) => {
    if (!travel?.can_travel || busy) return;
    if (exit.requires_confirm) {
      setPendingExit(exit);
    } else {
      void executeMove(exit.direction);
    }
  };

  const handleDirectionSelect = (direction: string) => {
    const match = travel?.exits.find((e) => e.direction === direction);
    if (match) {
      handleExitClick(match);
    }
  };

  if (initializing) return null;
  if (!session?.active || !session.player) return <Navigate to="/start" replace />;

  if (loading) {
    return (
      <div className="page-wrap">
        <div className="page-container">
          <div className="info-banner">กำลังโหลดเส้นทาง...</div>
        </div>
      </div>
    );
  }

  if (!travel) {
    return null;
  }

  return (
    <div className="page-wrap">
      <div className="page-container">
        <header className="page-header">
          <div>
            <h1 className="page-title">เดินทาง</h1>
            <div className="page-subtitle">
              เลือกเส้นทาง · ทุกเส้นทางใช้เวลา 1 ขั้น · ตอนนี้อยู่ที่ {travel.current_room_name} ({travel.current_room_type_th})
            </div>
          </div>
          <span className="tag-pill">
            วันที่ {travel.day} · {travel.period_th}
          </span>
        </header>

        {errorMsg && (
          <div className="stream-banner stream-banner--err" role="alert">
            <span>{errorMsg}</span>
          </div>
        )}

        {!travel.can_travel && travel.locked_reason && (
          <div className="stream-banner stream-banner--warn" role="status">
            <span>{travel.locked_reason}</span>
            <button
              type="button"
              className="btn-gold btn-sm"
              onClick={() => navigate(session.context_flags.is_combat_active ? '/combat' : '/scene')}
            >
              กลับสู่ฉาก
            </button>
          </div>
        )}

        {travel.world_map && travel.world_map.nodes.length > 0 && (
          <WorldNodeMap
            worldMap={travel.world_map}
            canTravel={travel.can_travel}
            busy={busy}
            onSelectDirection={handleDirectionSelect}
          />
        )}

        <div className="travel-exits-list">
          {travel.exits.map((exit) => (
            <button
              key={exit.direction}
              type="button"
              className="travel-exit-card"
              disabled={!travel.can_travel || busy}
              aria-disabled={!travel.can_travel || busy}
              onClick={() => handleExitClick(exit)}
            >
              <span className="travel-exit-card__dir">{exit.direction_th}</span>
              <div className="travel-exit-card__body">
                <div className="travel-exit-card__name">{exit.room_name}</div>
                <div className="travel-exit-card__type">
                  {exit.room_type_th}
                  {exit.is_visited ? ' · เคยไปมาแล้ว' : ' · พื้นที่ใหม่'}
                </div>
              </div>
              <span
                className={`tag-pill ${
                  exit.is_safe || exit.is_cleared ? 'tag-pill--safe' : 'tag-pill--danger'
                }`}
              >
                {exit.is_safe ? 'ปลอดภัย' : exit.is_cleared ? 'เคลียร์แล้ว' : 'ยังไม่เคลียร์'}
              </span>
            </button>
          ))}
        </div>

        <section className="panel-card">
          <div className="panel-card__section-title">
            พื้นที่ที่สำรวจแล้ว ({travel.visited_areas.length})
          </div>
          <div className="visited-chips">
            {travel.visited_areas.map((area) => (
              <span
                key={area.room_id}
                className={`tag-pill ${area.is_current ? 'tag-pill--gold' : ''}`}
                title={area.room_type_th}
              >
                {area.room_name}
                {area.is_current ? ' (ที่นี่)' : ''}
              </span>
            ))}
          </div>
        </section>
      </div>

      <ConfirmDialog
        open={Boolean(pendingExit)}
        title={`เดินทางไป ${pendingExit?.room_name ?? ''}?`}
        description={`${pendingExit?.room_type_th ?? ''} · ยังไม่เคลียร์ · ใช้เวลา 1 ขั้น`}
        cancelLabel="ยกเลิก"
        confirmLabel="เดินทาง"
        confirmVariant="gold"
        safeDefault="cancel"
        busy={busy}
        onCancel={() => setPendingExit(null)}
        onConfirm={() => pendingExit && void executeMove(pendingExit.direction)}
      />
    </div>
  );
}
