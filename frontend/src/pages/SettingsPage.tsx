import { useCallback, useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { apiClient, DebugCheckResponse, LlmSettingsDTO } from '../api/client';
import { ConfirmDialog } from '../components/shared/ConfirmDialog';
import { D20Die } from '../components/shared/D20Die';
import { useGame } from '../context/GameContext';

const STATS = ['STR', 'DEX', 'CON', 'INT', 'WIS', 'CHA'];
const DIFFICULTIES = ['easy', 'medium', 'hard', 'very_hard'];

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

  const [selectedEngine, setSelectedEngine] = useState<'ollama' | 'gemini' | 'groq'>('ollama');
  const [modelInput, setModelInput] = useState('');
  const [apiKeyInput, setApiKeyInput] = useState('');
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

  const applySettings = useCallback((data: LlmSettingsDTO) => {
    setSettings(data);
    const eng = (data.configured_engine === 'gemini' || data.configured_engine === 'groq')
      ? data.configured_engine
      : 'ollama';
    setSelectedEngine(eng);
    setModelInput(
      eng === 'gemini' ? data.gemini_model : eng === 'groq' ? data.groq_model : data.ollama_model,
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

  const handleEngineSwitch = (eng: 'ollama' | 'gemini' | 'groq') => {
    setSelectedEngine(eng);
    setApiKeyInput('');
    setTestResult(null);
    if (!settings) return;
    setModelInput(
      eng === 'gemini' ? settings.gemini_model : eng === 'groq' ? settings.groq_model : settings.ollama_model,
    );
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
      });
      applySettings(updated);
      setApiKeyInput('');
      setNotice('บันทึกการตั้งค่า Engine เรียบร้อยแล้ว');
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

  const modelOptions = settings
    ? selectedEngine === 'gemini'
      ? settings.gemini_models
      : selectedEngine === 'groq'
        ? settings.groq_models
        : settings.ollama_models
    : [];

  const hasApiKeyForSelected = settings
    ? selectedEngine === 'gemini'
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

              <div className="engine-cards">
                {(['ollama', 'gemini', 'groq'] as const).map((eng) => {
                  const title = eng === 'ollama' ? 'Ollama (Local)' : eng === 'gemini' ? 'Google Gemini' : 'Groq Cloud';
                  const sub =
                    eng === 'ollama'
                      ? settings.ollama_reachable
                        ? `เชื่อมต่อได้ · ${settings.ollama_models.length} โมเดล`
                        : 'ติดต่อไม่ได้'
                      : eng === 'gemini'
                        ? settings.gemini_has_api_key
                          ? 'ตั้งค่า API key แล้ว'
                          : 'ยังไม่ได้ตั้ง API key'
                        : settings.groq_has_api_key
                          ? 'ตั้งค่า API key แล้ว'
                          : 'ยังไม่ได้ตั้ง API key';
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
                <label className="settings-field">
                  <span>โมเดล</span>
                  {modelOptions.length > 0 ? (
                    <select
                      className="drawer-search-input"
                      value={modelInput}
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
                          : `วาง API key ของ ${selectedEngine}`
                      }
                      onChange={(e) => setApiKeyInput(e.target.value)}
                    />
                  </label>
                )}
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
        description="การดำเนินการนี้จะล้างสถานะระงับและคูลดาวน์ของ Gemini และ Groq (ไม่ลบ API key) และสลับ Engine ที่ใช้ตามลำดับ gemini → groq → ollama เท่าที่มีคีย์"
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
