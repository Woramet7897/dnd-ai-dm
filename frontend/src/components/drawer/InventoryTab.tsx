import { useMemo, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { apiClient, DrawerInventoryDTO, DrawerItemDTO, SceneStateDTO } from '../../api/client';
import { useGame } from '../../context/GameContext';
import { ConfirmDialog } from '../shared/ConfirmDialog';
import { CurrencyBadge } from '../shared/CurrencyBadge';

type InventoryCategory = 'all' | 'equipped' | 'gear' | 'consumable' | 'other';

interface InventoryTabProps {
  inventory: DrawerInventoryDTO;
  onStateUpdated: (next: SceneStateDTO, message?: string) => void;
  onNotice: (msg: string) => void;
}

const CONSUMABLE_TYPES = new Set(['consumable', 'food', 'ration', 'raw_food', 'rotten_food']);

function matchesCategory(item: DrawerItemDTO, category: InventoryCategory): boolean {
  if (category === 'all') return true;
  if (category === 'equipped') return item.equipped;
  if (category === 'gear') return item.type === 'weapon' || item.type === 'wearable';
  if (category === 'consumable') return CONSUMABLE_TYPES.has(item.type);
  return (
    item.type !== 'weapon' &&
    item.type !== 'wearable' &&
    !CONSUMABLE_TYPES.has(item.type)
  );
}

export function InventoryTab({ inventory, onStateUpdated, onNotice }: InventoryTabProps) {
  const navigate = useNavigate();
  const { closeDrawer } = useGame();
  const [busyId, setBusyId] = useState<string | null>(null);
  const [dropTarget, setDropTarget] = useState<DrawerItemDTO | null>(null);
  const [searchQuery, setSearchQuery] = useState('');
  const [category, setCategory] = useState<InventoryCategory>('all');

  const categoryCounts = useMemo(() => {
    const items = inventory.items;
    return {
      all: items.length,
      equipped: items.filter((i) => matchesCategory(i, 'equipped')).length,
      gear: items.filter((i) => matchesCategory(i, 'gear')).length,
      consumable: items.filter((i) => matchesCategory(i, 'consumable')).length,
      other: items.filter((i) => matchesCategory(i, 'other')).length,
    };
  }, [inventory.items]);

  const filteredItems = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return inventory.items.filter((item) => {
      if (!matchesCategory(item, category)) return false;
      if (!q) return true;
      return (
        item.name.toLowerCase().includes(q) ||
        item.description.toLowerCase().includes(q)
      );
    });
  }, [inventory.items, category, searchQuery]);

  const runAction = async (
    itemId: string,
    fn: () => Promise<{ ok: boolean; message: string; state: SceneStateDTO }>,
  ) => {
    setBusyId(itemId);
    try {
      const res = await fn();
      onStateUpdated(res.state, res.message);
    } catch (err) {
      onNotice(err instanceof Error ? err.message : 'ดำเนินการไม่สำเร็จ');
    } finally {
      setBusyId(null);
    }
  };

  const filterOptions: { id: InventoryCategory; label: string }[] = [
    { id: 'all', label: `ทั้งหมด (${categoryCounts.all})` },
    { id: 'equipped', label: `สวมอยู่ (${categoryCounts.equipped})` },
    { id: 'gear', label: `อาวุธ/เกราะ (${categoryCounts.gear})` },
    { id: 'consumable', label: `ยา/อาหาร (${categoryCounts.consumable})` },
    { id: 'other', label: `อื่นๆ (${categoryCounts.other})` },
  ];

  return (
    <div className="drawer-section">
      <div className="drawer-inv-head">
        <div className="drawer-inv-head__currency">
          <CurrencyBadge currency={inventory.currency} showAll />
        </div>
        <span className="tag-pill tabular-nums">เสบียง: {inventory.rations_count} วัน</span>
      </div>

      {inventory.items.length === 0 ? (
        <div className="drawer-empty">
          <div className="drawer-empty__title">กระเป๋าว่างเปล่า</div>
          {inventory.can_visit_shop && (
            <button
              type="button"
              className="btn-gold"
              onClick={() => {
                closeDrawer();
                navigate('/town');
              }}
            >
              ไปที่ร้านค้า
            </button>
          )}
        </div>
      ) : (
        <>
          <div className="drawer-filter-bar">
            <input
              type="search"
              className="drawer-search-input"
              placeholder="ค้นหาไอเทม..."
              aria-label="ค้นหาไอเทมในสัมภาระ"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
            />
            <div className="drawer-filter-pills" role="tablist" aria-label="หมวดหมู่สัมภาระ">
              {filterOptions.map((opt) => {
                const active = category === opt.id;
                return (
                  <button
                    key={opt.id}
                    type="button"
                    role="tab"
                    aria-selected={active}
                    className={`drawer-filter-pill ${active ? 'drawer-filter-pill--active' : ''}`}
                    onClick={() => setCategory(opt.id)}
                  >
                    {opt.label}
                  </button>
                );
              })}
            </div>
          </div>

          {filteredItems.length === 0 ? (
            <div className="drawer-empty">
              <div className="drawer-empty__sub">ไม่พบไอเทมที่ตรงกับคำค้นหาหรือหมวดหมู่</div>
              <button
                type="button"
                className="btn-ghost btn-sm"
                onClick={() => {
                  setSearchQuery('');
                  setCategory('all');
                }}
              >
                ล้างตัวกรอง
              </button>
            </div>
          ) : (
            <div className="drawer-list">
              {filteredItems.map((item) => {
                const busy = busyId === item.item_id;
                return (
                  <div key={item.item_id} className="item-row">
                    <div className="item-row__top">
                      <div className="item-row__name-wrap">
                        <span className="item-row__name">
                          {item.name}
                          {item.quantity > 1 ? ` ×${item.quantity}` : ''}
                        </span>
                        {item.equipped && <span className="tag-pill tag-pill--gold">สวมอยู่</span>}
                        {!item.identified && <span className="tag-pill">ยังไม่ระบุตัว</span>}
                        {(item.cursed || item.cannot_unequip) && (
                          <span className="tag-pill tag-pill--danger">ติดคำสาป</span>
                        )}
                      </div>
                      {item.sell_price_text && inventory.can_sell_here && (
                        <span className="item-row__price tabular-nums">{item.sell_price_text}</span>
                      )}
                    </div>

                    {item.description && <div className="item-row__desc">{item.description}</div>}

                    {item.curse_lock_reason && (
                      <div className="item-row__lock-note">{item.curse_lock_reason}</div>
                    )}

                    {item.use_disabled_reason && (
                      <div className="item-row__lock-note">{item.use_disabled_reason}</div>
                    )}

                    <div className="item-row__actions">
                      {item.can_equip && (
                        <button
                          type="button"
                          className="btn-ghost btn-sm"
                          disabled={busy}
                          onClick={() =>
                            void runAction(item.item_id, () => apiClient.equipItem(item.item_id))
                          }
                        >
                          สวม
                        </button>
                      )}

                      {item.equipped && (
                        <button
                          type="button"
                          className="btn-ghost btn-sm"
                          disabled={busy || !item.can_unequip}
                          aria-disabled={!item.can_unequip}
                          title={item.curse_lock_reason ?? undefined}
                          onClick={() => {
                            if (item.can_unequip) {
                              void runAction(item.item_id, () => apiClient.unequipItem(item.item_id));
                            }
                          }}
                        >
                          ถอด
                        </button>
                      )}

                      {(item.type === 'consumable' || item.type === 'food') && (
                        <button
                          type="button"
                          className="btn-gold btn-sm"
                          disabled={busy || !item.can_use}
                          aria-disabled={!item.can_use}
                          title={item.use_disabled_reason ?? undefined}
                          onClick={() => {
                            if (item.can_use) {
                              void runAction(item.item_id, () => apiClient.useItem(item.item_id));
                            }
                          }}
                        >
                          ใช้
                        </button>
                      )}

                      {item.can_identify && (
                        <button
                          type="button"
                          className="btn-ghost btn-sm"
                          disabled={busy}
                          onClick={() =>
                            void runAction(item.item_id, () => apiClient.identifyItem(item.item_id))
                          }
                        >
                          ตรวจสอบ
                        </button>
                      )}

                      {inventory.can_sell_here && item.sell_price_text && (
                        <button
                          type="button"
                          className="btn-ghost btn-sm"
                          disabled={busy || !item.can_sell}
                          aria-disabled={!item.can_sell}
                          onClick={() =>
                            onNotice('ระบบขายไอเทมที่ร้านจะเปิดใช้งานในหน้าร้านค้า (ช่วงที่ 5)')
                          }
                        >
                          ขาย {item.sell_price_text}
                        </button>
                      )}

                      <button
                        type="button"
                        className="btn-danger-outline btn-sm"
                        disabled={busy || !item.can_drop}
                        aria-disabled={!item.can_drop}
                        title={item.drop_disabled_reason ?? undefined}
                        onClick={() => {
                          if (item.can_drop) setDropTarget(item);
                        }}
                      >
                        ทิ้ง
                      </button>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </>
      )}

      <div className="drawer-footer-note">
        <span>เงินรวม</span>
        <CurrencyBadge currency={inventory.currency} showAll compact />
      </div>

      <ConfirmDialog
        open={dropTarget !== null}
        title={dropTarget ? `ทิ้ง ${dropTarget.name} ×1?` : ''}
        description="ไอเทมที่ทิ้งจะเอาคืนไม่ได้"
        confirmLabel="ทิ้ง"
        cancelLabel="ยกเลิก"
        confirmVariant="danger"
        safeDefault="cancel"
        busy={dropTarget !== null && busyId === dropTarget.item_id}
        onCancel={() => setDropTarget(null)}
        onConfirm={() => {
          if (!dropTarget) return;
          const targetId = dropTarget.item_id;
          setDropTarget(null);
          void runAction(targetId, () => apiClient.dropItem(targetId, 1));
        }}
      />
    </div>
  );
}
