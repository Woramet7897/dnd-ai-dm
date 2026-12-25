import { useCallback, useEffect, useState } from 'react';
import { Navigate, useNavigate } from 'react-router-dom';
import { apiClient, PrisonActionResponse, PrisonRollResultDTO, PrisonStateDTO } from '../api/client';
import { CurrencyBadge } from '../components/shared/CurrencyBadge';
import { D20Die } from '../components/shared/D20Die';
import { useGame } from '../context/GameContext';

export function PrisonPage() {
  const navigate = useNavigate();
  const { session, setSession, setSceneState, initializing } = useGame();

  const [prison, setPrison] = useState<PrisonStateDTO | null>(null);
  const [loading, setLoading] = useState(true);
  const [busyAction, setBusyAction] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [lastRoll, setLastRoll] = useState<PrisonRollResultDTO | null>(null);
  const [rollKey, setRollKey] = useState(0);

  const loadPrison = useCallback(async () => {
    setLoading(true);
    setErrorMsg(null);
    try {
      const data = await apiClient.getPrisonState();
      setPrison(data);
      setSession(data.session);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'โหลดสถานะการถูกคุมขังไม่สำเร็จ');
    } finally {
      setLoading(false);
    }
  }, [setSession]);

  useEffect(() => {
    if (session?.active) {
      void loadPrison();
    }
  }, [session?.active, loadPrison]);

  const applyPrisonResponse = (res: PrisonActionResponse) => {
    setPrison(res.prison);
    setSceneState(res.state);
    setSession(res.state.session);
    setStatusMsg(res.message_th);
    if (res.roll) {
      setLastRoll(res.roll);
      setRollKey((k) => k + 1);
    }
  };

  const runAction = async (key: string, fn: () => Promise<PrisonActionResponse>) => {
    setBusyAction(key);
    setErrorMsg(null);
    try {
      const res = await fn();
      applyPrisonResponse(res);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'ดำเนินการไม่สำเร็จ');
    } finally {
      setBusyAction(null);
    }
  };

  if (initializing) return null;
  if (!session?.active || !session.player) return <Navigate to="/start" replace />;

  if (loading) {
    return (
      <div className="page-wrap">
        <div className="page-container page-container--narrow">
          <div className="info-banner" role="status">กำลังโหลดสถานะการถูกคุมขัง...</div>
        </div>
      </div>
    );
  }

  const mode = prison?.mode ?? 'none';

  return (
    <div className="page-wrap">
      <div className="page-container page-container--narrow">
        <header className="page-topbar">
          <div>
            <div className="en-kicker" style={{ fontSize: 11, color: 'var(--accent-gold)' }}>
              {mode === 'crime_cell'
                ? 'TOWN JAIL · CAPTIVITY'
                : mode === 'combat_captive'
                  ? 'CAPTURED · ESCAPE'
                  : mode === 'wanted_guards'
                    ? 'WANTED · GUARD CONFRONTATION'
                    : 'FREEDOM'}
            </div>
            <h1 className="page-title">
              {mode === 'crime_cell'
                ? 'ถูกคุมขังในห้องขัง'
                : mode === 'combat_captive'
                  ? 'ถูกจับเป็นเชลย'
                  : mode === 'wanted_guards'
                    ? 'ถูกหมายหัว · ทหารยามเข้าสกัด'
                    : 'ได้รับอิสรภาพแล้ว'}
            </h1>
          </div>
          {prison?.location_name && <span className="tag-pill">{prison.location_name}</span>}
        </header>

        {errorMsg && (
          <div className="stream-banner stream-banner--err" role="alert">
            <span>{errorMsg}</span>
            <button type="button" className="btn-ghost btn-sm" onClick={() => setErrorMsg(null)}>
              ปิด
            </button>
          </div>
        )}

        {statusMsg && !errorMsg && (
          <div className="info-banner" role="status">
            <span>{statusMsg}</span>
          </div>
        )}

        {lastRoll && (
          <div
            className={`prison-roll-banner ${
              lastRoll.critical
                ? 'combat-roll-banner--crit'
                : lastRoll.fumble
                  ? 'combat-roll-banner--fumble'
                  : lastRoll.success
                    ? 'combat-roll-banner--hit'
                    : 'combat-roll-banner--miss'
            }`}
            role="status"
          >
            <D20Die
              value={busyAction === 'lockpick' || busyAction === 'escape' || busyAction === 'reroll' || busyAction === 'persuade' ? null : lastRoll.raw_roll}
              rollKey={rollKey}
              rolling={busyAction === 'lockpick' || busyAction === 'escape' || busyAction === 'reroll' || busyAction === 'persuade'}
              outcome={
                lastRoll.critical
                  ? 'crit'
                  : lastRoll.fumble
                    ? 'fumble'
                    : lastRoll.success
                      ? 'pass'
                      : 'fail'
              }
              size="md"
            />
            <div className="combat-roll-banner__info">
              <div className="combat-roll-banner__title">
                {lastRoll.label_th} ·{' '}
                {lastRoll.critical
                  ? 'คริติคอล!'
                  : lastRoll.fumble
                    ? 'Natural 1 · พลาด'
                    : lastRoll.success
                      ? 'สำเร็จ!'
                      : 'ไม่สำเร็จ'}
              </div>
              <div className="combat-roll-banner__math tabular-nums">
                d20 ({lastRoll.raw_roll}){' '}
                {lastRoll.modifier >= 0 ? `+ ${lastRoll.modifier}` : `- ${Math.abs(lastRoll.modifier)}`} ={' '}
                {lastRoll.total} vs DC {lastRoll.dc}
                {lastRoll.reroll_die !== null ? ` (ทอยซ้ำได้ ${lastRoll.reroll_die})` : ''}
              </div>
            </div>
          </div>
        )}

        {/* D9 Mode 1: Crime Imprisonment Cell — STRICTLY NO Pay Bounty button inside cell */}
        {prison && mode === 'crime_cell' && (
          <>
            <section className="panel-card">
              <div className="prison-meta-grid">
                <div className="prison-stat-box">
                  <div className="prison-stat-box__label">โทษจำคุกคงเหลือ</div>
                  <div className="prison-stat-box__val tabular-nums">{prison.prison_days_left} วัน</div>
                </div>
                <div className="prison-stat-box">
                  <div className="prison-stat-box__label">ค่าปรับเมื่อพ้นโทษ</div>
                  <div className="prison-stat-box__val">
                    <CurrencyBadge
                      currency={{ gp: prison.bounty, sp: 0, cp: 0, text: prison.bounty_text }}
                      showAll={false}
                    />
                  </div>
                </div>
                <div className="prison-stat-box">
                  <div className="prison-stat-box__label">เงินติดตัว</div>
                  <div className="prison-stat-box__val">
                    <CurrencyBadge currency={prison.player_currency} showAll />
                  </div>
                </div>
              </div>

              <p className="panel-desc" style={{ margin: 0 }}>
                ไม่สามารถจ่ายค่าหัวเพื่อปล่อยตัวจากในห้องขังได้ คุณต้องเลือกชดใช้โทษจนครบหรือเสี่ยงสะเดาะกุญแจหลบหนี
              </p>
            </section>

            <section className="panel-card">
              <h2 className="section-heading">ทรัพย์สินที่ถูกยึด ({prison.confiscated_items.length} ชิ้น)</h2>
              {prison.confiscated_items.length === 0 ? (
                <div className="empty-box">ไม่มีสิ่งของถูกยึดไว้ในห้องหลักฐาน</div>
              ) : (
                <ul className="prison-items-list">
                  {prison.confiscated_items.map((item, idx) => (
                    <li key={`${item.id}-${idx}`} className="prison-item-row">
                      <span>{item.name}</span>
                      {item.stolen ? (
                        <span className="tag-pill tag-pill--danger">ของที่ขโมย (ถูกริบหากชดใช้โทษ)</span>
                      ) : (
                        <span className="tag-pill tag-pill--safe">ทรัพย์สินปกติ (คืนเมื่อพ้นโทษ)</span>
                      )}
                    </li>
                  ))}
                </ul>
              )}
            </section>

            <div className="prison-grid">
              <section className="panel-card prison-action-card">
                <h2 className="section-heading">ชดใช้โทษจนครบ</h2>
                <p className="panel-desc">
                  เวลาจะเดินไปข้างหน้า {prison.prison_days_left} วัน ชำระค่าปรับตามกำลังที่มี รับคืนทรัพย์สินปกติ
                  {prison.has_stolen_items ? ' (ของที่ขโมยจะถูกริบ)' : ''} และกลับคืนสู่เมืองอย่างปลอดภัย
                </p>
                <div className="prison-action-card__foot">
                  <button
                    type="button"
                    className="btn-gold"
                    disabled={busyAction !== null}
                    onClick={() => void runAction('serve', () => apiClient.servePrisonTime())}
                  >
                    {busyAction === 'serve' ? 'กำลังดำเนินการ...' : 'ชดใช้โทษจนครบ'}
                  </button>
                </div>
              </section>

              <section className="panel-card prison-action-card">
                <h2 className="section-heading">สะเดาะกุญแจหนี</h2>
                <p className="panel-desc">
                  ทอย 2 ขั้นต่อเนื่อง: Sleight of Hand DC 14 ({prison.lockpick_soh_chance}%) → Stealth DC 13 (
                  {prison.lockpick_stealth_chance}%) · หากสำเร็จจะได้ของคืนทั้งหมด แต่หากพลาดจะถูกเพิ่มโทษ +1 วัน
                </p>
                <div className="prison-action-card__foot">
                  <button
                    type="button"
                    className="btn-ghost"
                    disabled={busyAction !== null}
                    onClick={() => void runAction('lockpick', () => apiClient.attemptLockpickEscape())}
                  >
                    {busyAction === 'lockpick' ? 'กำลังทอย...' : 'ลองสะเดาะกุญแจหนี'}
                  </button>
                </div>
              </section>
            </div>
          </>
        )}

        {/* D9 Mode 2: Combat Defeat Captivity (DEX DC 15 + Heroic Inspiration reroll per D10) */}
        {prison && mode === 'combat_captive' && (
          <section className="panel-card prison-action-card">
            <h2 className="section-heading">หาทางหลบหนีจากการจับกุม</h2>
            <p className="panel-desc">
              คุณถูกศัตรูจับตัวไว้จากการพ่ายแพ้ในการต่อสู้ สามารถทอย DEX DC 15 (โอกาสสำเร็จ{' '}
              <span className="tabular-nums">{prison.escape_dex_chance}%</span>) เพื่อสลัดพันธนาการและกลับไปยังจุดปลอดภัยล่าสุด
              · ใช้เวลา 1 ช่วงต่อการลอง 1 ครั้ง
            </p>

            {prison.pending_escape_reroll && (
              <div className="prison-reroll-box">
                <div>
                  <strong>ใช้แรงบันดาลใจทอยซ้ำได้</strong>
                  <div className="stream-banner__sub tabular-nums">
                    ผลการทอยก่อนหน้า: d20 ({prison.pending_escape_reroll.original_roll}) ={' '}
                    {prison.pending_escape_reroll.original_total} vs DC {prison.pending_escape_reroll.dc} · เหลือแรงบันดาลใจ{' '}
                    {prison.pending_escape_reroll.inspiration_available} แต้ม
                  </div>
                </div>
                <button
                  type="button"
                  className="btn-gold"
                  disabled={busyAction !== null}
                  onClick={() => void runAction('reroll', () => apiClient.rerollCaptiveEscape())}
                >
                  {busyAction === 'reroll' ? 'กำลังทอยซ้ำ...' : 'ใช้แรงบันดาลใจทอยซ้ำ'}
                </button>
              </div>
            )}

            <div className="prison-action-card__foot">
              <button
                type="button"
                className="btn-gold"
                disabled={busyAction !== null}
                onClick={() => void runAction('escape', () => apiClient.attemptCaptiveEscape())}
              >
                {busyAction === 'escape'
                  ? 'กำลังทอย...'
                  : `ลองหลบหนี (DEX DC 15 · ${prison.escape_dex_chance}%)`}
              </button>
            </div>
          </section>
        )}

        {/* D9 Mode 3: Pre-Jail Wanted Guards Confrontation */}
        {prison && mode === 'wanted_guards' && (
          <>
            <section className="panel-card">
              <div className="prison-meta-grid">
                <div className="prison-stat-box">
                  <div className="prison-stat-box__label">ค่าหัวปัจจุบัน</div>
                  <div className="prison-stat-box__val">
                    <CurrencyBadge
                      currency={{ gp: prison.bounty, sp: 0, cp: 0, text: prison.bounty_text }}
                      showAll={false}
                    />
                  </div>
                </div>
                <div className="prison-stat-box">
                  <div className="prison-stat-box__label">เงินติดตัว</div>
                  <div className="prison-stat-box__val">
                    <CurrencyBadge currency={prison.player_currency} showAll />
                  </div>
                </div>
              </div>
            </section>

            <div className="prison-grid">
              <section className="panel-card prison-action-card">
                <h2 className="section-heading">เจรจาเกลี้ยกล่อมทหารยาม</h2>
                <p className="panel-desc">
                  ทอย Persuasion (CHA) DC 15 · โอกาสสำเร็จ{' '}
                  <span className="tabular-nums">{prison.persuade_cha_chance}%</span> · หากพลาดจะถูกจับเข้าห้องขังและริบของทันที
                </p>
                <div className="prison-action-card__foot">
                  <button
                    type="button"
                    className="btn-ghost"
                    disabled={busyAction !== null}
                    onClick={() => void runAction('persuade', () => apiClient.persuadeGuards())}
                  >
                    {busyAction === 'persuade'
                      ? 'กำลังทอย...'
                      : `เจรจา (CHA DC 15 · ${prison.persuade_cha_chance}%)`}
                  </button>
                </div>
              </section>

              <section className="panel-card prison-action-card">
                <h2 className="section-heading">จ่ายค่าหัวเพื่อยุติคดี</h2>
                <p className="panel-desc">
                  ชำระค่าหัวทั้งหมด {prison.bounty_text} เพื่อล้างสถานะหมายหัวและเดินทางได้ตามปกติ
                </p>
                <div className="prison-action-card__foot">
                  <button
                    type="button"
                    className="btn-gold"
                    disabled={busyAction !== null || !prison.can_pay_bounty || !prison.can_afford_bounty}
                    onClick={() => void runAction('pay_bounty', () => apiClient.payBounty())}
                  >
                    {busyAction === 'pay_bounty'
                      ? 'กำลังชำระ...'
                      : prison.can_afford_bounty
                        ? `จ่ายค่าหัว (${prison.bounty_text})`
                        : 'เงินไม่พอจ่ายค่าหัว'}
                  </button>
                </div>
              </section>
            </div>
          </>
        )}

        {/* Mode 4: Freed / Not Wanted */}
        {mode === 'none' && (
          <section className="outcome-card">
            <h2 className="outcome-card__title">คุณเป็นอิสระแล้ว</h2>
            <p className="outcome-card__summary">
              {statusMsg || 'ไม่มีสถานะคุมขังหรือหมายหัวค้างอยู่ สามารถกลับสู่ฉากผจญภัยต่อได้ทันที'}
            </p>
            <div className="outcome-card__actions">
              <button type="button" className="btn-gold" onClick={() => navigate('/scene')}>
                กลับสู่ฉาก
              </button>
            </div>
          </section>
        )}
      </div>
    </div>
  );
}
