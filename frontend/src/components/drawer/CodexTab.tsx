import { useState } from 'react';
import { apiClient, DrawerCodexDTO, SceneStateDTO } from '../../api/client';

interface CodexTabProps {
  codex: DrawerCodexDTO;
  onStateUpdated: (next: SceneStateDTO, message?: string) => void;
  onNotice: (message: string) => void;
  onTalkNpc: (npcId: string) => void;
}

export function CodexTab({ codex, onStateUpdated, onNotice, onTalkNpc }: CodexTabProps) {
  const [busy, setBusy] = useState(false);

  const handleSummarize = async () => {
    setBusy(true);
    try {
      const res = await apiClient.summarizeChronicleNow();
      onStateUpdated(res.state, res.message);
    } catch (err) {
      onNotice(err instanceof Error ? err.message : 'สรุปเนื้อเรื่องไม่สำเร็จ');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="drawer-section codex-section">
      <div className="codex-head">
        <div>
          <span className="drawer-block__label">บันทึกแคมเปญ ({codex.total_turns} เทิร์น)</span>
          <div className="codex-sub">
            {codex.unsummarized_turns > 0
              ? `มี ${codex.unsummarized_turns} เทิร์นที่ยังไม่สรุป`
              : 'สรุปเนื้อเรื่องเป็นปัจจุบันแล้ว'}
          </div>
        </div>
        <button
          type="button"
          className="btn-gold btn-sm"
          disabled={busy || codex.unsummarized_turns <= 0}
          onClick={() => void handleSummarize()}
        >
          {busy ? 'กำลังสรุป...' : 'สรุปเนื้อเรื่องตอนนี้'}
        </button>
      </div>

      <div className="codex-block">
        <div className="drawer-block__label">สรุปเหตุการณ์หลัก</div>
        {codex.grand_summary && (
          <div className="codex-card codex-card--grand">
            <div className="codex-card__title">สรุประยะยาว</div>
            <p className="codex-card__body th-prose">{codex.grand_summary}</p>
          </div>
        )}
        {codex.archived_facts.length > 0 && <details className="world-details">
          <summary>ข้อเท็จจริงจากบทเก่า ({codex.archived_facts.length})</summary>
          <ul>{codex.archived_facts.map((fact, i) => <li key={i}>{fact}</li>)}</ul>
        </details>}
        {codex.chapters.length === 0 && !codex.grand_summary ? (
          <div className="drawer-empty">
            ยังไม่มีบันทึกที่สรุปแล้ว — ระบบจะสรุปให้อัตโนมัติทุก 8 เทิร์น หรือกดปุ่มด้านบนได้ทันที
          </div>
        ) : (
          codex.chapters.map((ch) => (
            <div key={ch.id} className="codex-card">
              <div className="codex-card__title tabular-nums">
                เทิร์น {ch.turn_start}–{ch.turn_end}
              </div>
              <p className="codex-card__body th-prose">{ch.summary}</p>
              {ch.key_facts.length > 0 && (
                <div className="codex-facts">
                  {ch.key_facts.map((fact, idx) => (
                    <span key={idx} className="tag-pill codex-fact-pill">
                      {fact}
                    </span>
                  ))}
                </div>
              )}
            </div>
          ))
        )}
      </div>

      {codex.world_clues.length > 0 && (
        <div className="codex-block">
          <div className="drawer-block__label">เบาะแสและเหตุการณ์โลก</div>
          {codex.world_clues.map((clue) => (
            <div key={`${clue.source}-${clue.id}`} className="codex-card">
              <div className="codex-card__title">{clue.title}</div>
              <p className="codex-card__body th-prose">{clue.text}</p>
            </div>
          ))}
        </div>
      )}

      <div className="codex-block">
        <div className="drawer-block__label">บุคคลที่พบเจอ ({codex.known_npcs.length})</div>
        {codex.known_npcs.length === 0 ? (
          <div className="drawer-empty">ยังไม่มีประวัติบุคคลที่พบเจอ</div>
        ) : (
          codex.known_npcs.map((npc) => (
            <div key={npc.id} className="codex-npc-card">
              <div className="codex-npc-card__head">
                <div>
                  <button type="button" className="link-btn codex-npc-card__name" onClick={() => onTalkNpc(npc.id)}>
                    {npc.name}
                  </button>
                  {npc.role && <div className="codex-npc-card__role">{npc.role}</div>}
                </div>
                <span className={`tag-pill ${npc.is_companion ? 'tag-pill--gold' : ''}`}>
                  {npc.is_companion ? 'สหาย' : `ท่าที ${npc.attitude >= 0 ? `+${npc.attitude}` : npc.attitude}`}
                </span>
              </div>
              {npc.secret_unlocked && npc.secret && (
                <div className="party-perk-box__desc codex-npc-card__secret">
                  ความลับ: {npc.secret}
                </div>
              )}
            </div>
          ))
        )}
      </div>
    </div>
  );
}
