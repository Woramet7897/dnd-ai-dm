import { useEffect, useRef, useState } from 'react';
import {
  apiClient, BattleChoice, BattleGuide, BattlemapDTO, CombatActionRequest, CombatLastRollDTO, CombatStateDTO,
} from '../../api/client';
import { BattlemapGrid } from './BattlemapGrid';
import { spellRecipient, spellTarget } from './spellTarget';
import { SpellRecipientPicker, type SpellRecipient } from './SpellRecipientPicker';
import './GuidedCombat.css';

interface Props {
  combat: CombatStateDTO;
  recipient: SpellRecipient;
  guide: BattleGuide;
  storyRequest: React.MutableRefObject<{ key: string; result: Promise<Advice> } | null>;
  narrate: boolean;
  setNarrate: (on: boolean) => void;
  map: BattlemapDTO;
  actorId: string;
  targetId: string | null;
  pickActor: (id: string) => void;
  pickTarget: (id: string) => void;
  busy: boolean;
  onAction: (req: CombatActionRequest) => void;
  onMove: (x: number, y: number) => void;
  onAlly: (type: 'attack' | 'heal' | 'defend' | 'class_skill') => void;
  onEnd: () => void;
  onDetail: () => void;
  error: string | null;
  toast: string | null;
  roll: CombatLastRollDTO | null;
}

const costs: Record<string, string> = {
  action: 'หลัก', bonus_action: 'เสริม', reaction: 'ตอบโต้', move: 'เดิน', free: 'ฟรี',
};
function baseDamage(dice: string) {
  const match = /^(\d+)d(\d+)([+-]\d+)?$/i.exec(dice.trim());
  if (!match) return dice;
  const count = Number(match[1]), sides = Number(match[2]), add = Number(match[3] ?? 0);
  return Math.max(1, count + add) + '–' + Math.max(1, count * sides + add) + ' (' + dice + ')';
}

type Advice = Awaited<ReturnType<typeof apiClient.battleGuide>>;
const explainError = (err: unknown) => err instanceof Error ? err.message : 'ติดต่อ DM ไม่สำเร็จ';

function RoundStory({ guide, combat, storyRequest }: Pick<Props, 'guide' | 'combat' | 'storyRequest'>) {
  const [story, setStory] = useState('');
  const [error, setError] = useState('');
  const [retry, setRetry] = useState(0);
  const { encounter_id, nearest_id } = guide;
  const { round } = combat;
  useEffect(() => {
    let active = true;
    const key = encounter_id + ':' + round;
    if (storyRequest.current?.key !== key) {
      storyRequest.current = { key, result: apiClient.battleGuide(encounter_id, round, nearest_id) };
    }
    storyRequest.current.result.then(res => { if (active) setStory(res.text); })
      .catch(err => { if (active) setError(explainError(err)); });
    return () => { active = false; };
  }, [encounter_id, round, nearest_id, retry, storyRequest]);
  return (
    <div className="gc-story" aria-live="polite">
      <strong>DM · {round === 1 ? 'เปิดฉาก' : 'ต้นรอบ'}</strong>{' '}
      {error ? <>{error} <button className="btn-ghost btn-sm" onClick={() => {
        setError(''); storyRequest.current = null; setRetry(n => n + 1);
      }}>ลองใหม่</button></> : story || 'กำลังบรรยายฉาก… คุณเริ่มเล่นได้เลย'}
    </div>
  );
}

function AskDM({ guide, combat, targetId, busy, renderChoice }: Pick<Props, 'guide' | 'combat' | 'targetId' | 'busy'> & {
  renderChoice: (key: string) => React.ReactNode;
}) {
  const [question, setQuestion] = useState('');
  const [waiting, setWaiting] = useState(false);
  const [answer, setAnswer] = useState<Advice | null>(null);
  const serial = useRef(0);
  useEffect(() => {
    setAnswer(null);
    setQuestion('');
    setWaiting(false);
    return () => { serial.current++; };
  }, [combat, targetId]);
  return (
    <form className="gc-ask" onSubmit={async e => {
      e.preventDefault();
      if (!question.trim() || busy || waiting) return;
      setWaiting(true);
      setAnswer(null);
      const id = ++serial.current;
      try {
        const result = await apiClient.battleGuide(guide.encounter_id, combat.round, targetId, question.trim());
        if (id === serial.current) setAnswer(result);
      } catch (err) {
        if (id === serial.current) setAnswer({ text: explainError(err), choice: null });
      } finally {
        if (id === serial.current) setWaiting(false);
      }
    }}>
      <div className="gc-row">
        <input aria-label="เสนอแผนให้ DM" placeholder="พิมพ์แผนของคุณ" maxLength={400}
          disabled={waiting} value={question} onChange={e => { setQuestion(e.target.value); setAnswer(null); }} />
        <button className="btn-ghost" disabled={busy || waiting || !question.trim()}>{waiting ? 'รอ DM…' : 'ถาม DM'}</button>
      </div>
      {answer && <div role="status">{answer.text}
        {answer.choice && <><div className="gc-hint">กดเพื่อยืนยันคำสั่งนี้</div>{renderChoice(answer.choice)}</>}
      </div>}
    </form>
  );
}

