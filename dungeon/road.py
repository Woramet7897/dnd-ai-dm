"""Non-combat choices offered before map travel. A preview never rolls or mutates."""
from dungeon.calendar_events import day
from dungeon.world_living import adjust_faction_reputation
from state.social import advice

SCENES = (
    ("เกวียนล้อหัก", "เกวียนพ่อค้าขวางทาง คนขับพยายามยกล้อขึ้นจากโคลน",
     "ช่วยยกเกวียน", "เก็บของที่ตกแลกเสบียง",
     "ไปช่วยเขายกกันเถอะ", "ระวังของหาย ช่วยเขาเก็บของก็พอ", "ถ้าเสบียงใกล้หมด ลองขอแบ่งจากคนขับ"),
    ("ควันเหนือแนวไม้", "ยามหลงทางถือแผนที่กลับหัว ควันลอยมาจากค่ายข้างหน้า",
     "นำยามกลับเข้าทาง", "บอกเส้นทางแลกอาหาร",
     "ไปส่งให้ถึงทางแยกกัน", "อย่าเข้าใกล้ควัน แค่บอกทางก็พอ", "ถามยามว่ามีอาหารแบ่งให้เราไหม"),
    ("รอยเท้าริมทาง", "คนส่งของทำห่อสมุนไพรตกไว้ มีรอยเท้าเลี้ยวเข้าพุ่มไม้",
     "ตามรอยไปคืนของ", "ฝากคืนกับคาราวานแลกอาหาร",
     "วิ่งตามไป เราน่าจะทัน", "อย่าแยกจากขบวน ฝากของไว้ดีกว่า", "ฝากคาราวานไปส่ง เราจะได้เสบียงด้วย"),
)


def encounter(world, destination):
    today = day(world)
    if (not destination or destination.get("type") != "wilderness" or destination.get("is_safe")
            or world.get("road_day") == today):
        return None
    index = (today - 1) % len(SCENES)
    title, text, assist, trade, brave, cautious, steady = SCENES[index]
    faction = "ยาม" if index == 1 else "กิลด์พ่อค้า"
    return dict(id=f"{today}:{world.get('current_location')}:{destination.get('id')}",
                title=title, text=text, assist=f"{assist} · ชื่อเสียงกับ{faction} +5",
                trade=f"{trade} · เสบียง +1 หลังถึงที่หมาย",
                advice=advice(world, dict(brave=brave, cautious=cautious, steady=steady)))


def resolve(world, player, event, choice, departure_day):
    if not event:
        return ""
    world["road_day"] = departure_day
    if choice == "pass":
        return ""
    if choice == "assist":
        faction = "riverside_guard" if (departure_day - 1) % len(SCENES) == 1 else "merchants_guild"
        adjust_faction_reputation(world, faction, 5, event["title"])
    else:
        inv = player.setdefault("inventory", [])
        stack = next((i for i in inv if isinstance(i, dict) and i.get("item_id") == "trail_rations"), None)
        if stack is None:
            inv.append(dict(item_id="trail_rations", quantity=1, equipped=False))
        else:
            stack["quantity"] = stack.get("quantity", 1) + 1
    result = f"{event['title']} · {event[choice]}"
    news = world.setdefault("world_news", [])
    news.append(f"วันที่ {departure_day} · {result}")
    del news[:-8]
    return result
