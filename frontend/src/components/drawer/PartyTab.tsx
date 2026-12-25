import { useState } from 'react';
import { apiClient, DrawerPartyDTO, SceneStateDTO } from '../../api/client';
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

  const confirmTarget = party.companions.find((c) => c.id === confirmId) ?? null;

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
                  </div>
                  <div className="party-card__stats tabular-nums">
                    <span className="tag-pill">AC {comp.ac}</span>
                  </div>
                </div>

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

                {comp.persona_seed && (
                  <p className="party-card__persona th-prose">{comp.persona_seed}</p>
                )}

                {comp.bond_perk && (
                  <div className="party-perk-box">
                    <div className="party-perk-box__title">{comp.bond_perk.name}</div>
                    <div className="party-perk-box__desc">{comp.bond_perk.description}</div>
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