export function GuidedCombat({
  combat, recipient, guide, map, actorId, targetId, pickActor, pickTarget, busy,
  onAction, onMove, onAlly, onEnd, onDetail, error, toast, roll, storyRequest, narrate, setNarrate,
}: Props) {
  const [mapOpen, setMapOpen] = useState(false);
  const [tab, setTab] = useState('main');
  const [prop, setProp] = useState('');
  const actor = combat.allies.find(a => a.id === actorId);
  const target = combat.enemies.find(e => e.id === targetId);
  const econ = combat.action_economy;
  const cannotAct = !actor && combat.player_conditions.some(c => ['stunned', 'held', 'paralyzed', 'sleeping'].includes(c.id));
  const actions = actor ? actor.actions_remaining ?? 0 : econ.actions_remaining;
  const move = actor?.movement_ft ?? econ.movement_ft;
  const party = [
    { id: 'player', name: combat.player_name, hp_current: combat.player_hp_current,
      hp_max: combat.player_hp_max, downed: false, actions_remaining: econ.actions_remaining },
    ...combat.allies,
  ];
  function selectActor(id: string) {
    pickActor(id);
    setTab('main');
    setProp('');
  }
  const number = (id: string) => combat.enemies.findIndex(e => e.id === id) + 1;
  const board = { ...map, entities: map.entities.map(e =>
    e.side === 'enemy' ? { ...e, initials: String(number(e.id)) } : e) };
  const position = (id: string | null) => map.entities.find(e => e.id === id);
  const from = position(actorId), to = position(targetId);
  const distance = from && to ? Math.max(Math.abs(from.x-to.x), Math.abs(from.y-to.y)) * map.tile_feet : null;
  const options = guide.options.filter(o => !o.target_id || o.target_id === targetId);
  const attacks = options.filter(o => o.key.startsWith('attack:'));
  function attackOdds(id: string) {
    const chances = guide.options.flatMap(o =>
      o.target_id === id && o.key.startsWith('attack:') && o.chance != null ? [o.chance] : []);
    if (!chances.length) return 'อาวุธไม่ถึง';
    const low = Math.min(...chances), high = Math.max(...chances);
    return 'โดน ' + (low === high ? low : low + '–' + high) + '%';
  }
  const living = combat.enemies.filter(e => !e.downed);
  const scene = options.filter(o => !attacks.includes(o) && o.key !== 'defend');
  const defend = options.find(o => o.key === 'defend');
  const objects = scene.filter(o => o.key.startsWith('object:'));
  const [pending, setPending] = useState<BattleChoice>();
  const preview = objects.find(o => o === pending);
  useEffect(() => { setPending(undefined); }, [combat, actorId, targetId, tab, prop]);
  const status = cannotAct ? 'ติดสถานะที่ทำให้ใช้คำสั่งไม่ได้'
    : !actions ? 'ใช้การกระทำหลักแล้ว'
    : combat.player_hp_current * 3 <= combat.player_hp_max ? 'พลังชีวิตต่ำ' : null;
  const magic = combat.spells.map(s => {
    const receiver = spellRecipient(s, combat, recipient.id, targetId);
    const { disabled, reason, range } = spellTarget(s, receiver.id ?? null);
    return {
      key: 'spell:' + s.spell_id, label: s.name,
      needsRecipient: s.target_mode === 'self_or_ally',
      hint: [receiver.label, range,
        s.level ? 'ช่องเวท ' + s.default_slot_level : '', s.summary, reason].filter(Boolean).join(' · '),
      cost: s.action_cost, walk: 0, disabled: disabled || receiver.missing,
    };
  });
  const items = combat.consumables.map(i => ({
    key: 'item:' + i.item_id, label: i.name + ' ×' + i.quantity, hint: i.disabled_reason || i.description_th,
    cost: i.action_cost, walk: 0, disabled: !i.available,
  }));
  const use = (key: string) => {
    const [type, id] = key.split(':');
    const target_id = targetId;
    if (type === 'attack') return onAction({ action_type: 'attack', target_id, weapon_index: Number(id) });
    if (key === 'push' || key === 'prone') return onAction({ action_type: 'shove', target_id, shove_type: key });
    if (type === 'spell') {
      const spell = combat.spells.find(s => 'spell:' + s.spell_id === key);
      if (!spell) return;
      const receiver = spellRecipient(spell, combat, recipient.id, targetId);
      if (!receiver.missing) onAction({ action_type: 'spell', target_id: receiver.id,
        spell_id: spell.spell_id, upcast_level: spell.default_slot_level || undefined });
      return;
    }
    if (type === 'item') return onAction({ action_type: 'item', item_id: id });
    if (key === 'high') {
      const high = scene.find(o => o.key === key);
      if (high?.x != null && high.y != null) onMove(high.x, high.y);
      return;
    }
    onAction({ action_type: 'tactic', tactic_id: key, target_id });
  };
  const render = (o: BattleChoice & { disabled?: boolean }) => {
    const weapon = o.key.startsWith('attack:') ? combat.weapons.find(w => w.index === Number(o.key.slice(7))) : undefined;
    const hint = weapon ? ['ดาเมจพื้นฐาน ' + baseDamage(weapon.damage), ...o.hint.split(' · ').slice(2)].join(' · ') : o.hint;
    return (
      <button key={o.key} type="button" className="gc-choice" data-choice={o.key}
        disabled={busy || cannotAct || o.disabled || (o.cost === 'action' && !actions) ||
          (o.cost === 'bonus_action' && !econ.bonus_remaining) || (o.cost === 'reaction' && !econ.reaction_remaining)}
        onClick={() => {
          if (o.key.startsWith('object:')) {
            setMapOpen(true);
            setPending(o);
            requestAnimationFrame(() => sceneStart.current?.querySelector('.gc-preview')?.scrollIntoView({block: 'center'}));
            return;
          }
          setPending(undefined); setProp(''); use(o.key);
        }}>
        <span>
          <strong>{o.key.startsWith('object:') && 'ดูรัศมี · '}{weapon ? 'โจมตี · ' + weapon.name : o.label}</strong>
          {o.chance != null && <b>{weapon ? 'โดน ' : 'สำเร็จ '}{o.chance}%</b>}
          <small>{o.walk > 0 && o.cost !== 'move' ? 'เดินให้ ' + o.walk + ' ฟุต · ' : ''}{hint}</small>
        </span>
        <span className="gc-cost">{costs[o.cost] || o.cost}{o.cost === 'move' && ' ' + o.walk + ' ฟุต'}</span>
      </button>
    );
  };
  const sceneStart = useRef<HTMLElement>(null);
  useEffect(() => {
    sceneStart.current?.scrollIntoView({block: 'start'});
    setMapOpen(false);
    setTab('main');
    setProp('');
  }, [combat.round, guide.encounter_id]);
  const showControls = () => {
    if (window.matchMedia('(max-width:800px)').matches) {
      setMapOpen(false);
      setPending(undefined);
      requestAnimationFrame(() => sceneStart.current?.scrollIntoView({block: 'start'}));
    }
  };
  const sceneOptions = prop ? scene.filter(o => o.key === 'object:' + prop) : scene;
  const flags = [
    ...(actor?.conditions ?? combat.player_conditions).map(c => c.label_th),
    !actor && combat.player_concentration && 'สมาธิ ' + combat.player_concentration,
    combat.smoke_active && 'มีควัน', combat.room_surface,
  ].filter(Boolean);
  return (
    <section ref={sceneStart} className="gc" data-map={mapOpen}>
      <header className="gc-row">
        <h1><span>รอบ {combat.round}</span> {guide.location}</h1>
        <div className="gc-row">
          <button className="btn-ghost btn-sm" onClick={onDetail} disabled={busy}>โหมดละเอียด</button>
        </div>
      </header>
      <div className="gc-intro">
        <div>{guide.summary}</div>
        {narrate && <RoundStory key={guide.encounter_id + ':' + combat.round} guide={guide} combat={combat} storyRequest={storyRequest} />}
      </div>
      <div className="gc-party" aria-label="เลือกตัวละคร">
        {party.map((a, i) => <button key={a.id} disabled={busy || a.downed} aria-pressed={a.id === actorId}
          onClick={() => selectActor(a.id)}>
          <strong>{i === 0 ? 'คุณ' : a.name}</strong>
          <small>{a.downed ? 'ล้ม' : !a.actions_remaining ? '✓' : 'HP'} {a.hp_current}/{a.hp_max}{!i && combat.player_hp_temp > 0 ? ' +' + combat.player_hp_temp : ''}</small>
          <span style={{width: Math.max(0, Math.min(100, a.hp_current / Math.max(1, a.hp_max) * 100)) + '%'}} />
        </button>)}
      </div>
      <div className="gc-switch">
        <button type="button" aria-pressed={!mapOpen} onClick={showControls}>คำสั่งต่อสู้</button>
        <button type="button" aria-pressed={mapOpen} onClick={() => setMapOpen(true)}>แผนที่ / เดิน</button>
      </div>
      <div className="gc-columns">
        <div className="gc-board">
          {error && <div className="gc-mobile-cues" role="alert">{error}</div>}
          <BattlemapGrid guided battlemap={board} danger={preview} selectedTargetId={targetId} busy={busy} canMove={move > 0}
            onMoveTile={onMove} onSelectTarget={id => { pickTarget(id); setProp(''); showControls(); }} onActor={selectActor} actorId={actorId}
            onProp={id => { pickActor('player'); setProp(id); setTab('scene'); showControls(); }}
            reachableOverride={actor ? map.companion_reachable?.[actor.id] ?? [] : undefined}
            movementRemainingOverride={move} activeActorLabel={actor?.name ?? 'คุณ'} />
          {preview && <div className="gc-preview" role="status">
            <strong>{preview.label} · ช่องสีส้มจะได้รับผล</strong>
            <div>{preview.walk > 0 && 'เดิน ' + preview.walk + ' ฟุต · '}{preview.hint}</div>
            {!!preview.friendly?.length && <div>ฝ่ายเราในรัศมี · {preview.friendly.join(', ')}</div>}
            <div className="gc-row">
              <button className="btn-ghost" disabled={busy} onClick={() => {setPending(undefined); showControls();}}>ยกเลิก</button>
              <button className="btn-primary" disabled={busy || cannotAct || !actions} onClick={() => {
                setPending(undefined); setProp(''); showControls(); use(preview.key);
              }}>{preview.friendly?.length ? 'ยืนยันแม้โดนฝ่ายเรา' : 'ยืนยันใช้วัตถุ'}</button>
            </div>
          </div>}
          {guide.cues.length > 0 && <div className="gc-hint gc-map-cues">{guide.cues.join(' • ')}</div>}
        </div>
        <div className="gc-panel">
          <div className="gc-turn" aria-live="polite">
            <strong>กำลังคุม {actor?.name ?? combat.player_name}</strong>
            <span>เกราะ AC {actor?.ac ?? combat.player_ac}</span>
          </div>
          <div className="gc-budget">
            <span data-spent={!actions}>หลัก {actions}</span>
            {!actor && <>
              <span data-spent={!econ.bonus_remaining}>เสริม {econ.bonus_remaining}</span>
              <span data-spent={!econ.reaction_remaining}>ตอบโต้ {econ.reaction_remaining}</span>
            </>}
            <span data-spent={!move}>เดิน {move} ฟุต</span>
          </div>
          <details className="rule-note">
            <summary>เล่นเทิร์นนี้อย่างไร · HP / AC / DC</summary>
            <p>เลือกเป้าหมายแล้วใช้การกระทำหลัก เช่น โจมตี เดินได้ตามระยะที่เหลือ ใช้การกระทำเสริม เช่น ผลัก แล้วจึงจบเทิร์น การตอบโต้มีแต้มแยก เช่น ใช้เวทโล่</p>
            <p>HP คือพลังชีวิต ส่วน AC คือค่าป้องกัน ปกติทอยลูกเต๋า 20 หน้าแล้วบวกโบนัสโจมตีให้ถึง AC จึงทอยความเสียหาย ส่วน DC คือแต้มที่ต้องถึงเพื่อผ่านการทดสอบ</p>
          </details>
          <div className="gc-targets" role="group" aria-label="เลือกเป้าหมาย">
            {living.map(e => {
              return <button type="button" key={e.id} disabled={busy} aria-pressed={targetId === e.id}
                onClick={() => {pickTarget(e.id); setProp('');}}>
                <strong>{number(e.id)} · {e.name}{e.phase2_active ? ' ระยะ 2' : ''}</strong>
                <small>HP {e.hp_current}/{e.hp_max}{!!e.temp_hp && ' +' + e.temp_hp}</small>
                {!actor && !!actions && !cannotAct && <small className="gc-odds">{attackOdds(e.id)}</small>}
              </button>;
            })}
          </div>
          {target && <div className="gc-focus">
            เป้าหมาย · {target.name} · AC {target.ac}{distance != null && ' · ห่าง ' + distance + ' ฟุต'}
            {target.conditions.length > 0 && ' · ' + target.conditions.map(c => c.label_th).join(' · ')}
          </div>}
          {!!flags.length && <div className="gc-hint">{flags.join(' · ')}</div>}
          {error && <div role="alert">{error}</div>}
          {!error && (toast !== combat.round_summary?.paragraph || !!roll) && (toast || roll) && <div role="status" className="gc-feedback">
            {toast || combat.pending_actions_summary.slice(-1)[0] || roll?.label}
          </div>}
          {actor ? <>
            <button className="gc-choice" disabled={busy || !actions || !target} onClick={() => onAlly('attack')}>
              โจมตี · {actor.primary_attack_label}</button>
            {actor.class_skill_name && <button className="gc-choice" disabled={busy || !actions ||
              !actor.class_skill_remaining || (actor.class_skill_needs_enemy && !target)} onClick={() => onAlly('class_skill')}>
              <span>{actor.class_skill_name} ×{actor.class_skill_remaining}<small>{actor.class_skill_desc_th}</small></span></button>}
            {actor.can_heal && <button className="gc-choice" disabled={busy || !actions || !actor.heals_remaining}
              onClick={() => onAlly('heal')}>รักษาคนเจ็บหนัก ×{actor.heals_remaining}</button>}
            <button className="gc-choice" disabled={busy || !actions} onClick={() => onAlly('defend')}>ตั้งรับ</button>
            <button className="btn-ghost" disabled={busy} onClick={() => selectActor('player')}>กลับมาคุมตัวเอง</button>
          </> : <>
            <div className="gc-tabs">
              {[['main', 'ต่อสู้'], ['scene', 'ผลัก / ใช้ฉาก'], ['magic', 'เวท / ของ']].map(([id, name]) =>
                <button key={id} aria-pressed={tab === id} onClick={() => {setTab(id); setProp('');}}>{name}</button>)}
            </div>
            {status && tab === 'main' && <div className="gc-hint">{status}</div>}
            {tab === 'main' && <>
              {!attacks.length && !!actions && !cannotAct && <div className="gc-hint">
                เป้าหมายอยู่นอกระยะอาวุธ
              </div>}
              {attacks.map(render)}
              {defend && render(defend)}
            </>}
            {tab === 'scene' && prop && <button className="btn-ghost btn-sm" onClick={() => setProp('')}>ดูตัวเลือกทั้งหมดในฉาก</button>}
            {tab === 'scene' && (sceneOptions.length ? sceneOptions.map(render) :
              <div>{prop ? 'ตอนนี้ไม่มีศัตรูในระยะของวัตถุนี้' : 'ไม่มีวัตถุหรือที่กำบังที่ใช้ได้ในระยะเดิน'}</div>)}
            {tab === 'magic' && <SpellRecipientPicker combat={combat} recipient={recipient} busy={busy} />}
            {tab === 'magic' && (magic.length + items.length ? [...magic, ...items].map(render) :
              <div>ยังไม่มีเวทหรือของที่ใช้ได้</div>)}
            <AskDM guide={guide} combat={combat} targetId={targetId} busy={busy} renderChoice={key => {
              const option = [...options, ...magic, ...items].find(o => o.key === key);
              return option && <>
                {tab !== 'magic' && magic.some(s => s.key === key && s.needsRecipient) &&
                  <SpellRecipientPicker combat={combat} recipient={recipient} busy={busy} />}
                {render(option)}
              </>;
            }} />
          </>}
          {guide.cues.length > 0 && <div className="gc-hint gc-mobile-cues">{guide.cues.join(' • ')}</div>}
          <div className="gc-row gc-end">
            <button className="gc-jump btn-ghost btn-sm" onClick={() => {
              setMapOpen(true); sceneStart.current?.scrollIntoView({block:'start'});
            }}>แผนที่ ↑</button>
            <span>{combat.allies.some(a => !a.downed && a.actions_remaining) ? 'สหายที่ยังไม่ได้สั่งจะเล่นเอง' : 'จบแล้วถึงตาศัตรู'}</span>
            <button className="btn-gold" onClick={onEnd} disabled={busy}>จบเทิร์น</button>
          </div>
        </div>
      </div>
      <label className="gc-hint"><input type="checkbox" checked={narrate} onChange={e => setNarrate(e.target.checked)} /> ให้ DM บรรยายเมื่อเริ่มแต่ละรอบ</label>
      {(combat.round_summary || combat.pending_actions_summary.length > 0) && <details>
        <summary>บันทึกการต่อสู้</summary>
        {combat.round_summary?.paragraph}
        {combat.pending_actions_summary.map((s,i) => <div key={i}>{s}</div>)}
      </details>}
    </section>
  );
}
