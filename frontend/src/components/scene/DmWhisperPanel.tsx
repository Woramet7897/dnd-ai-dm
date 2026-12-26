import { useState } from 'react';
import { apiClient, AskDmHistoryItem } from '../../api/client';
import { ProseText } from '../shared/ProseText';

interface DmWhisperPanelProps {
  messages: AskDmHistoryItem[];
  onMessagesChange: (next: AskDmHistoryItem[]) => void;
  onClose: () => void;
}

const QUICK_HINTS = [
  'ขอ Hint ฉากนี้',
  'สรุปเบาะแสที่มี',
  'ควรใช้ทักษะหรือเวทอะไรดี?',
];

export function DmWhisperPanel({
  messages,
  onMessagesChange,
  onClose,
}: DmWhisperPanelProps) {
  const [input, setInput] = useState('');
  const [loading, setLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const sendQuestion = async (raw: string) => {
    const q = raw.trim();
    if (!q || loading) return;
    setErrorMsg(null);
    setInput('');
    const nextWithUser: AskDmHistoryItem[] = [...messages, { role: 'user', content: q }];
    onMessagesChange(nextWithUser);
    setLoading(true);
    try {
      const res = await apiClient.askDmOoc(q, messages.slice(-4));
      onMessagesChange([
        ...nextWithUser,
        { role: 'assistant', content: res.answer },
      ]);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'ถาม DM ไม่สำเร็จ');
    } finally {
      setLoading(false);
    }
  };

  return (
    <section className="whisper-panel" aria-label="ถาม DM นอกบท (OOC)">
      <div className="whisper-panel__header">
        <div className="whisper-panel__title-group">
          <span className="whisper-panel__badge">ถาม DM นอกบท (OOC)</span>
          <span className="whisper-panel__sub">ไม่กระทบเนื้อเรื่อง · ไม่ทอยเต๋า · ไม่แก้เซฟ</span>
        </div>
        <div className="whisper-panel__actions">
          {messages.length > 0 && (
            <button
              type="button"
              className="btn-ghost btn-sm"
              disabled={loading}
              onClick={() => {
                onMessagesChange([]);
                setErrorMsg(null);
              }}
            >
              ล้างประวัติ
            </button>
          )}
          <button type="button" className="btn-ghost btn-sm" onClick={onClose}>
            ปิด
          </button>
        </div>
      </div>

      <div className="whisper-panel__chips" aria-label="คำถามแนะนำ">
        {QUICK_HINTS.map((hint) => (
          <button
            key={hint}
            type="button"
            className="whisper-chip"
            disabled={loading}
            onClick={() => void sendQuestion(hint)}
          >
            {hint}
          </button>
        ))}
      </div>

      {messages.length > 0 && (
        <div className="whisper-panel__log" role="log" aria-live="polite">
          {messages.map((m, idx) => (
            <div
              key={idx}
              className={`whisper-msg ${m.role === 'user' ? 'whisper-msg--user' : 'whisper-msg--dm'}`}
            >
              <div className="whisper-msg__role">
                {m.role === 'user' ? 'คำถามของคุณ' : 'ผู้บรรยาย (OOC)'}
              </div>
              <div className="whisper-msg__body th-prose">
                <ProseText text={m.content} />
              </div>
            </div>
          ))}
          {loading && (
            <div className="whisper-msg whisper-msg--dm whisper-msg--loading">
              กำลังปรึกษาผู้บรรยาย...
            </div>
          )}
        </div>
      )}

      {messages.length === 0 && loading && (
        <div className="whisper-panel__loading">กำลังปรึกษาผู้บรรยาย...</div>
      )}

      {errorMsg && (
        <div className="stream-banner stream-banner--err whisper-panel__err" role="alert">
          <span>{errorMsg}</span>
        </div>
      )}

      <form
        className="whisper-panel__form"
        onSubmit={(ev) => {
          ev.preventDefault();
          void sendQuestion(input);
        }}
      >
        <input
          type="text"
          className="whisper-panel__input"
          placeholder="สงสัยอะไรเกี่ยวกับฉาก กติกา หรือขอ hint ถามได้เลย..."
          value={input}
          disabled={loading}
          onChange={(e) => setInput(e.target.value)}
        />
        <button
          type="submit"
          className="whisper-send-btn"
          disabled={loading || !input.trim()}
        >
          ถาม DM
        </button>
      </form>
    </section>
  );
}
