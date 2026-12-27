import { useCallback, useEffect, useMemo, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  apiClient,
  CharacterPreviewResponse,
  ClassOptionDTO,
  CreationCatalogResponse,
  RaceOptionDTO,
} from '../api/client';
import { CurrencyBadge } from '../components/shared/CurrencyBadge';
import { useGame } from '../context/GameContext';

const STEP_LABELS = ['ตัวตน', 'สายอาชีพ', 'ค่าพลัง', 'ทักษะ & เวท', 'สรุป'] as const;
const OPENING_SCENARIO_PRESETS = [
  {
    label: 'คาราวานถูกซุ่มโจมตี (ร่วมตี้ผู้รอดชีวิต)',
    text: 'ฉันเดินทางมากับกองคาราวานสินค้าแล้วถูกกลุ่มโจรซุ่มโจมตีกลางป่า เหลือรอดเพียงฉันกับหญิงสาวนักรบคนหนึ่ง พวกเราจึงตกลงร่วมปาร์ตี้และออกเดินทางไปด้วยกันเพื่อเอาตัวรอดและสืบหาตัวการ',
  },
  {
    label: 'หนีคำสาปซากโบราณสถาน',
    text: 'ฉันรับจ้างสำรวจซากวิหารโบราณแต่เกิดเหตุคำสาปจนคณะแตกกระเจิง เหลือรอดเพียงฉันกับจอมเวทลึกลับที่ช่วยชีวิตไว้และตกลงร่วมเดินทางต่อด้วยกัน',
  },
  {
    label: 'จดหมายลับคืนฝนตก',
    text: 'ฉันเพิ่งเดินทางมาถึงหมู่บ้านริเวอร์ไซด์ในคืนฝนตกหนัก พร้อมจดหมายลับที่คนแปลกหน้าฝากไว้ก่อนสิ้นใจ',
  },
] as const;
const STAT_ORDER = ['STR', 'DEX', 'CON', 'INT', 'WIS', 'CHA'] as const;
const DEFAULT_STATS: Record<string, number> = {
  STR: 8,
  DEX: 8,
  CON: 8,
  INT: 8,
  WIS: 8,
  CHA: 8,
};

function computeRecommendedStats(
  cls: ClassOptionDTO,
  race: RaceOptionDTO | undefined,
): Record<string, number> {
  const prio = cls.recommended_priority.length === 6 ? cls.recommended_priority : [...STAT_ORDER];
  const values = [15, 14, 13, 12, 10, 8];
  const base: Record<string, number> = { ...DEFAULT_STATS };
  prio.forEach((stat, idx) => {
    base[stat] = values[idx] ?? 8;
  });
  const bonuses = race?.stat_bonuses ?? {};
  const s1 = prio[0];
  const s2 = prio[1];
  if (s1 && s2 && bonuses[s1] === 2 && bonuses[s2] === 1) {
    base[s1] = 14;
    base[s2] = 15;
  }
  return base;
}

function modColorClass(mod: number): string {
  if (mod > 0) return 'mod-pos';
  if (mod < 0) return 'mod-neg';
  return 'mod-zero';
}

