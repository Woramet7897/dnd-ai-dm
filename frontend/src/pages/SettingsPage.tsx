import { useCallback, useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { apiClient, DebugCheckResponse, LlmSettingsDTO } from '../api/client';
import { ConfirmDialog } from '../components/shared/ConfirmDialog';
import { D20Die } from '../components/shared/D20Die';
import { ProseText } from '../components/shared/ProseText';
import { useGame } from '../context/GameContext';

const STATS = ['STR', 'DEX', 'CON', 'INT', 'WIS', 'CHA'];
const DIFFICULTIES = ['easy', 'medium', 'hard', 'very_hard'];
const CONSOLE_QUICK_PROMPTS = [
  'แนะนำตัวในฐานะ DM และเล่าบรรยากาศโรงเตี๊ยม',
  'จำลองบทสนทนาคุยกับ Innkeeper Mira',
  'ทดสอบโทนผู้ใหญ่/โรแมนติกในกรอบบทบาทสมมติ',
];

interface ConsoleEntry {
  role: 'user' | 'assistant';
  content: string;
  meta?: string;
  isError?: boolean;
}

export function SettingsPage() {
  const navigate = useNavigate();
  const { session } = useGame();

  const [settings, setSettings] = useState<LlmSettingsDTO | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [testing, setTesting] = useState(false);
  const [testResult, setTestResult] = useState<{ ok: boolean; message_th: string; latency_ms: number } | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const [selectedEngine, setSelectedEngine] = useState<'openai_compat' | 'groq' | 'gemini' | 'ollama'>('groq');
  const [modelInput, setModelInput] = useState('');
  const [apiKeyInput, setApiKeyInput] = useState('');
  const [presetInput, setPresetInput] = useState('openrouter');
  const [baseUrlInput, setBaseUrlInput] = useState('');
  const [singlePassEnabled, setSinglePassEnabled] = useState(true);
  const [autoFailover, setAutoFailover] = useState(true);
  const [thaiStrict, setThaiStrict] = useState(true);
  const [contentMode, setContentMode] = useState<'standard' | 'mature'>('standard');
  const [resetDialogOpen, setResetDialogOpen] = useState(false);
  const [resetBusy, setResetBusy] = useState(false);

  // Collapsible Advanced / Debug Check (§7 — folded by default!)
  const [advancedOpen, setAdvancedOpen] = useState(false);
  const [dbgStat, setDbgStat] = useState('STR');
  const [dbgDiff, setDbgDiff] = useState('medium');
  const [dbgSkill, setDbgSkill] = useState('');
  const [dbgAdv, setDbgAdv] = useState(false);
  const [dbgBusy, setDbgBusy] = useState(false);
  const [dbgResult, setDbgResult] = useState<DebugCheckResponse | null>(null);
  const [dbgRollKey, setDbgRollKey] = useState(0);

  // In-game AI Playground / Test Console state
  const [consoleUseGamePrompt, setConsoleUseGamePrompt] = useState(true);
  const [consoleCustomPrompt, setConsoleCustomPrompt] = useState('ตอบเป็นภาษาไทยธรรมชาติ เป็นกันเอง');
  const [consoleInput, setConsoleInput] = useState('');
  const [consoleBusy, setConsoleBusy] = useState(false);
  const [consoleLog, setConsoleLog] = useState<ConsoleEntry[]>([]);
  const [consolePromptPreview, setConsolePromptPreview] = useState('');
  const [showPromptPreview, setShowPromptPreview] = useState(false);

  const applySettings = useCallback((data: LlmSettingsDTO) => {
    setSettings(data);
    const eng =
      data.configured_engine === 'openai_compat' ||
      data.configured_engine === 'gemini' ||
      data.configured_engine === 'groq'
        ? data.configured_engine
        : 'ollama';
    setSelectedEngine(eng);
    setPresetInput(data.openai_compat_preset || 'openrouter');
    setBaseUrlInput(data.openai_compat_base_url || '');
    setSinglePassEnabled(data.single_pass_enabled ?? true);
    setAutoFailover(data.auto_failover ?? true);
    setThaiStrict(data.thai_language_strict ?? true);
    setContentMode(data.content_mode === 'mature' ? 'mature' : 'standard');
    setModelInput(
      eng === 'openai_compat'
        ? data.openai_compat_model
        : eng === 'gemini'
          ? data.gemini_model
          : eng === 'groq'
            ? data.groq_model
            : data.ollama_model,
    );
  }, []);

  const loadSettings = useCallback(async () => {
    setLoading(true);
    setErrorMsg(null);
    try {
      const data = await apiClient.getLlmSettings();
      applySettings(data);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'โหลดการตั้งค่า Engine ไม่สำเร็จ');
    } finally {
      setLoading(false);
    }
  }, [applySettings]);

  useEffect(() => {
    void loadSettings();
  }, [loadSettings]);

  const handleEngineSwitch = (eng: 'openai_compat' | 'groq' | 'gemini' | 'ollama') => {
    setSelectedEngine(eng);
    setApiKeyInput('');
    setTestResult(null);
    if (!settings) return;
    setModelInput(
      eng === 'openai_compat'
        ? settings.openai_compat_model
        : eng === 'gemini'
          ? settings.gemini_model
          : eng === 'groq'
            ? settings.groq_model
            : settings.ollama_model,
    );
  };

  const handlePresetChange = (nextPresetId: string) => {
    setPresetInput(nextPresetId);
    const presetObj = settings?.openai_compat_presets.find((p) => p.id === nextPresetId);
    if (presetObj) {
      if (presetObj.base_url) setBaseUrlInput(presetObj.base_url);
      if (presetObj.models.length > 0) setModelInput(presetObj.models[0]);
    }
  };

  const handleSave = async () => {
    setSaving(true);
    setErrorMsg(null);
    setNotice(null);
    setTestResult(null);
    try {
      const updated = await apiClient.updateLlmSettings({
        engine: selectedEngine,
        model: modelInput.trim() || null,
        api_key: apiKeyInput.trim() ? apiKeyInput.trim() : null,
        base_url: selectedEngine === 'openai_compat' ? baseUrlInput.trim() || null : null,
        preset: selectedEngine === 'openai_compat' ? presetInput : null,
        single_pass_enabled: singlePassEnabled,
        auto_failover: autoFailover,
        thai_language_strict: thaiStrict,
        content_mode: contentMode,
      });
      applySettings(updated);
      setApiKeyInput('');
      setNotice('บันทึกการตั้งค่า Engine และโหมดการเล่นเรียบร้อยแล้ว');
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'บันทึกการตั้งค่าไม่สำเร็จ');
    } finally {
      setSaving(false);
    }
  };

  const handleTest = async () => {
    setTesting(true);
    setTestResult(null);
    setErrorMsg(null);
    try {
      const res = await apiClient.testLlmConnection();
      setTestResult({ ok: res.ok, message_th: res.message_th, latency_ms: res.latency_ms });
    } catch (err) {
      setTestResult({
        ok: false,
        message_th: err instanceof Error ? err.message : 'ทดสอบการเชื่อมต่อไม่สำเร็จ',
        latency_ms: 0,
      });
    } finally {
      setTesting(false);
    }
  };

  const handleConfirmReset = async () => {
    setResetBusy(true);
    try {
      await apiClient.resetRecommendedEngine();
      setResetDialogOpen(false);
      await loadSettings();
      setNotice('รีเซ็ตสถานะคูลดาวน์และเลือก Engine แนะนำเรียบร้อยแล้ว');
    } catch (err) {
      setResetDialogOpen(false);
      setErrorMsg(err instanceof Error ? err.message : 'รีเซ็ตไม่สำเร็จ');
    } finally {
      setResetBusy(false);
    }
  };

  const handleRunDebugCheck = async () => {
    setDbgBusy(true);
    setErrorMsg(null);
    try {
      const res = await apiClient.runDebugCheck({
        stat: dbgStat,
        difficulty: dbgDiff,
        skill: dbgSkill.trim() || null,
        advantage: dbgAdv,
      });
      setDbgResult(res);
      setDbgRollKey((k) => k + 1);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'ทอยทดสอบไม่สำเร็จ');
    } finally {
      setDbgBusy(false);
    }
  };

  const handleSendConsole = async (textOverride?: string) => {
    const prompt = (textOverride ?? consoleInput).trim();
    if (!prompt || consoleBusy) return;
    const historyForApi = consoleLog
      .filter((e) => !e.isError)
      .map((e) => ({ role: e.role, content: e.content }));

    setConsoleLog((prev) => [...prev, { role: 'user', content: prompt }]);
    if (textOverride === undefined) setConsoleInput('');
    setConsoleBusy(true);
    try {
      const res = await apiClient.runLlmConsole({
        prompt,
        history: historyForApi,
        use_game_prompt: consoleUseGamePrompt,
        custom_system_prompt: consoleUseGamePrompt ? null : consoleCustomPrompt.trim() || null,
        engine: selectedEngine,
        model: modelInput.trim() || null,
        base_url: selectedEngine === 'openai_compat' ? baseUrlInput.trim() || null : null,
        content_mode: contentMode,
        thai_language_strict: thaiStrict,
      });
      if (res.system_prompt_preview) {
        setConsolePromptPreview(res.system_prompt_preview);
      }
      if (res.ok) {
        const metaParts = [`${res.engine} · ${res.model}`, `${res.latency_ms} ms`];
        if (res.prompt_tokens > 0 || res.completion_tokens > 0) {
          metaParts.push(`${res.prompt_tokens} in / ${res.completion_tokens} out tokens`);
        }
        setConsoleLog((prev) => [
          ...prev,
          { role: 'assistant', content: res.reply, meta: metaParts.join(' · ') },
        ]);
      } else {
        setConsoleLog((prev) => [
          ...prev,
          {
            role: 'assistant',
            content: res.error_th || 'ทดสอบไม่สำเร็จ',
            meta: `${res.engine} · ${res.model} · ${res.latency_ms} ms`,
            isError: true,
          },
        ]);
      }
    } catch (err) {
      setConsoleLog((prev) => [
        ...prev,
        {
          role: 'assistant',
          content: err instanceof Error ? err.message : 'เชื่อมต่อคอนโซลไม่สำเร็จ',
          isError: true,
        },
      ]);
    } finally {
      setConsoleBusy(false);
    }
  };

  const activePresetObj = settings?.openai_compat_presets.find((p) => p.id === presetInput);

  const modelOptions = settings
    ? selectedEngine === 'openai_compat'
      ? activePresetObj?.models ?? settings.openai_compat_models
      : selectedEngine === 'gemini'
        ? settings.gemini_models
        : selectedEngine === 'groq'
          ? settings.groq_models
          : settings.ollama_models
    : [];

  const hasApiKeyForSelected = settings
    ? selectedEngine === 'openai_compat'
      ? settings.openai_compat_has_api_key
      : selectedEngine === 'gemini'
        ? settings.gemini_has_api_key
        : selectedEngine === 'groq'
          ? settings.groq_has_api_key
          : false
    : false;

  return (
    <div className="page-wrap">
      <div className="page-container page-container--narrow">
        <header className="page-header">
          <div>
            <h1 className="page-title">ตั้งค่า Engine</h1>
            <div className="page-subtitle">จัดการโมเดล AI และคีย์ API (เก็บไว้ในเครื่องเท่านั้น)</div>
          </div>
          <button
            type="button"
            className="btn-ghost btn-sm"
            onClick={() => navigate(session?.active ? '/scene' : '/start')}
          >
            {session?.active ? '← กลับสู่ฉาก' : '← กลับหน้าเปิดเกม'}
          </button>
        </header>

        {errorMsg && (
          <div className="stream-banner stream-banner--err" role="alert">
            <span>{errorMsg}</span>
          </div>
        )}
        {notice && (
          <div className="info-banner" role="status">
            <span>{notice}</span>
            <button type="button" className="btn-ghost btn-sm" onClick={() => setNotice(null)}>
              ปิด
            </button>
          </div>
        )}

        {loading || !settings ? (
          <div className="info-banner">กำลังโหลดการตั้งค่า...</div>
        ) : (
          <>
            <section className="panel-card">
              <div className="settings-status-row">
                <span className="settings-status-row__label">สถานะปัจจุบัน</span>
                <span className={`tag-pill ${settings.ready ? 'tag-pill--safe' : 'tag-pill--danger'}`}>
                  {settings.status_label}
                </span>
              </div>

              <div className="engine-cards engine-cards--4">
                {(['openai_compat', 'groq', 'gemini', 'ollama'] as const).map((eng) => {
                  const title =
                    eng === 'openai_compat'
                      ? 'OpenRouter / Custom AI'
                      : eng === 'groq'
                        ? 'Groq Cloud'
                        : eng === 'gemini'
                          ? 'Google Gemini'
                          : 'Ollama (Local)';
                  const sub =
                    eng === 'openai_compat'
                      ? settings.openai_compat_has_api_key
                        ? `ตั้งค่าแล้ว · ${settings.openai_compat_preset}`
                        : 'แนะนำสำหรับไทยเนียน & 18+'
                      : eng === 'groq'
                        ? settings.groq_has_api_key
                          ? 'ตั้งค่า API key แล้ว'
                          : 'ยังไม่ได้ตั้ง API key'
                        : eng === 'gemini'
                          ? settings.gemini_has_api_key
                            ? 'ตั้งค่า API key แล้ว'
                            : 'ยังไม่ได้ตั้ง API key'
                          : settings.ollama_reachable
                            ? `เชื่อมต่อได้ · ${settings.ollama_models.length} โมเดล`
                            : 'ตัวเลือกเสริม (ติดต่อไม่ได้)';
                  return (
                    <button
                      key={eng}
                      type="button"
                      className={`engine-card ${selectedEngine === eng ? 'engine-card--active' : ''}`}
                      onClick={() => handleEngineSwitch(eng)}
                    >
                      <div className="engine-card__title">{title}</div>
                      <div className="engine-card__sub">{sub}</div>
                    </button>
                  );
                })}
              </div>

              <div className="settings-form">
                {selectedEngine === 'openai_compat' && (
                  <>
                    <label className="settings-field">
                      <span>ผู้ให้บริการ (Preset)</span>
                      <select
                        className="drawer-search-input"
                        value={presetInput}
                        onChange={(e) => handlePresetChange(e.target.value)}
                      >
                        {settings.openai_compat_presets.map((p) => (
                          <option key={p.id} value={p.id}>
                            {p.label}
                          </option>
                        ))}
                      </select>
                    </label>

                    <label className="settings-field">
                      <span>Base URL</span>
                      <input
                        type="text"
                        className="drawer-search-input"
                        value={baseUrlInput}
                        placeholder="ระบุ Base URL จากผู้ให้บริการ OpenAI-Compatible"
                        onChange={(e) => setBaseUrlInput(e.target.value)}
                      />
                    </label>
                  </>
                )}

                <label className="settings-field">
                  <span>{selectedEngine === 'openai_compat' ? 'โมเดลแนะนำ' : 'โมเดล'}</span>
                  {modelOptions.length > 0 ? (
                    <select
                      className="drawer-search-input"
                      value={modelOptions.includes(modelInput) ? modelInput : modelInput}
                      onChange={(e) => setModelInput(e.target.value)}
                    >
                      {!modelOptions.includes(modelInput) && modelInput && (
                        <option value={modelInput}>{modelInput}</option>
                      )}
                      {modelOptions.map((m) => (
                        <option key={m} value={m}>
                          {m}
                        </option>
                      ))}
                    </select>
                  ) : (
                    <input
                      type="text"
                      className="drawer-search-input"
                      value={modelInput}
                      placeholder={selectedEngine === 'ollama' ? 'เช่น gemma3:4b' : 'ระบุชื่อโมเดล'}
                      onChange={(e) => setModelInput(e.target.value)}
                    />
                  )}
                </label>

                {selectedEngine === 'openai_compat' && (
                  <label className="settings-field">
                    <span>ระบุชื่อโมเดลเองได้ (Model ID)</span>
                    <input
                      type="text"
                      className="drawer-search-input"
                      value={modelInput}
                      placeholder="เช่น deepseek/deepseek-chat-v3-0324:free"
                      onChange={(e) => setModelInput(e.target.value)}
                    />
                  </label>
                )}

                {selectedEngine !== 'ollama' && (
                  <label className="settings-field">
                    <span>API Key</span>
                    <input
                      type="password"
                      className="drawer-search-input"
                      value={apiKeyInput}
                      placeholder={
                        hasApiKeyForSelected
                          ? 'ตั้งค่าแล้ว (ซ่อนคีย์ · เว้นว่างหากไม่ต้องการเปลี่ยน)'
                          : selectedEngine === 'openai_compat'
                            ? 'วาง API key ของผู้ให้บริการ'
                            : `วาง API key ของ ${selectedEngine}`
                      }
                      onChange={(e) => setApiKeyInput(e.target.value)}
                    />
                  </label>
                )}
              </div>

              <div className="d21-prefs-box">
                <div className="panel-card__section-title">โหมดการเล่น &amp; ประหยัดโควต้า (Cloud-First)</div>

                <div className="content-mode-grid">
                  <button
                    type="button"
                    className={`content-mode-card ${contentMode === 'standard' ? 'content-mode-card--active' : ''}`}
                    onClick={() => setContentMode('standard')}
                  >
                    <strong>มาตรฐาน (Standard)</strong>
                    <span>ผจญภัยแฟนตาซีทั่วไป เหมาะกับทุกบรรยากาศ</span>
                  </button>
                  <button
                    type="button"
                    className={`content-mode-card ${contentMode === 'mature' ? 'content-mode-card--active' : ''}`}
                    onClick={() => setContentMode('mature')}
                  >
                    <strong>18+ / Mature (ผู้ใหญ่)</strong>
                    <span>อนุญาตความสัมพันธ์/ฉากผู้ใหญ่และโทนดาร์กแฟนตาซี (ความยินยอมระหว่างผู้ใหญ่)</span>
                  </button>
                </div>

                <div className="d21-toggle-list">
                  <label className="combat-mod-check">
                    <input
                      type="checkbox"
                      checked={thaiStrict}
                      onChange={(e) => setThaiStrict(e.target.checked)}
                    />
                    <span>บังคับภาษาไทยธรรมชาติ (กันหลุดคำจีน/เวียดนาม)</span>
                  </label>

                  <label className="combat-mod-check">
                    <input
                      type="checkbox"
                      checked={singlePassEnabled}
                      onChange={(e) => setSinglePassEnabled(e.target.checked)}
                    />
                    <span>Single-Pass Mode (รวมอัปเดตสถานะใน 1 call · ประหยัดโควต้า 50%)</span>
                  </label>

                  <label className="combat-mod-check">
                    <input
                      type="checkbox"
                      checked={autoFailover}
                      onChange={(e) => setAutoFailover(e.target.checked)}
                    />
                    <span>Auto-Failover (สลับ Cloud อัตโนมัติเมื่อติด Rate Limit / Timeout)</span>
                  </label>
                </div>
              </div>

              {testResult && (
                <div
                  className={`stream-banner ${testResult.ok ? '' : 'stream-banner--err'}`}
                  role="status"
                >
                  <span>
                    {testResult.message_th}
                    {testResult.latency_ms > 0 ? ` (${testResult.latency_ms} ms)` : ''}
                  </span>
                </div>
              )}

              <div className="settings-actions">
                <button
                  type="button"
                  className="btn-ghost"
                  onClick={() => setResetDialogOpen(true)}
                >
                  รีเซ็ตค่าแนะนำ
                </button>
                <div className="settings-actions__right">
                  <button
                    type="button"
                    className="btn-ghost"
                    disabled={testing}
                    onClick={() => void handleTest()}
                  >
                    {testing ? 'กำลังทดสอบ...' : 'ทดสอบการเชื่อมต่อ'}
                  </button>
                  <button
                    type="button"
                    className="btn-gold"
                    disabled={saving}
                    onClick={() => void handleSave()}
                  >
                    {saving ? 'กำลังบันทึก...' : 'บันทึกการตั้งค่า'}
                  </button>
                </div>
              </div>
            </section>

            {/* In-game AI Playground / Test Console (aware of game DM concept, Thai & 18+ mode) */}
            <section className="panel-card" aria-label="คอนโซลทดสอบ AI ในเกม">
              <div className="settings-status-row">
                <div>
                  <div className="en-kicker" style={{ fontSize: 11, color: 'var(--accent-gold)' }}>
                    IN-GAME AI PLAYGROUND
                  </div>
                  <h2 className="section-heading" style={{ margin: '2px 0 0' }}>
                    คอนโซลทดสอบ AI ในเกม
                  </h2>
                </div>
                <span className="tag-pill tag-pill--gold">
                  {selectedEngine} · {modelInput || 'default'} ·{' '}
                  {contentMode === 'mature' ? '18+ / Mature' : 'มาตรฐาน'}
                </span>
              </div>

              <div className="debug-panel__desc">
                โหมดทดลอง — ไม่บันทึกทับเซฟเกมและไม่เปลี่ยนค่าสถานะตัวละคร (ทดสอบตามการ์ด Engine และโหมดที่เลือกด้านบนได้ทันที)
              </div>

              <label className="combat-mod-check">
                <input
                  type="checkbox"
                  checked={consoleUseGamePrompt}
                  onChange={(e) => setConsoleUseGamePrompt(e.target.checked)}
                />
                <span>ใช้บริบทและกฎ DM ของเกม (รู้เนื้อเรื่อง / ตัวละคร / โหมด 18+ / ภาษาไทย)</span>
              </label>

              {!consoleUseGamePrompt && (
                <label className="settings-field">
                  <span>System Prompt กำหนดเอง</span>
                  <textarea
                    className="drawer-search-input console-textarea"
                    rows={2}
                    value={consoleCustomPrompt}
                    onChange={(e) => setConsoleCustomPrompt(e.target.value)}
                  />
                </label>
              )}

              <div className="console-quick-pills">
                {CONSOLE_QUICK_PROMPTS.map((q) => (
                  <button
                    key={q}
                    type="button"
                    className="drawer-filter-pill"
                    disabled={consoleBusy}
                    onClick={() => void handleSendConsole(q)}
                  >
                    {q}
                  </button>
                ))}
              </div>

              <div className="console-chat-log" role="log" aria-live="polite">
                {consoleLog.length === 0 ? (
                  <div className="empty-box" style={{ padding: '16px' }}>
                    กดปุ่มคำสั่งทดสอบด้านบน หรือพิมพ์ข้อความเพื่อทดลองคุยกับโมเดลได้เลย
                  </div>
                ) : (
                  consoleLog.map((entry, idx) => (
                    <div
                      key={idx}
                      className={`console-msg ${
                        entry.role === 'user'
                          ? 'console-msg--user'
                          : entry.isError
                            ? 'console-msg--err'
                            : 'console-msg--ai'
                      }`}
                    >
                      <div className="console-msg__text th-prose">
                        {entry.role === 'assistant' ? (
                          <ProseText text={entry.content} />
                        ) : (
                          entry.content
                        )}
                      </div>
                      {entry.meta && <div className="console-msg__meta tabular-nums">{entry.meta}</div>}
                    </div>
                  ))
                )}
              </div>

              {consolePromptPreview && (
                <div>
                  <button
                    type="button"
                    className="link-btn"
                    onClick={() => setShowPromptPreview((v) => !v)}
                  >
                    {showPromptPreview ? 'ซ่อน System Prompt ที่ส่งจริง ▴' : 'ดู System Prompt ที่ส่งจริง ▾'}
                  </button>
                  {showPromptPreview && (
                    <pre className="console-prompt-preview">{consolePromptPreview}</pre>
                  )}
                </div>
              )}

              <form
                className="console-composer"
                onSubmit={(e) => {
                  e.preventDefault();
                  void handleSendConsole();
                }}
              >
                <input
                  type="text"
                  className="drawer-search-input"
                  value={consoleInput}
                  disabled={consoleBusy}
                  placeholder="พิมพ์ทดสอบคุยกับ AI..."
                  onChange={(e) => setConsoleInput(e.target.value)}
                />
                <button
                  type="submit"
                  className="btn-gold"
                  disabled={consoleBusy || !consoleInput.trim()}
                >
                  {consoleBusy ? 'กำลังส่ง...' : 'ส่ง'}
                </button>
                <button
                  type="button"
                  className="btn-ghost"
                  disabled={consoleBusy || consoleLog.length === 0}
                  onClick={() => {
                    setConsoleLog([]);
                    setConsolePromptPreview('');
                  }}
                >
                  ล้างแชต
                </button>
              </form>
            </section>

            {/* §7: Debug check roller lives ONLY inside collapsible Advanced Tools */}
            <section className="panel-card">
              <button
                type="button"
                className="quest-completed-toggle"
                aria-expanded={advancedOpen}
                onClick={() => setAdvancedOpen((v) => !v)}
              >
                เครื่องมือขั้นสูง {advancedOpen ? '▴' : '▾'}
              </button>

              {advancedOpen && (
                <div className="debug-panel">
                  <div className="debug-panel__desc">
                    ทอยทดสอบระบบเช็กค่าพลัง d20 (ไม่มีผลกับเนื้อเรื่องและไม่เซฟลงไฟล์)
                  </div>
                  <div className="debug-grid">
                    <label className="settings-field">
                      <span>ค่าพลัง</span>
                      <select
                        className="drawer-search-input"
                        value={dbgStat}
                        onChange={(e) => setDbgStat(e.target.value)}
                      >
                        {STATS.map((s) => (
                          <option key={s} value={s}>{s}</option>
                        ))}
                      </select>
                    </label>
                    <label className="settings-field">
                      <span>ระดับความยาก</span>
                      <select
                        className="drawer-search-input"
                        value={dbgDiff}
                        onChange={(e) => setDbgDiff(e.target.value)}
                      >
                        {DIFFICULTIES.map((d) => (
                          <option key={d} value={d}>{d}</option>
                        ))}
                      </select>
                    </label>
                    <label className="settings-field">
                      <span>ทักษะ (ไม่บังคับ)</span>
                      <input
                        type="text"
                        className="drawer-search-input"
                        value={dbgSkill}
                        placeholder="เช่น Persuasion"
                        onChange={(e) => setDbgSkill(e.target.value)}
                      />
                    </label>
                  </div>

                  <div className="debug-actions">
                    <label className="combat-mod-check">
                      <input
                        type="checkbox"
                        checked={dbgAdv}
                        onChange={(e) => setDbgAdv(e.target.checked)}
                      />
                      <span>ได้เปรียบ (Advantage)</span>
                    </label>
                    <button
                      type="button"
                      className="btn-ghost"
                      disabled={dbgBusy}
                      onClick={() => void handleRunDebugCheck()}
                    >
                      {dbgBusy ? 'กำลังทอย...' : 'ทอยทดสอบ d20'}
                    </button>
                  </div>

                  {dbgResult && (
                    <div className={`pp-result-card ${dbgResult.success ? 'pp-result-card--ok' : 'pp-result-card--fail'}`}>
                      <D20Die
                        value={dbgResult.roll}
                        rollKey={dbgRollKey}
                        rolling={dbgBusy}
                        outcome={
                          dbgResult.critical
                            ? 'crit'
                            : dbgResult.fumble
                              ? 'fumble'
                              : dbgResult.success
                                ? 'pass'
                                : 'fail'
                        }
                        size="md"
                      />
                      <div className="pp-result-card__info">
                        <div className="pp-result-card__title">
                          {dbgResult.success ? `ผ่าน DC ${dbgResult.dc}` : `พลาด DC ${dbgResult.dc}`}
                          {dbgResult.nat_badge ? ` · ${dbgResult.nat_badge}` : ''}
                        </div>
                        <div className="pp-result-card__math tabular-nums">
                          {dbgResult.stat}
                          {dbgResult.skill ? ` (${dbgResult.skill})` : ''}: d20 ({dbgResult.roll}) + {dbgResult.modifier + dbgResult.proficiency} = {dbgResult.total}
                        </div>
                      </div>
                    </div>
                  )}
                </div>
              )}
            </section>
          </>
        )}
      </div>

      {/* D15: Reset recommended engine ConfirmDialog */}
      <ConfirmDialog
        open={resetDialogOpen}
        title="รีเซ็ตค่าแนะนำ?"
        description="การดำเนินการนี้จะล้างสถานะระงับและคูลดาวน์ของ OpenAI-Compatible, Groq และ Gemini (ไม่ลบ API key) และสลับ Engine ตามลำดับ openai_compat → groq → gemini → ollama เท่าที่มีคีย์"
        cancelLabel="ยกเลิก"
        confirmLabel="รีเซ็ต"
        confirmVariant="gold"
        safeDefault="cancel"
        busy={resetBusy}
        onCancel={() => setResetDialogOpen(false)}
        onConfirm={() => void handleConfirmReset()}
      />
    </div>
  );
}
