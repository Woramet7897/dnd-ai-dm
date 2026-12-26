import { useCallback, useEffect, useState } from 'react';
import { Navigate, useNavigate, useSearchParams } from 'react-router-dom';
import { apiClient, TownStateDTO } from '../api/client';
import { CurrencyBadge } from '../components/shared/CurrencyBadge';
import { useGame } from '../context/GameContext';

export function TownPage() {
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();
  const { session, setSession, setSceneState, initializing } = useGame();

  const [town, setTown] = useState<TownStateDTO | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [aiRefreshing, setAiRefreshing] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [toast, setToast] = useState<string | null>(null);

  const initialTab = searchParams.get('tab') === 'board' ? 'board' : 'shops';
  const [mainTab, setMainTab] = useState<'shops' | 'board'>(initialTab);
  const [selectedShopId, setSelectedShopId] = useState<string>('');
  const [tradeMode, setTradeMode] = useState<'buy' | 'sell'>('buy');

  useEffect(() => {
    setMainTab(searchParams.get('tab') === 'board' ? 'board' : 'shops');
  }, [searchParams]);

  const loadTown = useCallback(async () => {
    setLoading(true);
    setErrorMsg(null);
    try {
      const data = await apiClient.getTownState();
      setTown(data);
      setSession(data.session);
      setSelectedShopId((prev) => {
        if (prev && data.shops.some((s) => s.id === prev)) return prev;
        return data.shops[0]?.id ?? '';
      });
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'โหลดข้อมูลร้านค้าและกระดานไม่สำเร็จ');
    } finally {
      setLoading(false);
    }
  }, [setSession]);

  useEffect(() => {
    if (session?.active) {
      void loadTown();
    }
  }, [session?.active, loadTown]);

  const applyTownResponse = (res: { message_th: string; town: TownStateDTO; state: any }) => {
    setTown(res.town);
    setSceneState(res.state);
    setSession(res.state.session);
    setToast(res.message_th);
  };

  const handleBuy = async (shopId: string, itemId: string) => {
    setBusy(true);
    setErrorMsg(null);
    try {
      const res = await apiClient.buyShopItem(shopId, itemId);
      applyTownResponse(res);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'ซื้อสินค้าไม่สำเร็จ');
    } finally {
      setBusy(false);
    }
  };

  const handleSell = async (shopId: string, itemId: string) => {
    setBusy(true);
    setErrorMsg(null);
    try {
      const res = await apiClient.sellShopItem(shopId, itemId);
      applyTownResponse(res);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'ขายสินค้าไม่สำเร็จ');
    } finally {
      setBusy(false);
    }
  };

  const handleHaggle = async (shopId: string, skill: 'Persuasion' | 'Deception' | 'Intimidation') => {
    setBusy(true);
    setErrorMsg(null);
    try {
      const res = await apiClient.haggleShop(shopId, skill);
      applyTownResponse(res);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'ต่อรองราคาไม่สำเร็จ');
    } finally {
      setBusy(false);
    }
  };

  const handleRequestMediation = async () => {
    setBusy(true);
    setErrorMsg(null);
    try {
      const res = await apiClient.requestMediationQuest();
      applyTownResponse(res);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'ขอรับงานไกล่เกลี่ยไม่สำเร็จ');
    } finally {
      setBusy(false);
    }
  };

  const handleAiRefreshBoard = async () => {
    setBusy(true);
    setAiRefreshing(true);
    setErrorMsg(null);
    try {
      const res = await apiClient.aiRefreshBoard();
      applyTownResponse(res);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'AI สร้างภารกิจใหม่ไม่สำเร็จ');
    } finally {
      setAiRefreshing(false);
      setBusy(false);
    }
  };

  const handleAcceptQuest = async (questId: string) => {
    setBusy(true);
    setErrorMsg(null);
    try {
      const res = await apiClient.acceptBoardQuest(questId);
      applyTownResponse(res);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'รับภารกิจไม่สำเร็จ');
    } finally {
      setBusy(false);
    }
  };

  const handleCompleteQuest = async (questId: string) => {
    setBusy(true);
    setErrorMsg(null);
    try {
      const res = await apiClient.completeBoardQuest(questId);
      applyTownResponse(res);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'ส่งมอบภารกิจไม่สำเร็จ');
    } finally {
      setBusy(false);
    }
  };

  if (initializing) return null;
  if (!session?.active || !session.player) return <Navigate to="/start" replace />;

  if (loading) {
    return (
      <div className="page-wrap">
        <div className="page-container">
          <div className="info-banner">กำลังโหลดร้านค้าและกระดานภารกิจ...</div>
        </div>
      </div>
    );
  }

  if (!town || !town.accessible) {
    return (
      <div className="page-wrap">
        <div className="page-container page-container--narrow">
          <section className="outcome-card">
            <h1 className="outcome-card__title">ไม่สามารถเข้าถึงร้านค้าและกระดานได้</h1>
            <p className="outcome-card__summary">
              {town?.unavailable_reason || 'มีเฉพาะในเมืองหรือโรงเตี๊ยมเท่านั้น'}
            </p>
            <div className="outcome-card__actions">
              <button
                type="button"
                className="btn-gold"
                onClick={() => navigate(session.context_flags.is_combat_active ? '/combat' : '/scene')}
              >
                กลับสู่ฉาก
              </button>
            </div>
          </section>
        </div>
      </div>
    );
  }

  const activeShop = town.shops.find((s) => s.id === selectedShopId) ?? town.shops[0] ?? null;

  return (
    <div className="page-wrap">
      <div className="page-container">
        <header className="page-header">
          <div>
            <h1 className="page-title">{town.location_name}</h1>
            <div className="page-subtitle">ร้านค้า &amp; กระดานภารกิจ · ช่วง{town.period_th}</div>
          </div>
          <CurrencyBadge currency={town.currency} />
        </header>

        {errorMsg && (
          <div className="stream-banner stream-banner--err" role="alert">
            <span>{errorMsg}</span>
            <button type="button" className="btn-ghost btn-sm" onClick={() => setErrorMsg(null)}>
              ปิด
            </button>
          </div>
        )}
        {toast && !errorMsg && (
          <div className="info-banner" role="status">
            <span>{toast}</span>
            <button type="button" className="btn-ghost btn-sm" onClick={() => setToast(null)}>
              ปิด
            </button>
          </div>
        )}

        <div className="town-tabs" role="tablist">
          <button
            type="button"
            role="tab"
            aria-selected={mainTab === 'shops'}
            className={`town-tab ${mainTab === 'shops' ? 'town-tab--active' : ''}`}
            onClick={() => {
              setMainTab('shops');
              setSearchParams({});
            }}
          >
            ร้านค้า ({town.shops.length})
          </button>
          {town.has_notice_board && (
            <button
              type="button"
              role="tab"
              aria-selected={mainTab === 'board'}
              className={`town-tab ${mainTab === 'board' ? 'town-tab--active' : ''}`}
              onClick={() => {
                setMainTab('board');
                setSearchParams({ tab: 'board' });
              }}
            >
              กระดานภารกิจ ({town.notice_board.length})
            </button>
          )}
        </div>

        {mainTab === 'shops' ? (
          town.shops.length === 0 ? (
            <div className="empty-box">พื้นที่นี้ไม่มีร้านค้า</div>
          ) : (
            <div className="shop-layout">
              <aside className="shop-list" aria-label="รายชื่อร้านค้า">
                {town.shops.map((shop) => (
                  <button
                    key={shop.id}
                    type="button"
                    className={`shop-list-card ${activeShop?.id === shop.id ? 'shop-list-card--active' : ''}`}
                    onClick={() => setSelectedShopId(shop.id)}
                  >
                    <div className="shop-list-card__name">{shop.name}</div>
                    <span className={`tag-pill ${shop.is_open ? 'tag-pill--safe' : 'tag-pill--danger'}`}>
                      {shop.is_open ? 'เปิดอยู่' : 'ปิดบริการ'}
                    </span>
                  </button>
                ))}
              </aside>

              {activeShop && (
                <section className="shop-detail">
                  <div className="shop-detail__head">
                    <div>
                      <h2 className="shop-detail__name">{activeShop.name}</h2>
                      <p className="shop-detail__desc">{activeShop.description}</p>
                    </div>
                    <div className="shop-mode-toggle">
                      <button
                        type="button"
                        className={`drawer-filter-pill ${tradeMode === 'buy' ? 'drawer-filter-pill--active' : ''}`}
                        onClick={() => setTradeMode('buy')}
                      >
                        ซื้อ
                      </button>
                      <button
                        type="button"
                        className={`drawer-filter-pill ${tradeMode === 'sell' ? 'drawer-filter-pill--active' : ''}`}
                        onClick={() => setTradeMode('sell')}
                      >
                        ขาย
                      </button>
                    </div>
                  </div>

                  {!activeShop.is_open ? (
                    <div className="stream-banner stream-banner--warn">
                      <span>{activeShop.closed_reason || 'ร้านปิดให้บริการในขณะนี้'}</span>
                    </div>
                  ) : (
                    <>
                      <div className="shop-haggle-bar">
                        <div className="shop-haggle-bar__status">
                          <span className="shop-haggle-bar__label">ต่อรองราคา (วันละ 1 ครั้ง)</span>
                          {activeShop.guild_discount_active && (
                            <span className="tag-pill tag-pill--safe">ส่วนลดสมาคมพ่อค้า -10%</span>
                          )}
                          {(activeShop.haggle_discount_pct ?? 0) > 0 && (
                            <span className="tag-pill tag-pill--gold">ลดราคา {activeShop.haggle_discount_pct}%</span>
                          )}
                          {(activeShop.haggle_discount_pct ?? 0) < 0 && (
                            <span className="tag-pill tag-pill--danger">ขึ้นราคา +{Math.abs(activeShop.haggle_discount_pct ?? 0)}%</span>
                          )}
                          {activeShop.secret_unlocked && (
                            <span className="tag-pill tag-pill--gold">ปลดล็อกสินค้าลับ</span>
                          )}
                        </div>
                        <div className="shop-haggle-bar__actions">
                          <button
                            type="button"
                            className="btn-ghost btn-sm"
                            disabled={busy || activeShop.can_haggle_today === false}
                            onClick={() => void handleHaggle(activeShop.id, 'Persuasion')}
                          >
                            โน้มน้าว
                          </button>
                          <button
                            type="button"
                            className="btn-ghost btn-sm"
                            disabled={busy || activeShop.can_haggle_today === false}
                            onClick={() => void handleHaggle(activeShop.id, 'Deception')}
                          >
                            หลอกล่อ
                          </button>
                          <button
                            type="button"
                            className="btn-ghost btn-sm"
                            disabled={busy || activeShop.can_haggle_today === false}
                            title="เสี่ยงค่าหัว +15 G หากพลาด"
                            onClick={() => void handleHaggle(activeShop.id, 'Intimidation')}
                          >
                            ข่มขู่
                          </button>
                        </div>
                      </div>
                      {tradeMode === 'buy' ? (
                    <div className="shop-items-list">
                      {activeShop.items_for_sale.map((it) => (
                        <div
                          key={it.item_id}
                          className={`shop-item-row ${!it.can_afford ? 'shop-item-row--dim' : ''}`}
                        >
                          <div className="shop-item-row__info">
                            <div className="shop-item-row__title">
                              <span>{it.name}</span>
                              {it.is_secret && <span className="tag-pill tag-pill--gold">สินค้าลับ</span>}
                            </div>
                            {it.description_th && (
                              <div className="shop-item-row__desc">{it.description_th}</div>
                            )}
                            {!it.can_afford && it.shortage_text && (
                              <div className="shop-item-row__shortage">{it.shortage_text}</div>
                            )}
                          </div>
                          <div className="shop-item-row__actions">
                            <CurrencyBadge currency={it.price} showAll={false} compact />
                            <button
                              type="button"
                              className="btn-gold btn-sm"
                              disabled={busy || !it.can_afford}
                              aria-disabled={busy || !it.can_afford}
                              title={!it.can_afford ? it.shortage_text || undefined : undefined}
                              onClick={() => void handleBuy(activeShop.id, it.item_id)}
                            >
                              ซื้อ
                            </button>
                          </div>
                        </div>
                      ))}
                    </div>
                  ) : activeShop.sellable_items.length === 0 ? (
                    <div className="empty-box">ไม่มีไอเทมที่ไม่ได้สวมใส่สำหรับขาย</div>
                  ) : (
                    <div className="shop-items-list">
                      {activeShop.sellable_items.map((it) => (
                        <div key={it.item_id} className="shop-item-row">
                          <div className="shop-item-row__info">
                            <div className="shop-item-row__title">
                              <span>{it.name} ×{it.quantity}</span>
                            </div>
                          </div>
                          <div className="shop-item-row__actions">
                            <CurrencyBadge currency={it.sell_price} showAll={false} compact />
                            <button
                              type="button"
                              className="btn-ghost btn-sm"
                              disabled={busy}
                              onClick={() => void handleSell(activeShop.id, it.item_id)}
                            >
                              ขาย
                            </button>
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                    </>
                  )}
                </section>
              )}
            </div>
          )
        ) : (
          <section className="board-section">
            <div className="board-topbar">
              <div className="board-topbar__hint">
                ประกาศภารกิจประจำหมู่บ้าน (สุ่มเปลี่ยนทุก 3 วัน หรือให้ AI คิดใหม่ได้)
              </div>
              <div className="board-topbar__actions">
                <button
                  type="button"
                  className="btn-gold btn-sm"
                  disabled={busy}
                  aria-disabled={busy}
                  onClick={() => void handleAiRefreshBoard()}
                >
                  {aiRefreshing ? 'AI กำลังคิดภารกิจ...' : 'ให้ AI คิดภารกิจใหม่'}
                </button>
                {/* D12: Mediation quest is created on explicit request */}
                <button
                  type="button"
                  className="btn-ghost btn-sm"
                  disabled={busy || town.has_active_mediation}
                  aria-disabled={busy || town.has_active_mediation}
                  title={town.has_active_mediation ? 'มีงานไกล่เกลี่ยอยู่บนกระดานแล้ว' : undefined}
                  onClick={() => void handleRequestMediation()}
                >
                  {town.has_active_mediation ? 'มีงานไกล่เกลี่ยบนกระดานแล้ว' : 'ขอรับงานไกล่เกลี่ยข้อพิพาท'}
                </button>
              </div>
            </div>

            <div className="board-grid">
              {town.notice_board.map((card) => (
                <article key={card.id} className="board-card">
                  <div className="board-card__head">
                    <span className="tag-pill tag-pill--gold">{card.type_label_th}</span>
                    <span
                      className={`tag-pill ${
                        card.status === 'completed'
                          ? 'tag-pill--safe'
                          : card.status === 'accepted'
                            ? 'tag-pill--gold'
                            : ''
                      }`}
                    >
                      {card.status_label_th}
                    </span>
                  </div>
                  <h3 className="board-card__title">{card.title}</h3>
                  {card.description && <p className="board-card__desc">{card.description}</p>}

                  {/* D13: Rumor cards strictly omit ALL reward rows */}
                  {card.type !== 'rumor' && card.reward_text && (
                    <div className="board-card__meta">
                      <span className="board-card__label">รางวัล:</span>
                      <span>{card.reward_text}</span>
                      {card.pacifist_bonus_text && (
                        <span className="tag-pill tag-pill--safe">{card.pacifist_bonus_text}</span>
                      )}
                    </div>
                  )}

                  {card.location_name && (
                    <div className="board-card__meta">
                      <span className="board-card__label">สถานที่:</span>
                      <span>{card.location_name}</span>
                    </div>
                  )}

                  <div className="board-card__actions">
                    {card.can_accept && (
                      <button
                        type="button"
                        className="btn-gold btn-sm"
                        disabled={busy}
                        onClick={() => void handleAcceptQuest(card.id)}
                      >
                        รับภารกิจ
                      </button>
                    )}
                    {card.can_complete && (
                      <button
                        type="button"
                        className="btn-gold btn-sm"
                        disabled={busy}
                        onClick={() => void handleCompleteQuest(card.id)}
                      >
                        {card.complete_label_th || 'ส่งมอบภารกิจ'}
                      </button>
                    )}
                  </div>
                </article>
              ))}
            </div>
          </section>
        )}
      </div>
    </div>
  );
}
