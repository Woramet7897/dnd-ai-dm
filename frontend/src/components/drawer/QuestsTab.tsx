import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { DrawerQuestDTO, DrawerQuestsDTO } from '../../api/client';
import { useGame } from '../../context/GameContext';

interface QuestsTabProps {
  quests: DrawerQuestsDTO;
  onNotice: (msg: string) => void;
}

function QuestCard({ q }: { q: DrawerQuestDTO }) {
  const isCompleted = q.status === 'completed';
  return (
    <div className={`quest-card ${isCompleted ? 'quest-card--completed' : ''}`}>
      <div className="quest-card__top">
        <span className="quest-card__title">{q.title}</span>
        <span className={`tag-pill ${isCompleted ? 'tag-pill--safe' : 'tag-pill--gold'}`}>
          {isCompleted ? 'สำเร็จ' : 'กำลังทำ'}
        </span>
      </div>
      <div className="quest-card__meta">
        <span>{q.category === 'main' ? 'ภารกิจหลัก' : 'ภารกิจรอง'}</span>
        {q.location_name && <span>· {q.location_name}</span>}
        {q.reward_text && <span>· รางวัล {q.reward_text}</span>}
      </div>
      {q.description && <div className="quest-card__desc">{q.description}</div>}
      {q.objectives.length > 0 && (
        <ul className="quest-objectives">
          {q.objectives.map((obj, idx) => (
            <li
              key={`${q.id}-obj-${idx}`}
              className={`quest-objectives__item ${obj.done ? 'quest-objectives__item--done' : ''}`}
            >
              <span>{obj.done ? '✓' : '○'}</span>
              <span>{obj.description}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

export function QuestsTab({ quests }: QuestsTabProps) {
  const navigate = useNavigate();
  const { closeDrawer } = useGame();
  const [showCompleted, setShowCompleted] = useState(false);

  if (quests.quests.length === 0) {
    return (
      <div className="drawer-section">
        <div className="drawer-empty">
          <div className="drawer-empty__title">ยังไม่มีภารกิจที่รับไว้</div>
          <div className="drawer-empty__sub">
            ไปรับภารกิจได้ที่กระดานภารกิจในโรงเตี๊ยม
          </div>
          {quests.can_visit_board && (
            <button
              type="button"
              className="btn-gold"
              onClick={() => {
                closeDrawer();
                navigate('/town?tab=board');
              }}
            >
              ไปที่กระดานภารกิจ
            </button>
          )}
        </div>
      </div>
    );
  }

  const activeQuests = quests.quests.filter((q) => q.status !== 'completed');
  const completedQuests = quests.quests.filter((q) => q.status === 'completed');

  return (
    <div className="drawer-section">
      {activeQuests.length === 0 ? (
        <div className="drawer-empty">
          <div className="drawer-empty__sub">ไม่มีภารกิจที่กำลังทำอยู่</div>
        </div>
      ) : (
        <div className="drawer-list">
          {activeQuests.map((q) => (
            <QuestCard key={q.id} q={q} />
          ))}
        </div>
      )}

      {completedQuests.length > 0 && (
        <div className="drawer-block">
          <button
            type="button"
            className="quest-completed-toggle"
            aria-expanded={showCompleted}
            onClick={() => setShowCompleted((v) => !v)}
          >
            <span>
              ภารกิจที่สำเร็จแล้ว ({completedQuests.length}) {showCompleted ? '▴' : '▾'}
            </span>
          </button>
          {showCompleted && (
            <div className="drawer-list">
              {completedQuests.map((q) => (
                <QuestCard key={q.id} q={q} />
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
