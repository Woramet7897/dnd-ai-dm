import { useCallback, useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { apiClient, EngineStatusDTO, SaveSummaryDTO } from '../api/client';
import { ConfirmDialog } from '../components/shared/ConfirmDialog';
import { useGame } from '../context/GameContext';

const THAI_CHAR_RE = /[\u0E00-\u0E7F]/;

export function StartLoadPage() {
  const navigate = useNavigate();
  const { setSession, setDevShellPreviewEnabled } = useGame();

  const [saves, setSaves] = useState<SaveSummaryDTO[]>([]);
  const [loadingSaves, setLoadingSaves] = useState(true);
  const [showAllSaves, setShowAllSaves] = useState(false);
  const [confirmDeleteName, setConfirmDeleteName] = useState<string | null>(null);
  const [busyName, setBusyName] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [engineStatus, setEngineStatus] = useState<EngineStatusDTO | null>(null);
  const [resetDialogOpen, setResetDialogOpen] = useState(false);
  const [resetBusy, setResetBusy] = useState(false);

  const fetchInitialData = useCallback(async () => {
    setLoadingSaves(true);
    void apiClient
      .getEngineStatus()
      .then((engRes) => {
        setEngineStatus(engRes);
        if (engRes.dev_shell_preview_enabled) {
          setDevShellPreviewEnabled(true);
        }
      })
      .catch(() => {
        setEngineStatus({
          configured_engine: 'ollama',
          active_engine: 'ollama',
          active_model: '',
          api_key_configured: false,
          ollama_reachable: false,
          ollama_models: [],
          ready: false,
          status_label: 'ตรวจสอบสถานะ Engine ไม่สำเร็จ',
          dev_shell_preview_enabled: false,
        });
      });

    try {
      const savesRes = await apiClient.listSaves();
      setSaves(savesRes.saves);
    } catch (err) {
      setNotice(err instanceof Error ? err.message : 'ไม่สามารถโหลดข้อมูลจากเซิร์ฟเวอร์ได้');
    } finally {
      setLoadingSaves(false);
    }
  }, [setDevShellPreviewEnabled]);

  useEffect(() => {
    void fetchInitialData();
  }, [fetchInitialData]);

  const handleLoadSave = async (name: string) => {
    setBusyName(name);
    setNotice(null);
    try {
      const sessionData = await apiClient.loadSave(name);
      setSession(sessionData);
      navigate(sessionData.context_flags.is_combat_active ? '/combat' : '/scene');
    } catch (err) {
      setNotice(err instanceof Error ? err.message : 'โหลดเซฟไม่สำเร็จ');
    } finally {
      setBusyName(null);
    }
  };

  const handleDeleteSave = async (name: string) => {
    setBusyName(name);
    setNotice(null);
    try {
      await apiClient.deleteSave(name);
      setConfirmDeleteName(null);
      const updated = await apiClient.listSaves();
      setSaves(updated.saves);
    } catch (err) {
      setNotice(err instanceof Error ? err.message : 'ลบเซฟไม่สำเร็จ');
    } finally {
      setBusyName(null);
    }
  };

  const handleConfirmResetEngine = async () => {
    setResetBusy(true);
    try {
      const updated = await apiClient.resetRecommendedEngine();
      setEngineStatus(updated);
      setResetDialogOpen(false);
      setNotice('รีเซ็ตการตั้งค่า Engine เป็นค่าแนะนำแล้ว');
    } catch (err) {
      setResetDialogOpen(false);
      setNotice(err instanceof Error ? err.message : 'รีเซ็ตไม่สำเร็จ');
    } finally {
      setResetBusy(false);
    }
  };

  const visibleSaves = showAllSaves ? saves : saves.slice(0, 2);

  return (
    <div className="start-page">
      <div className="start-page__container">
        <header className="start-page__header">
          <div className="start-page__kicker en-kicker">TABLETOP D&amp;D 5E · NARRATIVE RPG</div>
          <h1 className="start-page__title en-display">D&amp;D 5e AI DM</h1>
          <p className="start-page__subtitle th-prose">
            ผจญภัยโดยมี AI เป็นผู้ดำเนินเกม ลูกเต๋าและกฎ 5e คำนวณด้วยโค้ด ไม่ใช่เดา ทุกอย่างทำงานบนเครื่องของคุณ
          </p>
        </header>

        {notice && (
          <div className="info-banner" role="status">
            <span>{notice}</span>
            <button type="button" className="btn-ghost" onClick={() => setNotice(null)}>
              รับทราบ
            </button>
          </div>
        )}

        <section className="start-page__section" aria-label="เล่นต่อ">
          <div className="start-page__section-label">เล่นต่อ</div>

          {loadingSaves ? (
            <div className="empty-saves-box">
              <div style={{ color: 'var(--text-muted)' }}>กำลังอ่านรายการบันทึก...</div>
            </div>
          ) : saves.length === 0 ? (
            <div className="empty-saves-box">
              <div style={{ fontSize: 16, fontWeight: 600, color: 'var(--text-heading)' }}>
                ยังไม่มีบันทึกการผจญภัย
              </div>
              <div style={{ fontSize: 14, color: 'var(--text-muted)' }}>
                กดปุ่มด้านล่างเพื่อสร้างตัวละครและเริ่มการผจญภัยใหม่
              </div>
            </div>
          ) : (
            <>
              {visibleSaves.map((save, idx) => {
                const isPrimary = idx === 0;
                const isThaiName = THAI_CHAR_RE.test(save.name);
                const isConfirmingDelete = confirmDeleteName === save.name;

                return (
                  <div
                    key={save.name}
                    className={`save-card ${isPrimary ? 'save-card--primary' : ''}`}
                  >
                    <button
                      type="button"
                      className="save-card__main"
                      disabled={busyName === save.name}
                      onClick={() => void handleLoadSave(save.name)}
                    >
                      <span className="save-card__title-row">
                        <span className={`save-card__name ${isThaiName ? '' : 'en-display'}`}>
                          {save.name}
                        </span>
                        {save.has_pending_narration && save.pending_narration_status && (
                          <span className="save-card__pending-pill">
                            {save.pending_narration_status}
                          </span>
                        )}
                      </span>
                      <span className="save-card__summary">{save.summary_line}</span>
                    </button>

                    <div className="save-card__right">
                      {save.saved_at_label && (
                        <span className="save-card__time">{save.saved_at_label}</span>
                      )}

                      {isConfirmingDelete ? (
                        <>
                          <button
                            type="button"
                            className="btn-danger-outline"
                            disabled={busyName === save.name}
                            onClick={() => void handleDeleteSave(save.name)}
                          >
                            ยืนยันลบ
                          </button>
                          <button
                            type="button"
                            className="btn-ghost"
                            onClick={() => setConfirmDeleteName(null)}
                          >
                            ยกเลิก
                          </button>
                        </>
                      ) : (
                        <>
                          {isPrimary && (
                            <button
                              type="button"
                              className="btn-gold"
                              disabled={busyName === save.name}
                              onClick={() => void handleLoadSave(save.name)}
                            >
                              {busyName === save.name
                                ? 'กำลังโหลด...'
                                : save.has_pending_narration
                                  ? 'เล่าต่อ'
                                  : 'เล่นต่อ'}
                            </button>
                          )}
                          <button
                            type="button"
                            className="btn-ghost"
                            aria-label={`ลบเซฟ ${save.name}`}
                            onClick={() => setConfirmDeleteName(save.name)}
                          >
                            ลบ
                          </button>
                        </>
                      )}
                    </div>
                  </div>
                );
              })}

              {saves.length > 2 && (
                <button
                  type="button"
                  className="start-page__toggle-all"
                  onClick={() => setShowAllSaves((v) => !v)}
                >
                  {showAllSaves ? 'ย่อรายการเซฟ ▴' : `ดูเซฟทั้งหมด (${saves.length}) ▾`}
                </button>
              )}
            </>
          )}
        </section>

        <section className="start-page__section" aria-label="หรือเริ่มใหม่">
          <div className="start-page__section-label">หรือเริ่มใหม่</div>
          <button
            type="button"
            className="btn-new-adventure"
            onClick={() => navigate('/create')}
          >
            สร้างตัวละครและเริ่มการผจญภัยใหม่
          </button>
        </section>

        <footer className="start-page__footer">
          <span className="engine-indicator">
            <span
              className={`engine-dot ${
                engineStatus?.ready
                  ? 'engine-dot--ok'
                  : engineStatus && engineStatus.configured_engine !== 'ollama'
                    ? 'engine-dot--warn'
                    : 'engine-dot--off'
              }`}
            />
            <span>{engineStatus ? engineStatus.status_label : 'กำลังตรวจสอบสถานะ Engine...'}</span>
          </span>

          <span className="start-page__footer-links">
            <button
              type="button"
              className="link-btn"
              onClick={() => setNotice('หน้าตั้งค่า Engine แบบเต็ม จะเปิดทำในช่วงถัดไป')}
            >
              ตั้งค่า Engine
            </button>
            <button
              type="button"
              className="link-btn"
              onClick={() => setResetDialogOpen(true)}
            >
              รีเซ็ตค่าแนะนำ
            </button>
          </span>
        </footer>
      </div>

      <ConfirmDialog
        open={resetDialogOpen}
        title="รีเซ็ตค่าแนะนำของ Engine?"
        description="ล้างสถานะระงับและคูลดาวน์ของ Gemini และ Groq โดยไม่ลบ API key ที่ตั้งไว้ และจะสลับ Engine ที่ใช้งานตามลำดับ Gemini → Groq → Ollama เท่าที่มีคีย์"
        confirmLabel="รีเซ็ตค่าแนะนำ"
        cancelLabel="ยกเลิก"
        confirmVariant="gold"
        safeDefault="cancel"
        busy={resetBusy}
        onConfirm={() => void handleConfirmResetEngine()}
        onCancel={() => setResetDialogOpen(false)}
      />
    </div>
  );
}
