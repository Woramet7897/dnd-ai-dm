import { useState } from 'react';
import { apiClient, DrawerPartyDTO, PartyStoryAction, SceneStateDTO } from '../../api/client';
import { ConfirmDialog } from '../shared/ConfirmDialog';

interface PartyTabProps {
  party: DrawerPartyDTO;
  onTalk: (npcId: string) => void;
  onStateUpdated: (next: SceneStateDTO, message?: string) => void;
  onNotice: (message: string) => void;
}

export function PartyTab({ party, onTalk, onStateUpdated, onNotice }: PartyTabProps) {
  const [confirmId, setConfirmId] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [selectedGear, setSelectedGear] = useState<Record<string, string>>({});

  const giveableGear = party.giveable_gear ?? [];
  const confirmTarget = party.companions.find((c) => c.id === confirmId) ?? null;

  const chooseStory = async (id: string, action: PartyStoryAction) => {
    setBusyId(id);
    try {
      const res = await apiClient.choosePartyStory(id, action);
      onStateUpdated(res.state, res.message);
    } catch (err) {
      onNotice(err instanceof Error ? err.message : 'ยังเลือกไม่ได้ในขณะนี้');
    } finally {
      setBusyId(null);
    }
  };

  const handleEquip = async (compId: string) => {
    const itemId = selectedGear[compId] || giveableGear[0]?.item_id;
    if (!itemId) return;
    setBusyId(compId);
    try {
      const res = await apiClient.equipCompanionItem(compId, itemId);
      setSelectedGear((prev) => ({ ...prev, [compId]: '' }));
      onStateUpdated(res.state, res.message);
    } catch (err) {
      onNotice(err instanceof Error ? err.message : 'มอบอุปกรณ์ให้สหายไม่สำเร็จ');
    } finally {
      setBusyId(null);
    }
  };

  const handleUnequip = async (compId: string, slot: string) => {
    setBusyId(compId);
    try {
      const res = await apiClient.unequipCompanionItem(compId, slot);
      onStateUpdated(res.state, res.message);
    } catch (err) {
      onNotice(err instanceof Error ? err.message : 'ถอดอุปกรณ์จากสหายไม่สำเร็จ');
    } finally {
      setBusyId(null);
    }
  };

  const handleDismiss = async (npcId: string) => {
    setBusyId(npcId);
    try {
      const res = await apiClient.dismissPartyCompanion(npcId);
      setConfirmId(null);
      onStateUpdated(res.state, res.message);
    } catch (err) {
      onNotice(err instanceof Error ? err.message : 'ปลดสหายออกจากปาร์ตี้ไม่สำเร็จ');
    } finally {
      setBusyId(null);
    }
  };

  return (
    <div className="drawer-section">
      <div className="drawer-party-head">
        <span className="drawer-block__label">
          สหายร่วมทาง ({party.companions.length}/{party.max_companions})
        </span>
      </div>

      {party.companions.length === 0 ? (
        <div className="drawer-empty">
          ยังไม่มีสหายร่วมทางในปาร์ตี้ — พูดคุยและชวน NPC เข้าปาร์ตี้ได้จากหน้าตัวละคร NPC
        </div>
      ) : (
        <div className="party-list">
          {party.companions.map((comp) => {
            const hpPct = Math.max(
              0,
              Math.min(100, Math.round((comp.hp_current / Math.max(1, comp.hp_max)) * 100)),
            );
            return (
              <div key={comp.id} className="party-card">
                <div className="party-card__head">
                  <div>
                    <div className="party-card__name">{comp.name}</div>
                    {comp.role && <div className="party-card__role">{comp.role}</div>}
                    <div className="party-card__class">
                      {comp.class_name} · เลเวล {comp.level}
                      {(comp.extra_attacks ?? 1) > 1 ? ` · โจมตี ${comp.extra_attacks} ครั้ง/รอบ` : ''}
                    </div>
                  </div>
                  <div className="party-card__stats tabular-nums">
                    <span className="tag-pill">AC {comp.ac}</span>
                  </div>
                </div>

                {Object.keys(comp.stats || {}).length > 0 && (
                  <div className="party-abilities tabular-nums">
                    {['STR', 'DEX', 'CON', 'INT', 'WIS', 'CHA'].map((k) => {
                      const v = comp.stats[k];
                      if (v === undefined) return null;
                      const mod = Math.floor((v - 10) / 2);
                      return (
                        <div key={k} className="party-abilities__cell" title={`${k} ${v}`}>
                          <span className="party-abilities__k">{k}</span>
                          <span className="party-abilities__v">{v}</span>
                          <span className="party-abilities__m">{mod >= 0 ? `+${mod}` : mod}</span>
                        </div>
                      );
                    })}
                  </div>
                )}

                {(comp.attacks || []).length > 0 && (
                  <div className="party-attacks">
                    {comp.attacks.map((a) => (
                      <div key={a.name} className="party-attacks__row tabular-nums">
                        <span>{a.name}</span>
                        <span>
                          {a.attack_bonus >= 0 ? `+${a.attack_bonus}` : a.attack_bonus} · {a.damage} {a.damage_type}
                        </span>
                      </div>
                    ))}
                  </div>
                )}

                <div className="party-meter-row">
                  <span className="party-meter-row__label">HP</span>
                  <div className="party-meter-track">
                    <div
                      className="party-meter-fill party-meter-fill--hp"
                      style={{ width: `${hpPct}%` }}
                    />
                  </div>
                  <span className="party-meter-row__val tabular-nums">
                    {comp.hp_current}/{comp.hp_max}
                  </span>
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

                {comp.story && <section className="party-journey">
                  <div className="party-journey__top">
                    <strong>{comp.story.stage === 'locked' ? 'เรื่องส่วนตัว' : comp.story.title}</strong>
                    <span>{comp.story.temperament} · {({ companions: 'เพื่อนร่วมทาง', friendship: 'เพื่อนสนิท', romance: 'คนรัก' })[comp.story.relationship]}</span>
                  </div>
                  <p>{comp.story.text}</p>
                  {comp.story.stage === 'offer' && <button type="button" className="btn-gold btn-sm"
                    disabled={!!busyId || comp.hp_current <= 0 || !comp.can_dismiss}
                    onClick={() => void chooseStory(comp.id, 'accept')}>รับคำชวน</button>}
                  {comp.story.stage === 'camp' && <small>เปิดเมนูพัก แล้วเลือกคุยรอบกองไฟ</small>}
                  {comp.story.stage === 'done' && <div className="party-journey__actions">
                    {comp.story.relationship !== 'friendship' && <button type="button" className="btn-ghost btn-sm"
                      disabled={!!busyId || comp.hp_current <= 0 || !comp.can_dismiss}
                      onClick={() => void chooseStory(comp.id, 'friendship')}>
                      {comp.story.relationship === 'romance' ? 'กลับมาเป็นเพื่อนสนิท' : 'เป็นเพื่อนสนิท'}</button>}
                    {comp.story.relationship !== 'romance' && (comp.story.can_romance ?
                      <button type="button" className="btn-ghost btn-sm" disabled={!!busyId || comp.hp_current <= 0 || !comp.can_dismiss}
                        onClick={() => void chooseStory(comp.id, 'romance')}>ตกลงคบหา</button> :
                      <small>คบหาได้เมื่อสนิท 90</small>)}
                  </div>}
                </section>}

                {!!comp.memories?.length && <details className="party-card__persona th-prose">
                  <summary>เรื่องที่ยังจำได้ ({comp.memories.length})</summary>
                  {comp.memories.map(m => <p key={m}>“{m}”</p>)}
                </details>}
                {comp.persona_seed && (
                  <p className="party-card__persona th-prose">{comp.persona_seed}</p>
                )}

                {comp.secret ? (
                  <div className="party-perk-box">
                    <div className="party-perk-box__title">ความลับที่ปลดล็อกแล้ว</div>
                    <div className="party-perk-box__desc">{comp.secret}</div>
                  </div>
                ) : (
                  <div className="party-card__persona">
                    ความลับ: ยังไม่ปลดล็อก (ต้องสนิท {comp.secret_unlock_approval}+)
                  </div>
                )}

                {comp.bond_perk && (
                  <div className="party-perk-box">
                    <div className="party-perk-box__title">{comp.bond_perk.name}</div>
                    <div className="party-perk-box__desc">{comp.bond_perk.description}</div>
                  </div>
                )}

                {(comp.equipped_items?.length ?? 0) > 0 && (
                  <div className="party-gear-list">
                    {(comp.equipped_items ?? []).map((eq) => (
                      <div key={eq.slot} className="party-gear-chip">
                        <span>
                          <strong>{eq.slot_label_th}:</strong> {eq.item_name}
                        </span>
                        <button
                          type="button"
                          className="link-btn"
                          disabled={!comp.can_dismiss || busyId === comp.id}
                          onClick={() => void handleUnequip(comp.id, eq.slot)}
                        >
                          ถอด
                        </button>
                      </div>
                    ))}
                  </div>
                )}

                {giveableGear.length > 0 && (
                  <div className="party-gear-give">
                    <select
                      className="party-gear-select"
                      aria-label={`เลือกอุปกรณ์ให้ ${comp.name}`}
                      value={selectedGear[comp.id] || giveableGear[0]?.item_id || ''}
                      disabled={!comp.can_dismiss || busyId === comp.id}
                      onChange={(e) =>
                        setSelectedGear((prev) => ({ ...prev, [comp.id]: e.target.value }))
                      }
                    >
                      {giveableGear.map((g) => (
                        <option key={g.item_id} value={g.item_id}>
                          {g.name} ({g.slot_label_th}) x{g.quantity}
                        </option>
                      ))}
                    </select>
                    <button
                      type="button"
                      className="btn-ghost btn-sm"
                      disabled={!comp.can_dismiss || busyId === comp.id}
                      onClick={() => void handleEquip(comp.id)}
                    >
                      ให้ใส่
                    </button>
                  </div>
                )}

                <div className="party-card__actions">
                  <button
                    type="button"
                    className="btn-gold btn-sm"
                    onClick={() => onTalk(comp.id)}
                  >
                    คุย
                  </button>
                  <button
                    type="button"
                    className="btn-ghost btn-sm"
                    disabled={!comp.can_dismiss || busyId === comp.id}
                    aria-disabled={!comp.can_dismiss || busyId === comp.id}
                    title={comp.dismiss_disabled_reason || 'ปลดสหายออกจากปาร์ตี้'}
                    onClick={() => setConfirmId(comp.id)}
                  >
                    {busyId === comp.id ? 'กำลังปลด...' : 'ปลดออกจากตี้'}
                  </button>
                </div>
              </div>
            );
          })}
        </div>
      )}

      <ConfirmDialog
        open={Boolean(confirmTarget)}
        title="ปลดสหายออกจากปาร์ตี้?"
        description={
          confirmTarget
            ? `ต้องการปลด ${confirmTarget.name} ออกจากปาร์ตี้หรือไม่? สามารถชวนกลับมาใหม่ได้ภายหลัง`
            : ''
        }
        confirmLabel="ปลดออกจากตี้"
        cancelLabel="ยกเลิก"
        confirmVariant="danger"
        busy={Boolean(confirmTarget && busyId === confirmTarget.id)}
        onCancel={() => setConfirmId(null)}
        onConfirm={() => {
          if (confirmTarget) {
            void handleDismiss(confirmTarget.id);
          }
        }}
      />
    </div>
  );
}
