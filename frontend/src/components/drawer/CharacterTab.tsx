import { DrawerCharacterDTO } from '../../api/client';

const THAI_CHAR_RE = /[\u0E00-\u0E7F]/;

interface CharacterTabProps {
  character: DrawerCharacterDTO;
}

function modClass(mod: number): string {
  if (mod > 0) return 'mod-pos';
  if (mod < 0) return 'mod-neg';
  return 'mod-zero';
}

export function CharacterTab({ character }: CharacterTabProps) {
  const isThaiName = THAI_CHAR_RE.test(character.name);

  return (
    <div className="drawer-section">
      <div className="drawer-char-head">
        <h3 className={`drawer-char-head__name ${isThaiName ? '' : 'en-display'}`}>
          {character.name}
        </h3>
        <div className="drawer-char-head__meta">
          เลเวล {character.level} · {character.race_display} · {character.class_display}
        </div>
        {(character.subclass_name || character.fighting_style_name) && (
          <div className="drawer-char-head__sub">
            {[character.subclass_name, character.fighting_style_name].filter(Boolean).join(' · ')}
          </div>
        )}
      </div>

      <div className="drawer-ability-grid">
        {character.abilities.map((ab) => (
          <div
            key={ab.stat}
            className="drawer-ability-box hover-tip-wrap"
            tabIndex={0}
            title={ab.description_th ? `${ab.stat} · ${ab.label_th}: ${ab.description_th}` : ab.stat}
          >
            <span className="drawer-ability-box__stat">{ab.stat}</span>
            <span className="drawer-ability-box__score tabular-nums">{ab.score}</span>
            <span className={`drawer-ability-box__mod tabular-nums ${modClass(ab.modifier)}`}>
              {ab.modifier_text}
            </span>
            {ab.description_th && (
              <span className="hover-tip" role="tooltip">
                <strong className="hover-tip__title">
                  {ab.stat} · {ab.label_th}
                </strong>
                <span className="hover-tip__body">{ab.description_th}</span>
              </span>
            )}
          </div>
        ))}
      </div>

      <div className="drawer-kv-list">
        <div className="drawer-kv-row">
          <span className="drawer-kv-row__label">HP</span>
          <span className="drawer-kv-row__val tabular-nums">
            {character.hp_current} / {character.hp_max}
            {character.hp_temp > 0 ? ` (+${character.hp_temp} ชั่วคราว)` : ''}
          </span>
        </div>
        <div className="drawer-kv-row">
          <span className="drawer-kv-row__label">AC</span>
          <span className="drawer-kv-row__val tabular-nums">{character.ac}</span>
        </div>
        <div className="drawer-kv-row">
          <span className="drawer-kv-row__label">XP</span>
          <span className="drawer-kv-row__val tabular-nums">
            {character.xp_next
              ? `${character.xp_current} / ${character.xp_next}`
              : `${character.xp_current} · สูงสุด`}
          </span>
        </div>
        <div className="drawer-kv-row">
          <span className="drawer-kv-row__label">แรงบันดาลใจ</span>
          <span className="drawer-kv-row__val tabular-nums">
            {character.inspiration_current} / {character.inspiration_max}
          </span>
        </div>
        {(character.class_resources ?? []).map((res) => (
          <div key={res.id} className="drawer-kv-row" title={res.recharge_th || undefined}>
            <span className="drawer-kv-row__label">{res.label_th}</span>
            <span className="drawer-kv-row__val tabular-nums">
              {res.current} / {res.max}
              {res.recharge_th ? (
                <span style={{ color: 'var(--text-secondary)', fontSize: 11, fontWeight: 400 }}>
                  {' '}· {res.recharge_th}
                </span>
              ) : null}
            </span>
          </div>
        ))}
        <div className="drawer-kv-row">
          <span className="drawer-kv-row__label">ความเร็ว</span>
          <span className="drawer-kv-row__val tabular-nums">{character.speed} ft</span>
        </div>
        <div className="drawer-kv-row">
          <span className="drawer-kv-row__label">โบนัสความชำนาญ</span>
          <span className="drawer-kv-row__val tabular-nums">+{character.proficiency_bonus}</span>
        </div>
        <div className="drawer-kv-row">
          <span className="drawer-kv-row__label">ภูมิหลัง</span>
          <span className="drawer-kv-row__val">{character.background_name || '—'}</span>
        </div>
      </div>

      {character.proficient_skills.length > 0 && (
        <div className="drawer-block">
          <div className="drawer-block__label">ทักษะที่ชำนาญ</div>
          <div className="drawer-pill-list">
            {character.proficient_skills.map((sk) => (
              <span key={sk} className="tag-pill">
                {sk}
              </span>
            ))}
          </div>
        </div>
      )}

      {character.active_conditions.length > 0 && (
        <div className="drawer-block">
          <div className="drawer-block__label">สถานะปัจจุบัน</div>
          <div className="drawer-pill-list">
            {character.active_conditions.map((cond, idx) => (
              <span key={`${cond}-${idx}`} className="tag-pill tag-pill--gold">
                {cond}
              </span>
            ))}
          </div>
        </div>
      )}

      {(character.factions?.length ?? 0) > 0 && (
        <div className="drawer-block">
          <div className="drawer-block__label">ชื่อเสียงแต่ละฝ่าย</div>
          <div className="drawer-factions-list">
            {(character.factions ?? []).map((f) => (
              <div key={f.id} className="drawer-faction-row">
                <span className="drawer-faction-row__name">{f.name_th}</span>
                <span
                  className={`tag-pill tabular-nums ${
                    f.score >= 20 ? 'tag-pill--safe' : f.score <= -20 ? 'tag-pill--danger' : ''
                  }`}
                >
                  {f.score >= 0 ? `+${f.score}` : f.score} · {f.standing_th}
                </span>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
