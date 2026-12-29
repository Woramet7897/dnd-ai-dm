"""Shared shop quotes and lazy daily stock for existing and new worlds."""


def day(world):
    return int(((world or {}).get("game_time") or {}).get("day") or 1)


def market_terms(world, sid, shop):
    world = world or {}
    haggle = (world.get("shop_haggle_state") or {}).get(sid) or {}
    price = float(shop.get("sell_multiplier", 1))
    notes = []
    if haggle.get("haggled_day") == day(world):
        price *= float(haggle.get("discount_multiplier", 1))
    rep = int((world.get("faction_reputation") or {}).get("merchants_guild") or 0)
    if rep >= 20:
        price *= .9
        notes.append("กิลด์พ่อค้าลด 10%")
    elif rep <= -20:
        price *= 1.1
        notes.append("ชื่อเสียงไม่ดี เพิ่ม 10%")
    if int(world.get("relief_until") or 0) > day(world):
        price *= .9
        notes.append(f"กองทุนชุมชนลด 10% ถึงเช้าวันที่ {world['relief_until']}")
    if world.get("weather") == "storm":
        price *= 1.1
        notes.append("พายุทำให้ขนส่งยาก เพิ่ม 10%")
    return haggle, max(round(price, 6), shop.get("buy_multiplier", .5)), " · ".join(notes)


def stock(world, sid, iid, info):
    cap = {"ration": 10, "raw_food": 10, "consumable": 4, "potion": 4}.get(info.get("type"), 2)
    shop = ((world or {}).get("shop_stock") or {}).get(sid) or {}
    if shop.get("day") != day(world):
        return cap
    return max(0, cap - shop.get("sold", {}).get(iid, 0))


def adjust_sold(world, sid, iid, delta):
    if world is None:
        return
    shops = world.setdefault("shop_stock", {})
    today = day(world)
    if shops.get(sid, {}).get("day") != today:
        shops[sid] = {"day": today, "sold": {}}
    sold = shops[sid]["sold"]
    sold[iid] = max(0, sold.get(iid, 0) + delta)