export function CharacterCreatePage() {
  const navigate = useNavigate();
  const { setSession, setSceneState } = useGame();

  const [catalog, setCatalog] = useState<CreationCatalogResponse | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);

  const [step, setStep] = useState<number>(1);
  const [name, setName] = useState<string>('');
  const [raceId, setRaceId] = useState<string>('');
  const [backgroundId, setBackgroundId] = useState<string>('');
  const [classId, setClassId] = useState<string>('');
  const [subclassId, setSubclassId] = useState<string>('');
  const [fightingStyleId, setFightingStyleId] = useState<string>('');
  const [baseStats, setBaseStats] = useState<Record<string, number>>({ ...DEFAULT_STATS });
  const [chosenSkills, setChosenSkills] = useState<string[]>([]);
  const [chosenCantrips, setChosenCantrips] = useState<string[]>([]);
  const [campaignTone, setCampaignTone] = useState<string>('classic');
  const [openingScenario, setOpeningScenario] = useState<string>('');

  const [preview, setPreview] = useState<CharacterPreviewResponse | null>(null);
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState<boolean>(false);

  useEffect(() => {
    let alive = true;
    apiClient
      .getCreationCatalog()
      .then((res) => {
        if (!alive) return;
        setCatalog(res);
      })
      .catch((err) => {
        if (!alive) return;
        setLoadError(err instanceof Error ? err.message : 'ไม่สามารถโหลดข้อมูลสร้างตัวละครได้');
      });
    return () => {
      alive = false;
    };
  }, []);

  const selectedRace = useMemo(
    () => catalog?.races.find((r) => r.id === raceId),
    [catalog, raceId],
  );
  const selectedBackground = useMemo(
    () => catalog?.backgrounds.find((b) => b.id === backgroundId),
    [catalog, backgroundId],
  );
  const selectedClass = useMemo(
    () => catalog?.classes.find((c) => c.id === classId),
    [catalog, classId],
  );

  // Sync preview from backend Python rules (no math duplicated in JS)
  const refreshPreview = useCallback(async () => {
    if (!catalog) return;
    try {
      const res = await apiClient.previewCharacter({
        name,
        race_id: raceId || null,
        class_id: step >= 2 && classId ? classId : null,
        background_id: backgroundId || null,
        subclass_id: subclassId || null,
        fighting_style_id: fightingStyleId || null,
        base_stats: baseStats,
        chosen_skills: step >= 2 && classId ? chosenSkills : null,
        chosen_cantrips: step >= 2 && classId ? chosenCantrips : null,
      });
      setPreview(res);
    } catch {
      // Keep last valid preview if transient
    }
  }, [catalog, name, raceId, classId, backgroundId, subclassId, fightingStyleId, baseStats, chosenSkills, chosenCantrips, step]);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      void refreshPreview();
    }, 60);
    return () => window.clearTimeout(timer);
  }, [refreshPreview]);

  const handleSelectClass = (cls: ClassOptionDTO) => {
    setClassId(cls.id);
    setSubclassId(cls.default_subclass ?? cls.subclasses[0]?.id ?? '');
    setFightingStyleId(cls.default_fighting_style ?? cls.fighting_styles[0]?.id ?? '');
    setChosenCantrips(cls.default_cantrips);

    // Pre-fill non-overlapping default class skills
    const bgSkills = new Set(
      (selectedBackground?.skill_proficiencies ?? []).map((s) => s.toLowerCase()),
    );
    const pool =
      cls.proficient_skills_options[0] === 'Any'
        ? [
            'Acrobatics', 'Animal Handling', 'Arcana', 'Athletics',
            'Deception', 'History', 'Insight', 'Intimidation',
            'Investigation', 'Medicine', 'Nature', 'Perception',
            'Performance', 'Persuasion', 'Religion', 'Sleight of Hand',
            'Stealth', 'Survival',
          ]
        : cls.proficient_skills_options;
    const defaults = pool.filter((s) => !bgSkills.has(s.toLowerCase())).slice(0, cls.proficient_skills_choose);
    setChosenSkills(defaults);
    setBaseStats(computeRecommendedStats(cls, selectedRace));
    setSubmitError(null);
  };

  const handleSelectBackground = (bgId: string) => {
    setBackgroundId(bgId);
    const bg = catalog?.backgrounds.find((b) => b.id === bgId);
    const lockedSet = new Set((bg?.skill_proficiencies ?? []).map((s) => s.toLowerCase()));
    setChosenSkills((prev) => prev.filter((s) => !lockedSet.has(s.toLowerCase())));
    setSubmitError(null);
  };

  const handleStatDelta = (stat: string, delta: number) => {
    setBaseStats((prev) => {
      const cur = prev[stat] ?? 8;
      const next = Math.max(8, Math.min(15, cur + delta));
      if (next === cur) return prev;
      return { ...prev, [stat]: next };
    });
  };

  const handleToggleSkill = (skill: string, locked: boolean, maxCount: number) => {
    if (locked) return;
    setChosenSkills((prev) => {
      if (prev.includes(skill)) {
        return prev.filter((s) => s !== skill);
      }
      if (prev.length >= maxCount) {
        return prev;
      }
      return [...prev, skill];
    });
  };

  const handleToggleCantrip = (spellId: string, maxCount: number) => {
    setChosenCantrips((prev) => {
      if (prev.includes(spellId)) {
        return prev.filter((id) => id !== spellId);
      }
      if (prev.length >= maxCount) {
        return prev;
      }
      return [...prev, spellId];
    });
  };

  // Step gating with explicit Thai disabled reasons
  const stepBlockReason = useMemo((): string | null => {
    if (step === 1) {
      if (!name.trim()) return 'กรุณากรอกชื่อตัวละคร';
      if (!raceId) return 'กรุณาเลือกเผ่า';
      if (!backgroundId) return 'กรุณาเลือกภูมิหลัง';
      return null;
    }
    if (step === 2) {
      if (!classId) return 'กรุณาเลือกสายอาชีพ';
      return null;
    }
    if (step === 3) {
      if (!preview) return 'กำลังคำนวณค่าพลัง...';
      if (!preview.point_buy_valid) return preview.point_buy_error ?? 'ค่าพลัง Point-Buy ไม่ถูกต้อง';
      if (preview.point_buy_remaining > 0) {
        return `ยังเหลือแต้มอีก ${preview.point_buy_remaining} แต้ม (ต้องใช้ครบ 27 / 27)`;
      }
      return null;
    }
    if (step === 4) {
      if (!preview?.skill_options) return 'กรุณาเลือกสายอาชีพก่อน';
      if (chosenSkills.length !== preview.skill_options.choose_count) {
        return `เลือกทักษะประจำคลาสให้ครบ ${chosenSkills.length} / ${preview.skill_options.choose_count}`;
      }
      if (!preview.skills_valid) return preview.skills_error ?? 'ทักษะที่เลือกไม่ถูกต้อง';
      if (preview.spell_options?.has_spells && preview.spell_options.cantrip_choose_count > 0) {
        if (chosenCantrips.length !== preview.spell_options.cantrip_choose_count) {
          return `เลือก Cantrip ให้ครบ ${chosenCantrips.length} / ${preview.spell_options.cantrip_choose_count}`;
        }
        if (!preview.cantrips_valid) return preview.cantrips_error ?? 'Cantrip ที่เลือกไม่ถูกต้อง';
      }
      return null;
    }
    return null;
  }, [step, name, raceId, backgroundId, classId, preview, chosenSkills, chosenCantrips]);

  const handleCreate = async () => {
    if (!selectedClass) return;
    setSubmitting(true);
    setSubmitError(null);
    try {
      const sessionData = await apiClient.createCharacter({
        name: name.trim(),
        race_id: raceId,
        class_id: classId,
        background_id: backgroundId,
        subclass_id: subclassId || null,
        fighting_style_id: selectedClass.fighting_styles.length > 0 ? fightingStyleId || null : null,
        base_stats: baseStats,
        chosen_skills: chosenSkills,
        chosen_cantrips: preview?.spell_options?.has_spells ? chosenCantrips : [],
        campaign_tone: campaignTone,
        opening_scenario: openingScenario.trim() || null,
      });
      setSceneState(null);
      setSession(sessionData);
      navigate('/scene');
    } catch (err) {
      setSubmitError(err instanceof Error ? err.message : 'สร้างตัวละครไม่สำเร็จ');
    } finally {
      setSubmitting(false);
    }
  };

  if (loadError) {
    return (
      <div className="create-page">
        <div className="create-topbar">
          <span className="en-crest create-topbar__brand">D&amp;D 5E AI DM</span>
          <button type="button" className="btn-ghost" onClick={() => navigate('/start')}>
            ← กลับหน้าเปิดเกม
          </button>
        </div>
        <div className="create-container">
          <div className="info-banner" role="alert">
            <span>{loadError}</span>
          </div>
        </div>
      </div>
    );
  }

  if (!catalog) {
    return (
      <div className="create-page">
        <div className="create-topbar">
          <span className="en-crest create-topbar__brand">D&amp;D 5E AI DM</span>
        </div>
        <div className="create-container">
          <div style={{ color: 'var(--text-muted)' }}>กำลังโหลดข้อมูลการสร้างตัวละคร...</div>
        </div>
      </div>
    );
  }

  const showClassInSummary = step >= 2 && Boolean(preview?.has_class);
  const pbSpent = preview?.point_buy_spent ?? 0;
  const pbRemaining = preview?.point_buy_remaining ?? 27;
  const skillMeta = preview?.skill_options ?? null;
  const spellMeta = preview?.spell_options ?? null;

  return (
    <div className="create-page">
      <header className="create-topbar">
        <span className="en-crest create-topbar__brand">D&amp;D 5E AI DM</span>
        <button type="button" className="btn-ghost" onClick={() => navigate('/start')}>
          ← กลับหน้าเปิดเกม
        </button>
      </header>

      <div className="create-container">
        <nav className="create-stepper" aria-label="ขั้นตอนการสร้างตัวละคร">
          {STEP_LABELS.map((label, idx) => {
            const num = idx + 1;
            const isCurrent = step === num;
            const isDone = step > num;
            return (
              <button
                key={label}
                type="button"
                className={`stepper-item ${isCurrent ? 'stepper-item--current' : ''} ${isDone ? 'stepper-item--done' : ''}`}
                disabled={num > step}
                aria-current={isCurrent ? 'step' : undefined}
                onClick={() => {
                  if (num <= step) setStep(num);
                }}
              >
                <span className="stepper-item__num">{isDone ? '✓' : num}</span>
                <span className="stepper-item__label">{label}</span>
              </button>
            );
          })}
        </nav>

        {submitError && (
          <div className="info-banner" role="status">
            <span>{submitError}</span>
            <button
              type="button"
              className="btn-ghost"
              onClick={() => setSubmitError(null)}
            >
              ปิด
            </button>
          </div>
        )}

        <div className="create-layout">
          <section className="create-main">
            {/* ── Step 1: Identity ─────────────────────────────────────── */}
            {step === 1 && (
              <div className="create-card">
                <h1 className="create-card__title">1. ตัวตนของนักผจญภัย</h1>
                <p className="create-card__sub">ตั้งชื่อ เลือกเผ่า และเลือกภูมิหลังเริ่มต้นของคุณ</p>

                <div className="form-field">
                  <label htmlFor="char-name-input" className="form-field__label">
                    ชื่อตัวละคร
                  </label>
                  <input
                    id="char-name-input"
                    type="text"
                    className="form-input"
                    maxLength={80}
                    placeholder="เช่น Valeros หรือ อาริน"
                    value={name}
                    onChange={(e) => setName(e.target.value)}
                  />
                </div>

                <div className="create-section-block">
                  <div className="create-section-label">เลือกเผ่า (7 เผ่า)</div>
                  <div className="choice-grid choice-grid--races">
                    {catalog.races.map((r) => {
                      const active = raceId === r.id;
                      const bonuses = Object.entries(r.stat_bonuses)
                        .map(([k, v]) => `${k} +${v}`)
                        .join(' · ');
                      return (
                        <button
                          key={r.id}
                          type="button"
                          className={`select-card ${active ? 'select-card--active' : ''}`}
                          onClick={() => setRaceId(r.id)}
                        >
                          <div className="select-card__top">
                            <span className="select-card__title">{r.display_label}</span>
                            <span className="tag-pill">{r.speed} ft</span>
                          </div>
                          <div className="select-card__meta">{bonuses}</div>
                          <div className="select-card__desc">{r.trait}: {r.trait_description}</div>
                        </button>
                      );
                    })}
                  </div>
                </div>

                <div className="create-section-block">
                  <div className="create-section-label">เลือกภูมิหลัง (7 ภูมิหลัง)</div>
                  <div className="choice-grid choice-grid--bgs">
                    {catalog.backgrounds.map((bg) => {
                      const active = backgroundId === bg.id;
                      return (
                        <button
                          key={bg.id}
                          type="button"
                          className={`select-card ${active ? 'select-card--active' : ''}`}
                          onClick={() => handleSelectBackground(bg.id)}
                        >
                          <div className="select-card__top">
                            <span className="select-card__title">{bg.name}</span>
                            <CurrencyBadge currency={bg.starting_currency} showAll compact />
                          </div>
                          <div className="select-card__meta">
                            ทักษะ: {bg.skill_proficiencies.join(', ')}
                          </div>
                          <div className="select-card__desc">{bg.equipment_note}</div>
                        </button>
                      );
                    })}
                  </div>
                </div>
              </div>
            )}

            {/* ── Step 2: Class / Subclass / Fighting Style ────────────── */}
            {step === 2 && (
              <div className="create-card">
                <h1 className="create-card__title">2. สายอาชีพ (Class)</h1>
                <p className="create-card__sub">เลือกสายอาชีพหลัก สายย่อย และรูปแบบการต่อสู้ (เฉพาะคลาสที่มี)</p>

                <div className="choice-grid choice-grid--classes">
                  {catalog.classes.map((cls) => {
                    const active = classId === cls.id;
                    return (
                      <button
                        key={cls.id}
                        type="button"
                        className={`select-card ${active ? 'select-card--active' : ''}`}
                        onClick={() => handleSelectClass(cls)}
                      >
                        <div className="select-card__top">
                          <span className="select-card__title">{cls.display_label}</span>
                          <span className="tag-pill">d{cls.hit_die}</span>
                        </div>
                        <div className="select-card__meta">
                          ค่าหลัก: {cls.primary_stat} · {cls.spellcasting ? 'มีเวทมนตร์' : 'สายกายภาพ'}
                        </div>
                      </button>
                    );
                  })}
                </div>

                {selectedClass && (
                  <>
                    <div className="detail-box">
                      <div className="detail-box__head">
                        <strong>{selectedClass.display_label}</strong>
                        <span className="detail-box__meta">
                          เต๋าชีวิต d{selectedClass.hit_die} · เกราะ: {selectedClass.armor_proficiencies_th} · ค่าหลัก: {selectedClass.primary_stat}
                        </span>
                      </div>
                      {selectedClass.level_1_feature && (
                        <div className="detail-box__body">{selectedClass.level_1_feature}</div>
                      )}
                    </div>

                    <div className="create-section-block">
                      <div className="create-section-label">{selectedClass.subclass_heading}</div>
                      <div className="choice-grid choice-grid--subs">
                        {selectedClass.subclasses.map((sub) => {
                          const active = subclassId === sub.id;
                          return (
                            <button
                              key={sub.id}
                              type="button"
                              className={`select-card ${active ? 'select-card--active' : ''}`}
                              onClick={() => setSubclassId(sub.id)}
                            >
                              <div className="select-card__title">{sub.name}</div>
                              <div className="select-card__desc">{sub.description}</div>
                            </button>
                          );
                        })}
                      </div>
                    </div>

                    {selectedClass.fighting_styles.length > 0 && (
                      <div className="create-section-block">
                        <div className="create-section-label">รูปแบบการต่อสู้ (Fighting Style)</div>
                        <div className="choice-grid choice-grid--subs">
                          {selectedClass.fighting_styles.map((fs) => {
                            const active = fightingStyleId === fs.id;
                            return (
                              <button
                                key={fs.id}
                                type="button"
                                className={`select-card ${active ? 'select-card--active' : ''}`}
                                onClick={() => setFightingStyleId(fs.id)}
                              >
                                <div className="select-card__title">{fs.name}</div>
                                <div className="select-card__desc">{fs.description}</div>
                              </button>
                            );
                          })}
                        </div>
                      </div>
                    )}
                  </>
                )}
              </div>
            )}

            {/* ── Step 3: Point-Buy Ability Scores ─────────────────────── */}
            {step === 3 && (
              <div className="create-card">
                <div className="create-card__title-row">
                  <div>
                    <h1 className="create-card__title">3. ค่าพลังพื้นฐาน (Point-Buy)</h1>
                    <p className="create-card__sub">จัดสรรแต้ม 27 แต้ม (ค่าพื้นฐาน 8–15 ก่อนบวกโบนัสเผ่า)</p>
                  </div>
                  {selectedClass && (
                    <button
                      type="button"
                      className="btn-ghost"
                      onClick={() => setBaseStats(computeRecommendedStats(selectedClass, selectedRace))}
                    >
                      ใช้ค่าแนะนำตามสายอาชีพ
                    </button>
                  )}
                </div>

                <div
                  className={`pb-budget-bar ${
                    preview?.point_buy_valid && pbRemaining === 0
                      ? 'pb-budget-bar--ok'
                      : !preview?.point_buy_valid
                        ? 'pb-budget-bar--err'
                        : ''
                  }`}
                >
                  <span className="tabular-nums">
                    {pbRemaining === 0 && preview?.point_buy_valid
                      ? 'ใช้ครบ 27 / 27 แต้ม'
                      : `ใช้แล้ว ${pbSpent} / 27 แต้ม · เหลือ ${pbRemaining} แต้ม`}
                  </span>
                </div>

                <div className="stat-pb-table" role="table" aria-label="ตารางค่าพลัง Point-Buy">
                  <div className="stat-pb-row stat-pb-row--head" role="row">
                    <span>ค่าพลัง</span>
                    <span>ค่าพื้นฐาน</span>
                    <span>ต้นทุน</span>
                    <span>โบนัสเผ่า</span>
                    <span>ค่าสุดท้าย</span>
                    <span>Modifier</span>
                  </div>
                  {(preview?.stats ?? []).map((row) => {
                    const tipTitle = row.label_th ? `${row.stat} · ${row.label_th}` : row.stat;
                    const tipText = row.description_th ?? '';
                    return (
                      <div key={row.stat} className="stat-pb-row" role="row">
                        <div
                          className="hover-tip-wrap hover-tip-wrap--inline"
                          tabIndex={0}
                          title={tipText ? `${tipTitle}: ${tipText}` : tipTitle}
                        >
                          <span className="stat-pb-name">{row.stat}</span>
                          {tipText && (
                            <span className="hover-tip" role="tooltip">
                              <strong className="hover-tip__title">{tipTitle}</strong>
                              <span className="hover-tip__body">{tipText}</span>
                            </span>
                          )}
                        </div>
                        <span className="stat-pb-controls">
                        <button
                          type="button"
                          className="pb-step-btn"
                          disabled={row.base <= 8}
                          aria-label={`ลด ${row.stat}`}
                          onClick={() => handleStatDelta(row.stat, -1)}
                        >
                          −
                        </button>
                        <span className="tabular-nums stat-pb-val">{row.base}</span>
                        <button
                          type="button"
                          className="pb-step-btn"
                          disabled={row.base >= 15}
                          aria-label={`เพิ่ม ${row.stat}`}
                          onClick={() => handleStatDelta(row.stat, 1)}
                        >
                          +
                        </button>
                      </span>
                      <span className="tabular-nums muted">{row.cost}</span>
                      <span className="tabular-nums muted">
                        {row.racial_bonus > 0 ? `+${row.racial_bonus}` : '0'}
                      </span>
                      <span className="tabular-nums stat-pb-final">{row.final}</span>
                      <span className={`tabular-nums ${modColorClass(row.modifier)}`}>
                        {row.modifier_text}
                      </span>
                    </div>
                    );
                  })}
                </div>
              </div>
            )}

            {/* ── Step 4: Skills & Spells ──────────────────────────────── */}
            {step === 4 && (
              <div className="create-card">
                <h1 className="create-card__title">4. ทักษะ &amp; เวทมนตร์</h1>
                <p className="create-card__sub">ทักษะที่ได้จากภูมิหลังจะถูกล็อกไม่ให้เลือกซ้ำตามกฎ 5e</p>

                {skillMeta && (
                  <div className="create-section-block">
                    <div className="section-head-row">
                      <span className="create-section-label">ทักษะประจำคลาส</span>
                      <span className="tag-pill tabular-nums">
                        เลือกแล้ว {chosenSkills.length} / {skillMeta.choose_count}
                      </span>
                    </div>

                    <div className="skill-chip-grid">
                      {skillMeta.options.map((opt) => {
                        const selected = chosenSkills.includes(opt.skill);
                        const atLimit =
                          !selected && chosenSkills.length >= skillMeta.choose_count;
                        const isDisabled = opt.locked_by_background || atLimit;
                        const tipTitle = [
                          opt.skill,
                          opt.label_th ? `· ${opt.label_th}` : '',
                          opt.ability ? `(${opt.ability})` : '',
                        ]
                          .filter(Boolean)
                          .join(' ');
                        const tipText = opt.description_th ?? '';
                        return (
                          <div
                            key={opt.skill}
                            className="hover-tip-wrap"
                            tabIndex={isDisabled ? 0 : undefined}
                            title={tipText ? `${tipTitle}: ${tipText}` : tipTitle}
                          >
                            <button
                              type="button"
                              className={`skill-chip ${selected ? 'skill-chip--selected' : ''} ${opt.locked_by_background ? 'skill-chip--locked' : ''}`}
                              disabled={isDisabled}
                              aria-disabled={isDisabled}
                              onClick={() =>
                                handleToggleSkill(
                                  opt.skill,
                                  opt.locked_by_background,
                                  skillMeta.choose_count,
                                )
                              }
                            >
                              <span className="skill-chip__main">
                                <span>{opt.skill}</span>
                                {opt.ability && (
                                  <span className="skill-chip__stat">({opt.ability})</span>
                                )}
                              </span>
                              {opt.locked_by_background && (
                                <span className="skill-chip__badge">ได้จากภูมิหลัง ✓</span>
                              )}
                            </button>
                            {tipText && (
                              <span className="hover-tip" role="tooltip">
                                <strong className="hover-tip__title">{tipTitle}</strong>
                                <span className="hover-tip__body">{tipText}</span>
                              </span>
                            )}
                          </div>
                        );
                      })}
                    </div>
                  </div>
                )}

                <div className="create-section-block">
                  <div className="section-head-row">
                    <span className="create-section-label">เวทมนตร์เริ่มต้น</span>
                    {spellMeta?.has_spells && spellMeta.level1_slots_max > 0 && (
                      <span className="tag-pill tabular-nums">
                        สล็อต Lv.1: {spellMeta.level1_slots_max} ช่อง
                      </span>
                    )}
                  </div>

                  {!spellMeta?.has_spells ? (
                    <div className="detail-box">
                      <div className="detail-box__body">
                        คลาสนี้ไม่มีเวทเริ่มต้น ข้ามขั้นตอนนี้ได้
                      </div>
                    </div>
                  ) : (
                    <>
                      {spellMeta.cantrip_choose_count > 0 && (
                        <div className="create-section-block">
                          <div className="section-head-row">
                            <span className="create-sub-label">Cantrip (เวทระดับ 0)</span>
                            <span className="tag-pill tabular-nums">
                              เลือกแล้ว {chosenCantrips.length} / {spellMeta.cantrip_choose_count}
                            </span>
                          </div>
                          {spellMeta.cantrips_known_catalog > spellMeta.cantrip_choose_count && (
                            <div className="select-card__desc">
                              หมายเหตุ: คลาสนี้กำหนด {spellMeta.cantrips_known_catalog} บท แต่มี Cantrip ในคลังสำหรับคลาสนี้ {spellMeta.cantrip_choose_count} บท จึงปรับเพดานให้เลือกเท่าที่มีจริง
                            </div>
                          )}
                          <div className="choice-grid choice-grid--subs">
                            {spellMeta.cantrip_options.map((sp) => {
                              const active = chosenCantrips.includes(sp.id);
                              const atLimit =
                                !active &&
                                chosenCantrips.length >= spellMeta.cantrip_choose_count;
                              return (
                                <button
                                  key={sp.id}
                                  type="button"
                                  className={`select-card ${active ? 'select-card--active' : ''}`}
                                  disabled={atLimit}
                                  aria-disabled={atLimit}
                                  onClick={() =>
                                    handleToggleCantrip(sp.id, spellMeta.cantrip_choose_count)
                                  }
                                >
                                  <div className="select-card__top">
                                    <span className="select-card__title">{sp.name}</span>
                                    <span className="tag-pill">{active ? 'เลือกแล้ว' : 'Cantrip'}</span>
                                  </div>
                                  <div className="select-card__desc">{sp.description}</div>
                                </button>
                              );
                            })}
                          </div>
                        </div>
                      )}

                      {spellMeta.level1_spells_readonly.length > 0 && (
                        <div className="create-section-block">
                          <div className="section-head-row">
                            <span className="create-sub-label">เวทระดับ 1 เริ่มต้น (อ่านอย่างเดียว)</span>
                            <span className="tag-pill">
                              {spellMeta.level1_spells_readonly.length} บท
                            </span>
                          </div>
                          <div className="choice-grid choice-grid--subs">
                            {spellMeta.level1_spells_readonly.map((sp) => (
                              <div key={sp.id} className="readonly-spell-card">
                                <div className="select-card__top">
                                  <span className="select-card__title">{sp.name}</span>
                                  {sp.is_subclass_bonus && (
                                    <span className="tag-pill tag-pill--gold">โบนัสสายย่อย</span>
                                  )}
                                </div>
                                <div className="select-card__desc">{sp.description}</div>
                              </div>
                            ))}
                          </div>
                        </div>
                      )}
                    </>
                  )}
                </div>
              </div>
            )}

            {/* ── Step 5: Final Review ─────────────────────────────────── */}
            {step === 5 && preview && (
              <div className="create-card">
                <h1 className="create-card__title">5. สรุปตัวละครก่อนเริ่มผจญภัย</h1>
                <p className="create-card__sub">ตรวจสอบข้อมูลทั้งหมดก่อนบันทึกตัวละครลงเครื่อง</p>

                <div className="review-block">
                  <div className="review-block__head">
                    <strong>ตัวตน</strong>
                    <button type="button" className="link-btn" onClick={() => setStep(1)}>
                      แก้ไข (ขั้น 1)
                    </button>
                  </div>
                  <div className="review-block__body review-block__body--inline">
                    <span>
                      {name.trim()} · {preview.race_display} · {preview.background_name} · ความเร็ว {preview.speed ?? '—'} ft · เงินเริ่มต้น
                    </span>
                    <CurrencyBadge currency={preview.starting_currency} showAll compact />
                  </div>
                </div>

                <div className="review-block">
                  <div className="review-block__head">
                    <strong>สายอาชีพ</strong>
                    <button type="button" className="link-btn" onClick={() => setStep(2)}>
                      แก้ไข (ขั้น 2)
                    </button>
                  </div>
                  <div className="review-block__body">
                    {preview.class_display}
                    {preview.subclass_name ? ` · ${preview.subclass_name}` : ''}
                    {preview.fighting_style_info ? ` · ${preview.fighting_style_info.name}` : ''}
                  </div>
                </div>

                <div className="review-block">
                  <div className="review-block__head">
                    <strong>ค่าพลัง &amp; พลังป้องกัน</strong>
                    <button type="button" className="link-btn" onClick={() => setStep(3)}>
                      แก้ไข (ขั้น 3)
                    </button>
                  </div>
                  <div className="review-block__body">
                    HP {preview.hp_max} · AC {preview.ac} ({preview.ac_breakdown})
                  </div>
                </div>

                <div className="review-block">
                  <div className="review-block__head">
                    <strong>ทักษะ &amp; เวทมนตร์</strong>
                    <button type="button" className="link-btn" onClick={() => setStep(4)}>
                      แก้ไข (ขั้น 4)
                    </button>
                  </div>
                  <div className="review-block__body">
                    ทักษะ: {[...(preview.skill_options?.background_skills ?? []), ...chosenSkills].join(', ')}
                    {spellMeta?.has_spells && (
                      <div style={{ marginTop: 6 }}>
                        เวทเริ่มต้น: {chosenCantrips.length} Cantrip + {spellMeta.level1_spells_readonly.length} เวท Lv.1
                      </div>
                    )}
                  </div>
                </div>

                <div className="form-field">
                  <label htmlFor="tone-select" className="form-field__label">
                    โทนการผจญภัย (Campaign Tone)
                  </label>
                  <select
                    id="tone-select"
                    className="form-input"
                    value={campaignTone}
                    onChange={(e) => setCampaignTone(e.target.value)}
                  >
                    {catalog.campaign_tones.map((t) => (
                      <option key={t.id} value={t.id}>
                        {t.name}
                      </option>
                    ))}
                  </select>
                </div>

                <div className="form-field">
                  <div className="form-field__hint-row">
                    <label htmlFor="opening-scenario-input" className="form-field__label">
                      เหตุการณ์เริ่มต้นการผจญภัย (ไม่บังคับ)
                    </label>
                    <span className="muted tabular-nums" style={{ fontSize: 12 }}>
                      {openingScenario.length} / 600
                    </span>
                  </div>

                  <div className="scenario-presets">
                    {OPENING_SCENARIO_PRESETS.map((preset) => (
                      <button
                        key={preset.label}
                        type="button"
                        className="btn-ghost btn-sm scenario-preset-btn"
                        onClick={() => setOpeningScenario(preset.text)}
                      >
                        {preset.label}
                      </button>
                    ))}
                    {openingScenario.trim() && (
                      <button
                        type="button"
                        className="link-btn"
                        onClick={() => setOpeningScenario('')}
                      >
                        ล้างข้อความ
                      </button>
                    )}
                  </div>

                  <textarea
                    id="opening-scenario-input"
                    className="form-input form-textarea"
                    rows={4}
                    maxLength={600}
                    placeholder="เช่น ฉันเดินทางมากับกองคาราวานแล้วถูกโจมตี เหลือรอดเพียงฉันกับหญิงสาวคนหนึ่ง จนได้ร่วมปาร์ตี้และออกเดินทางด้วยกัน..."
                    value={openingScenario}
                    onChange={(e) => setOpeningScenario(e.target.value)}
                  />
                  <span className="form-field__desc">
                    เว้นว่างไว้เพื่อเริ่มแบบมาตรฐานที่หมู่บ้านริเวอร์ไซด์ · หรือพิมพ์เหตุการณ์เริ่มต้นเองได้เลย (หากมีเพื่อนร่วมทาง AI จะสร้างและดึงเข้าปาร์ตี้ให้ในฉากเปิด)
                  </span>
                </div>
              </div>
            )}

            {/* Stepper Footer Navigation */}
            <div className="create-footer-nav">
              <button
                type="button"
                className="btn-ghost"
                disabled={step === 1 || submitting}
                onClick={() => setStep((s) => Math.max(1, s - 1))}
              >
                ← ย้อนกลับ
              </button>

              <div className="create-footer-nav__right">
                {step < 5 && stepBlockReason && (
                  <span className="disabled-reason">{stepBlockReason}</span>
                )}

                {step < 5 ? (
                  <button
                    type="button"
                    className="btn-gold"
                    disabled={Boolean(stepBlockReason)}
                    aria-disabled={Boolean(stepBlockReason)}
                    onClick={() => setStep((s) => Math.min(5, s + 1))}
                  >
                    ถัดไป →
                  </button>
                ) : (
                  <button
                    type="button"
                    className="btn-gold"
                    disabled={submitting}
                    onClick={() => void handleCreate()}
                  >
                    {submitting ? 'กำลังสร้างตัวละคร...' : 'เริ่มการผจญภัย'}
                  </button>
                )}
              </div>
            </div>
          </section>

          {/* ── Sticky Right Summary Panel (Always visible, server-driven) ── */}
          <aside className="create-summary" aria-label="สรุปตัวละครของคุณ">
            <h2 className="create-summary__title">ตัวละครของคุณ</h2>

            <div className="summary-row">
              <span className="summary-row__label">ชื่อ</span>
              <span className="summary-row__val">{name.trim() || 'ยังไม่ได้เลือก'}</span>
            </div>
            <div className="summary-row">
              <span className="summary-row__label">เผ่า</span>
              <span className="summary-row__val">{preview?.race_display || 'ยังไม่ได้เลือก'}</span>
            </div>
            {preview?.speed != null && (
              <div className="summary-row">
                <span className="summary-row__label">ความเร็ว</span>
                <span className="summary-row__val tabular-nums">{preview.speed} ft</span>
              </div>
            )}
            <div className="summary-row">
              <span className="summary-row__label">ภูมิหลัง</span>
              <span className="summary-row__val">{preview?.background_name || 'ยังไม่ได้เลือก'}</span>
            </div>
            {selectedBackground && (
              <>
                <div className="summary-row">
                  <span className="summary-row__label">เงินเริ่มต้น</span>
                  <span className="summary-row__val">
                    {preview ? (
                      <CurrencyBadge currency={preview.starting_currency} showAll compact />
                    ) : (
                      '—'
                    )}
                  </span>
                </div>
                <div className="summary-row">
                  <span className="summary-row__label">ทักษะภูมิหลัง</span>
                  <span className="summary-row__val">{selectedBackground.skill_proficiencies.join(', ')}</span>
                </div>
              </>
            )}

            {showClassInSummary && preview && (
              <>
                <div className="summary-divider" />
                <div className="summary-row">
                  <span className="summary-row__label">สายอาชีพ</span>
                  <span className="summary-row__val">{preview.class_display}</span>
                </div>
                {preview.subclass_name && (
                  <div className="summary-row">
                    <span className="summary-row__label">สายย่อย</span>
                    <span className="summary-row__val">{preview.subclass_name}</span>
                  </div>
                )}
                {preview.fighting_style_info && (
                  <div className="summary-row">
                    <span className="summary-row__label">รูปแบบการต่อสู้</span>
                    <span className="summary-row__val">{preview.fighting_style_info.name}</span>
                  </div>
                )}

                <div className="summary-stats-pair">
                  <div className="summary-stat-box">
                    <span className="summary-stat-box__label">HP สูงสุด</span>
                    <span className="summary-stat-box__val tabular-nums">{preview.hp_max}</span>
                  </div>
                  <div className="summary-stat-box">
                    <span className="summary-stat-box__label">AC</span>
                    <span className="summary-stat-box__val tabular-nums">{preview.ac}</span>
                  </div>
                </div>
                {preview.ac_breakdown && (
                  <div className="summary-ac-note">{preview.ac_breakdown}</div>
                )}

                <div className="summary-row">
                  <span className="summary-row__label">โบนัสความชำนาญ</span>
                  <span className="summary-row__val tabular-nums">+{preview.proficiency_bonus}</span>
                </div>

                {step >= 3 && (
                  <div className="summary-ability-grid">
                    {preview.stats.map((st) => (
                      <div key={st.stat} className="summary-ability-box">
                        <span className="summary-ability-box__label">{st.stat}</span>
                        <span className="summary-ability-box__val tabular-nums">{st.final}</span>
                        <span className={`tabular-nums ${modColorClass(st.modifier)}`}>
                          {st.modifier_text}
                        </span>
                      </div>
                    ))}
                  </div>
                )}

                {step >= 4 && chosenSkills.length > 0 && (
                  <div className="summary-row">
                    <span className="summary-row__label">ทักษะคลาส</span>
                    <span className="summary-row__val">{chosenSkills.join(', ')}</span>
                  </div>
                )}
              </>
            )}
          </aside>
        </div>
      </div>
    </div>
  );
}
