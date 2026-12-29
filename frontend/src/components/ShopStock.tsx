import { useState } from 'react';
import type { ShopItemDTO } from '../api/client';
import { gameLabel } from '../gameLabels';
import { CurrencyBadge } from './shared/CurrencyBadge';
import { GearComparison } from './shared/GearComparison';

function category(type: string) {
  if (type === 'weapon') return 'อาวุธ';
  if (type === 'wearable') return 'เครื่องสวมใส่';
  if (['food', 'ration', 'raw_food', 'rotten_food'].includes(type)) return 'อาหาร';
  if (type === 'consumable') return 'ของใช้สิ้นเปลือง';
  return 'อื่น ๆ';
}

function cost({ price }: ShopItemDTO) {
  return price.gp * 100 + price.sp * 10 + price.cp;
}

interface Props {
  items: ShopItemDTO[];
  busy: boolean;
  buy: (id: string) => void;
}

export function ShopStock({ items, busy, buy }: Props) {
  const [query, setQuery] = useState('');
  const [group, setGroup] = useState('');
  const [order, setOrder] = useState('');
  const [available, setAvailable] = useState(false);
  const [selected, setSelected] = useState('');
  const groups = Array.from(new Set(items.map(i => category(i.type))));
  const visible = items.filter(i =>
    (!group || category(i.type) === group) &&
    (!available || (i.stock > 0 && i.can_afford)) &&
    (gameLabel(i.name) + ' ' + i.name).toLowerCase().includes(query.trim().toLowerCase()));
  if (order) visible.sort((a, b) => (cost(a) - cost(b)) * (order === 'asc' ? 1 : -1));

  return <div className="shop-items-list">
    <div className="stock-tools">
      <input type="search" placeholder="ค้นหาสินค้า" aria-label="ค้นหาสินค้า" value={query} onChange={e => setQuery(e.target.value)} />
      <select aria-label="หมวดสินค้า" value={group} onChange={e => setGroup(e.target.value)}>
        <option value="">ทุกหมวด</option>
        {groups.map(g => <option key={g}>{g}</option>)}
      </select>
      <select aria-label="เรียงราคา" value={order} onChange={e => setOrder(e.target.value)}>
        <option value="">ตามร้านจัด</option>
        <option value="asc">ถูกไปแพง</option>
        <option value="desc">แพงไปถูก</option>
      </select>
    </div>
    <label><input type="checkbox" checked={available} onChange={e => setAvailable(e.target.checked)} /> ซื้อได้ตอนนี้ · {visible.length} รายการที่แสดง</label>
    {!visible.length && <div className="empty-box">ไม่พบสินค้า
      <button className="btn-ghost btn-sm" onClick={() => { setGroup(''); setQuery(''); setAvailable(false); }}>ล้างตัวกรอง</button>
    </div>}
    {visible.map(i => {
      const open = selected === i.item_id;
      return <div className="stock-item" key={i.item_id}>
        <button type="button" className="stock-summary" aria-expanded={open}
          onClick={() => setSelected(open ? '' : i.item_id)}>
          <span>{gameLabel(i.name)}{i.is_secret && ' · สินค้าลับ'}
            <small>{i.stock ? 'เหลือ ' + i.stock : 'หมด'}{!i.can_afford && ' · เงินไม่พอ'}</small>
          </span>
          <CurrencyBadge currency={i.price} showAll={false} compact />
          <span aria-hidden="true">{open ? '−' : '+'}</span>
        </button>
        {open && <div className="stock-detail">
          {i.description_th}
          <GearComparison text={i.comparison} />
          {i.shortage_text && <div className="shop-item-row__shortage">{i.shortage_text}</div>}
          <button className="btn-gold btn-sm" disabled={busy || !i.stock || !i.can_afford}
            onClick={() => buy(i.item_id)}>{i.stock ? 'ซื้อ 1 ชิ้น' : 'กลับมาพรุ่งนี้'}</button>
        </div>}
      </div>;
    })}
  </div>;
}
