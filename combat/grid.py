"""
combat/grid.py — 4-layer 2D top-down procedural tilemap battlemap (10x8, 5 ft/tile).

Layers:
  1. Ground & Terrain: floor, wall, pillar, chasm, high_ground, water (biome-styled)
  2. Surface overlay: non-destructive combat_state["room_surface"] (fire/grease/ice/water/acid)
  3. Props: room interactive_objects + biome tactical/decorative props
  4. Entities: player, companions, enemies with positions synced to high_ground

Architecture rule: NEVER import combat_manager or dungeon_manager at module top level.
Import inside functions to avoid circular imports.
"""

from collections import deque
import hashlib
import random
from typing import Any, Dict, List, Optional, Set, Tuple

from combat.attack_rules import is_ranged_attack
from combat.conditions import _get_condition_set

GRID_WIDTH = 10
GRID_HEIGHT = 8
TILE_FEET = 5

BLOCKING_TERRAIN: Set[str] = {"wall", "pillar", "chasm"}
DIFFICULT_TERRAIN: Set[str] = {"water"}

BIOME_META_TH: Dict[str, str] = {
    "town": "ลานเมือง / ถนนหิน",
    "tavern": "โรงเตี๊ยม",
    "forest": "ป่าหนาม",
    "bridge": "สะพานหินเหนือแม่น้ำ",
    "crypt": "สุสานโบราณ",
    "sanctum": "วิหารจมใต้บาดาล",
    "camp": "ค่ายโจร / ค่ายก็อบลิน",
    "dungeon": "โถงดันเจี้ยน",
}

_NEIGHBORS_8: List[Tuple[int, int]] = [
    (0, -1), (0, 1), (-1, 0), (1, 0),
    (-1, -1), (1, -1), (-1, 1), (1, 1),
]


def _seed_rng(room_id: str, biome: str) -> random.Random:
    digest = hashlib.sha256(f"{room_id}:{biome}".encode("utf-8")).hexdigest()
    return random.Random(int(digest[:12], 16))


def detect_biome(room: Optional[Dict[str, Any]]) -> str:
    """Detect the battlemap biome from room id, name, type, description, and hazards."""
    if not isinstance(room, dict):
        return "dungeon"
    rid = str(room.get("id") or "").lower()
    name = str(room.get("name") or "").lower()
    rtype = str(room.get("type") or "").lower()
    hazards = [str(h).lower() for h in (room.get("hazards") or [])]
    key_blob = f"{rid} {name}"

    if "sanctum" in key_blob or "near_chasm" in hazards or "abyss" in key_blob:
        return "sanctum"
    if "tavern" in key_blob or "drunken_dragon" in rid or "drunken dragon" in name:
        return "tavern"
    if "bridge" in key_blob:
        return "bridge"
    if "crypt" in key_blob or "tomb" in key_blob or "burial" in key_blob:
        return "crypt"
    if "jail" in key_blob or "prison" in key_blob:
        return "dungeon"
    if any(tok in key_blob for tok in ("camp", "hideout", "palisade", "bandit_outpost")):
        return "camp"
    if rtype == "town":
        return "town"
    if rtype == "wilderness":
        return "forest"
    return "dungeon"


def _empty_terrain() -> List[List[str]]:
    return [["floor" for _ in range(GRID_WIDTH)] for _ in range(GRID_HEIGHT)]


def _in_bounds(x: int, y: int) -> bool:
    return 0 <= x < GRID_WIDTH and 0 <= y < GRID_HEIGHT


def _is_spawn_zone(x: int, y: int) -> bool:
    return x in (1, 2, 7, 8) and 1 <= y <= 6


def _generate_terrain(
    biome: str,
    room_hazards: List[str],
    room_id: str,
) -> List[List[str]]:
    """Build deterministic 10x8 terrain grid keeping spawn lanes walkable."""
    rng = _seed_rng(room_id, biome)
    grid = _empty_terrain()
    hazards_l = {str(h).lower() for h in (room_hazards or [])}

    if biome == "sanctum":
        # Chasm flanking the top and bottom around the central obsidian altar lane
        for x in (4, 5, 6):
            grid[0][x] = "chasm"
            grid[7][x] = "chasm"
        if "near_chasm" in hazards_l or True:
            grid[0][3] = "chasm"
            grid[7][3] = "chasm"
        # Raised obsidian altar / dais
        for x, y in ((4, 3), (5, 3), (4, 4), (5, 4)):
            grid[y][x] = "high_ground"
        # Flanking pillars
        for x, y in ((3, 2), (6, 2), (3, 5), (6, 5)):
            grid[y][x] = "pillar"

    elif biome == "bridge":
        # Cold Silver River running along the top and bottom edges
        for x in range(GRID_WIDTH):
            grid[0][x] = "water"
            grid[7][x] = "water"
        # Crumbling bridge parapets as pillar cover
        for x, y in ((3, 1), (6, 1), (3, 6), (6, 6)):
            grid[y][x] = "pillar"
        # Slight raised crown in center
        for x in (4, 5):
            grid[3][x] = "high_ground"
            grid[4][x] = "high_ground"

    elif biome == "crypt":
        # Stone burial vault corners and symmetrical pillars
        for x, y in ((0, 0), (9, 0), (0, 7), (9, 7)):
            grid[y][x] = "wall"
        for x, y in ((3, 2), (6, 2), (3, 5), (6, 5)):
            grid[y][x] = "pillar"
        # Elevated burial plinth
        for x, y in ((4, 1), (5, 1), (4, 6), (5, 6)):
            grid[y][x] = "high_ground"

    elif biome == "forest":
        # Tree trunk cover pillars
        candidates = [(3, 1), (4, 2), (5, 5), (6, 2), (4, 6), (3, 5), (6, 6)]
        rng.shuffle(candidates)
        for x, y in candidates[:4]:
            if not _is_spawn_zone(x, y):
                grid[y][x] = "pillar"
        # Mossy ridge (high ground)
        for x, y in ((4, 3), (5, 3), (4, 4)):
            grid[y][x] = "high_ground"
        # Shallow brook pocket
        for x, y in ((0, 6), (0, 7), (1, 7)):
            grid[y][x] = "water"

    elif biome == "camp":
        # Fortified palisade segments & crates
        for x, y in ((4, 1), (5, 1), (4, 6), (5, 6)):
            grid[y][x] = "wall"
        for x, y in ((3, 3), (6, 4)):
            grid[y][x] = "pillar"
        # Watch lookout ledge
        for x, y in ((8, 0), (9, 0), (9, 1)):
            grid[y][x] = "high_ground"

    elif biome == "tavern":
        for x, y in ((0, 0), (9, 0), (0, 7), (9, 7)):
            grid[y][x] = "wall"
        for x, y in ((3, 2), (6, 2), (3, 5), (6, 5)):
            grid[y][x] = "pillar"
        # Stage / upper landing
        for x in (0, 1):
            grid[0][x] = "wall" if x == 0 else "high_ground"
        grid[1][0] = "high_ground"

    elif biome == "town":
        for x, y in ((4, 3), (5, 4)):
            grid[y][x] = "pillar"
        for x, y in ((3, 0), (4, 0), (5, 0)):
            grid[y][x] = "high_ground"

    else:  # dungeon
        for x, y in ((0, 0), (9, 0), (0, 7), (9, 7)):
            grid[y][x] = "wall"
        for x, y in ((3, 2), (6, 2), (3, 5), (6, 5)):
            grid[y][x] = "pillar"
        for x, y in ((4, 3), (5, 3)):
            grid[y][x] = "high_ground"

    # Extra chasm edge if room explicitly lists near_chasm hazard on non-sanctum room
    if "near_chasm" in hazards_l and biome != "sanctum":
        for x in (4, 5):
            grid[0][x] = "chasm"
            grid[7][x] = "chasm"

    return grid


def _pick_free_tile(
    terrain: List[List[str]],
    blocked: Set[Tuple[int, int]],
    preferred: List[Tuple[int, int]],
) -> Optional[Tuple[int, int]]:
    for x, y in preferred:
        if _in_bounds(x, y) and terrain[y][x] not in BLOCKING_TERRAIN and (x, y) not in blocked:
            return (x, y)
    for y in range(GRID_HEIGHT):
        for x in range(GRID_WIDTH):
            if terrain[y][x] not in BLOCKING_TERRAIN and (x, y) not in blocked:
                return (x, y)
    return None


def _generate_props(
    room: Optional[Dict[str, Any]],
    biome: str,
    terrain: List[List[str]],
    reserved: Set[Tuple[int, int]],
) -> List[Dict[str, Any]]:
    """Place interactive room objects + biome-specific decorative props."""
    props: List[Dict[str, Any]] = []
    used_tiles: Set[Tuple[int, int]] = set(reserved)

    # 1. Interactive room objects from catalog/dynamic room
    interactive = (room or {}).get("interactive_objects") or []
    preferred_obj_slots = [(4, 2), (5, 5), (4, 5), (5, 2), (3, 4), (6, 3)]
    for idx, obj in enumerate(interactive):
        if not isinstance(obj, dict):
            continue
        pref = preferred_obj_slots[idx:] + preferred_obj_slots[:idx]
        if obj.get("id") == "oil_barrel":
            pref = [(6, 3), (6, 4)] + pref
        slot = _pick_free_tile(terrain, used_tiles, pref)
        if not slot:
            continue
        used_tiles.add(slot)
        oid = str(obj.get("id") or f"obj_{idx}").lower()
        kind = "boulder" if "boulder" in oid else (
            "chandelier" if "chandelier" in oid else (
                "cauldron" if "cauldron" in oid else (
                    "beam" if "beam" in oid else "interactive"
                )
            )
        )
        if oid == "oil_barrel":
            kind = "barrel"
        props.append(
            {
                "id": str(obj.get("id") or f"obj_{idx}"),
                "kind": kind,
                "name": str(obj.get("name") or oid),
                "description": str(obj.get("description") or ""),
                "x": slot[0],
                "y": slot[1],
                "interactive": True,
                "used": bool(obj.get("used", False)),
            }
        )

    # 2. Biome accent props (visual flavor & spatial landmarks)
    biome_props: Dict[str, List[Tuple[str, str, Tuple[int, int]]]] = {
        "sanctum": [
            ("brazier", "กระถางไฟสีม่วง", (3, 1)),
            ("brazier", "กระถางไฟสีม่วง", (6, 1)),
            ("altar", "แท่นบูชามืด", (4, 3)),
        ],
        "bridge": [
            ("crate", "ลังสินค้าเปียกน้ำ", (5, 2)),
            ("brazier", "โคมยามสะพาน", (2, 1)),
        ],
        "crypt": [
            ("sarcophagus", "โลงหินโบราณ", (4, 1)),
            ("brazier", "คบไฟวิญญาณเขียว", (5, 6)),
        ],
        "forest": [
            ("shrub", "พุ่มไม้หนาม", (3, 4)),
            ("crate", "ซากเกวียนเก่า", (6, 5)),
        ],
        "camp": [
            ("campfire", "กองไฟค่าย", (4, 4)),
            ("barrel", "ถังเสบียง", (5, 2)),
        ],
        "tavern": [
            ("table", "โต๊ะไม้โรงเตี๊ยม", (4, 2)),
            ("barrel", "ถังเบียร์", (5, 5)),
        ],
        "town": [
            ("fountain", "น้ำพุกลางเมือง", (4, 3)),
            ("crate", "ลังตลาด", (5, 2)),
        ],
        "dungeon": [
            ("brazier", "กระถางไฟเก่า", (4, 2)),
            ("barrel", "ถังไม้ผุ", (5, 5)),
        ],
    }

    for p_idx, (kind, name, pref_xy) in enumerate(biome_props.get(biome, biome_props["dungeon"])):
        slot = _pick_free_tile(terrain, used_tiles, [pref_xy, (4, 4), (5, 3), (3, 3), (6, 4)])
        if not slot:
            continue
        used_tiles.add(slot)
        props.append(
            {
                "id": f"prop_{biome}_{p_idx}",
                "kind": kind,
                "name": name,
                "description": "",
                "x": slot[0],
                "y": slot[1],
                "interactive": False,
                "used": False,
            }
        )

    return props


def _all_combatants(combat_state: Dict[str, Any]) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    pc = combat_state.get("player_combatant")
    if isinstance(pc, dict):
        out.append(pc)
    for pool in ("companions", "enemies"):
        for c in combat_state.get(pool) or []:
            if isinstance(c, dict):
                out.append(c)
    return out


def _living_occupied(
    combat_state: Dict[str, Any],
    exclude_id: Optional[str] = None,
) -> Dict[Tuple[int, int], str]:
    bm = combat_state.get("battlemap") or {}
    positions = bm.get("positions") or {}
    occupied: Dict[Tuple[int, int], str] = {}
    for c in _all_combatants(combat_state):
        cid = str(c.get("id") or "")
        if not cid or cid == exclude_id:
            continue
        if int((c.get("hp") or {}).get("current", 0) or 0) <= 0:
            continue
        pos = positions.get(cid)
        if isinstance(pos, dict) and "x" in pos and "y" in pos:
            occupied[(int(pos["x"]), int(pos["y"]))] = cid
    return occupied


def init_battlemap(
    combat_state: Dict[str, Any],
    world_state: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Generate and attach combat_state['battlemap'] for the current room."""
    room: Optional[Dict[str, Any]] = None
    if isinstance(world_state, dict):
        import dungeon_manager
        room = dungeon_manager.get_current_room(world_state)

    room_id = str((room or {}).get("id") or (world_state or {}).get("current_location") or "arena")
    hazards = list(combat_state.get("room_hazards") or (room or {}).get("hazards") or [])
    biome = detect_biome(room)
    terrain = _generate_terrain(biome, hazards, room_id)

    positions: Dict[str, Dict[str, int]] = {}
    taken: Set[Tuple[int, int]] = set()

    # Player spawn on left center lane
    p_pref = [(1, 3), (1, 4), (2, 3), (2, 4), (1, 2), (1, 5)]
    p_slot = _pick_free_tile(terrain, taken, p_pref) or (1, 3)
    positions["player"] = {"x": p_slot[0], "y": p_slot[1]}
    taken.add(p_slot)

    # Companions flank player
    ally_prefs = [(1, 4), (1, 2), (2, 2), (2, 5), (1, 5), (1, 1)]
    for idx, comp in enumerate(combat_state.get("companions") or []):
        if not isinstance(comp, dict) or not comp.get("id"):
            continue
        cid = str(comp["id"])
        prefs = ally_prefs[idx:] + ally_prefs[:idx]
        slot = _pick_free_tile(terrain, taken, prefs) or (1, 4)
        positions[cid] = {"x": slot[0], "y": slot[1]}
        taken.add(slot)

    # Enemies spawn across the right lane
    enemy_prefs = [(7, 3), (7, 4), (8, 2), (8, 5), (7, 2), (7, 5), (8, 3), (8, 4)]
    for idx, enemy in enumerate(combat_state.get("enemies") or []):
        if not isinstance(enemy, dict) or not enemy.get("id"):
            continue
        eid = str(enemy["id"])
        prefs = enemy_prefs[idx:] + enemy_prefs[:idx]
        slot = _pick_free_tile(terrain, taken, prefs) or (7, 3)
        positions[eid] = {"x": slot[0], "y": slot[1]}
        taken.add(slot)

    props = _generate_props(room, biome, terrain, taken)

    battlemap: Dict[str, Any] = {
        "width": GRID_WIDTH,
        "height": GRID_HEIGHT,
        "tile_feet": TILE_FEET,
        "biome": biome,
        "biome_label_th": BIOME_META_TH.get(biome, BIOME_META_TH["dungeon"]),
        "terrain": terrain,
        "props": props,
        "positions": positions,
    }
    combat_state["battlemap"] = battlemap
    combat_state.setdefault("movement_used_ft", 0)
    sync_battlemap_state(combat_state)
    return battlemap


def sync_battlemap_state(combat_state: Dict[str, Any]) -> None:
    """Ensure every combatant has a valid tile and sync `has_high_ground` from terrain."""
    bm = combat_state.get("battlemap")
    if not isinstance(bm, dict):
        return
    terrain = bm.get("terrain")
    if not isinstance(terrain, list) or len(terrain) != GRID_HEIGHT:
        return
    positions = bm.setdefault("positions", {})
    taken: Set[Tuple[int, int]] = set()

    for c in _all_combatants(combat_state):
        cid = str(c.get("id") or "")
        if not cid:
            continue
        pos = positions.get(cid)
        valid = (
            isinstance(pos, dict)
            and isinstance(pos.get("x"), int)
            and isinstance(pos.get("y"), int)
            and _in_bounds(pos["x"], pos["y"])
        )
        if not valid:
            is_enemy = c.get("side") == "enemy"
            prefs = [(7, 3), (7, 4), (8, 3)] if is_enemy else [(1, 3), (1, 4), (2, 3)]
            slot = _pick_free_tile(terrain, taken, prefs) or ((7, 3) if is_enemy else (1, 3))
            pos = {"x": slot[0], "y": slot[1]}
            positions[cid] = pos
        x, y = int(pos["x"]), int(pos["y"])
        taken.add((x, y))
        c["has_high_ground"] = (terrain[y][x] == "high_ground")


def get_reachable_tiles(
    combat_state: Dict[str, Any],
    entity_id: str,
    max_feet: int,
) -> List[Dict[str, int]]:
    """Dijkstra BFS returning all reachable tiles within max_feet for entity_id."""
    bm = combat_state.get("battlemap")
    if not isinstance(bm, dict) or max_feet < TILE_FEET:
        return []
    terrain = bm.get("terrain")
    positions = bm.get("positions") or {}
    start_pos = positions.get(entity_id)
    if not isinstance(terrain, list) or not isinstance(start_pos, dict):
        return []

    sx, sy = int(start_pos["x"]), int(start_pos["y"])
    occupied = _living_occupied(combat_state, exclude_id=entity_id)

    best_cost: Dict[Tuple[int, int], int] = {(sx, sy): 0}
    queue: deque[Tuple[int, int, int]] = deque([(sx, sy, 0)])

    while queue:
        cx, cy, cost = queue.popleft()
        if cost > best_cost.get((cx, cy), 9999):
            continue
        for dx, dy in _NEIGHBORS_8:
            nx, ny = cx + dx, cy + dy
            if not _in_bounds(nx, ny):
                continue
            tile = terrain[ny][nx]
            if tile in BLOCKING_TERRAIN:
                continue
            if (nx, ny) in occupied:
                continue
            step_cost = TILE_FEET * 2 if tile in DIFFICULT_TERRAIN else TILE_FEET
            new_cost = cost + step_cost
            if new_cost <= max_feet and new_cost < best_cost.get((nx, ny), 9999):
                best_cost[(nx, ny)] = new_cost
                queue.append((nx, ny, new_cost))

    reachable: List[Dict[str, int]] = []
    for (tx, ty), tcost in sorted(best_cost.items(), key=lambda kv: (kv[1], kv[0][1], kv[0][0])):
        if (tx, ty) == (sx, sy):
            continue
        reachable.append({"x": tx, "y": ty, "cost_ft": tcost})
    return reachable


def player_speed_ft(player: Dict[str, Any]) -> int:
    import character_creator
    key = str(player.get("race") or "").strip().lower().replace("-", "_").replace(" ", "_")
    race = character_creator._load_catalog("races_catalog.json").get(key) or {}
    return int(race.get("speed") or 30) + (10 if "mobile" in (player.get("feats") or []) else 0)


def approach_for_attack(
    cs: Optional[Dict[str, Any]],
    actor: Dict[str, Any],
    target: Dict[str, Any],
    attack: Dict[str, Any],
    *,
    movement_ft: Optional[int] = None,
    advance: bool = False,
) -> bool:
    """Enter weapon range at minimum cost. Only AI can advance on a failed approach."""
    bm = (cs or {}).get("battlemap")
    if not isinstance(bm, dict):
        return True  # Abstract combat without a grid.
    actor_id = str(actor.get("id"))
    positions = bm.get("positions") or {}
    # Loaded saves may predate a spawn or have re-keyed combatants.
    if actor_id not in positions or str(target.get("id")) not in positions:
        sync_battlemap_state(cs)
        positions = bm.get("positions") or {}
    origin = positions.get(actor_id)
    dest = positions.get(str(target.get("id")))
    if not origin or not dest:
        return False
    # Unspecified ranged weapons cover this 10x8 arena.
    distance_limit = (attack.get("range_ft") or GRID_WIDTH * TILE_FEET
                      if is_ranged_attack(attack) else attack.get("reach_ft") or TILE_FEET)

    def distance(tile):
        return TILE_FEET * max(abs(dest["x"] - tile["x"]), abs(dest["y"] - tile["y"]))

    if distance(origin) <= distance_limit:
        return True
    if _get_condition_set(actor) & {"stunned", "held", "paralyzed", "sleeping", "restrained", "grappled"}:
        return False
    if movement_ft is None and actor_id == "player":
        speed = player_speed_ft(actor.get("_player_state") or actor)
        movement_ft = max(0, speed - int(cs.get("movement_used_ft") or 0))
    if movement_ft is None:
        used = (cs.get("companion_movement_used_ft") or {}).get(actor_id, 0)
        movement_ft = max(0, 30 - int(used or 0))
    tiles = get_reachable_tiles(cs, actor_id, movement_ft)
    # At equal path cost prefer staying in the target's lane.
    goal = min((t for t in tiles if distance(t) <= distance_limit),
               key=lambda t: (t["cost_ft"], abs(t["y"] - dest["y"]), abs(t["x"] - dest["x"])),
               default=None)
    if goal:
        return move_combatant(cs, actor_id, goal["x"], goal["y"], movement_ft)["ok"]
    if advance and tiles:
        closest = min(tiles, key=distance)
        if distance(closest) < distance(origin):
            move_combatant(cs, actor_id, closest["x"], closest["y"], movement_ft)
    return False


def move_combatant(
    combat_state: Dict[str, Any],
    entity_id: str,
    target_x: int,
    target_y: int,
    max_feet: int,
) -> Dict[str, Any]:
    """Move entity_id to (target_x, target_y) if reachable within max_feet."""
    bm = combat_state.get("battlemap")
    if not isinstance(bm, dict):
        return {"ok": False, "reason": "ยังไม่มีแผนที่การต่อสู้"}
    if not _in_bounds(target_x, target_y):
        return {"ok": False, "reason": "ตำแหน่งอยู่นอกขอบเขตแผนที่"}

    terrain = bm.get("terrain") or []
    tile = terrain[target_y][target_x]
    if tile in BLOCKING_TERRAIN:
        return {"ok": False, "reason": "ไม่สามารถเดินเข้าไปในช่องสิ่งกีดขวางหรือเหวได้"}

    occupied = _living_occupied(combat_state, exclude_id=entity_id)
    if (target_x, target_y) in occupied:
        return {"ok": False, "reason": "มีตัวละครอื่นยืนอยู่ในช่องนั้นแล้ว"}

    reachable = get_reachable_tiles(combat_state, entity_id, max_feet)
    match = next((t for t in reachable if t["x"] == target_x and t["y"] == target_y), None)
    if not match:
        return {"ok": False, "reason": "ระยะเดินไม่พอสำหรับช่องนี้"}

    bm["positions"][entity_id] = {"x": target_x, "y": target_y}
    if entity_id == "player":
        combat_state["movement_used_ft"] = int(combat_state.get("movement_used_ft", 0) or 0) + match["cost_ft"]
    elif any(str(c.get("id")) == entity_id for c in combat_state.get("companions") or []):
        comp_mv = combat_state.setdefault("companion_movement_used_ft", {})
        comp_mv[str(entity_id)] = int(comp_mv.get(str(entity_id), 0) or 0) + match["cost_ft"]
    sync_battlemap_state(combat_state)

    high_ground = (tile == "high_ground")
    return {
        "ok": True,
        "entity_id": entity_id,
        "x": target_x,
        "y": target_y,
        "cost_ft": match["cost_ft"],
        "tile": tile,
        "has_high_ground": high_ground,
    }


def push_entity_away(
    combat_state: Dict[str, Any],
    pusher_id: str,
    target_id: str,
    tiles: int = 1,
) -> Dict[str, Any]:
    """Push target_id away from pusher_id on the battlemap grid; detects chasm pushes."""
    bm = combat_state.get("battlemap")
    if not isinstance(bm, dict):
        return {"moved": False, "pushed_into_chasm": False, "blocked": False}
    positions = bm.get("positions") or {}
    terrain = bm.get("terrain") or []
    p_pos = positions.get(pusher_id)
    t_pos = positions.get(target_id)
    if not isinstance(p_pos, dict) or not isinstance(t_pos, dict):
        return {"moved": False, "pushed_into_chasm": False, "blocked": False}

    raw_dx = int(t_pos["x"]) - int(p_pos["x"])
    raw_dy = int(t_pos["y"]) - int(p_pos["y"])
    step_x = 0 if raw_dx == 0 else (1 if raw_dx > 0 else -1)
    step_y = 0 if raw_dy == 0 else (1 if raw_dy > 0 else -1)
    if step_x == 0 and step_y == 0:
        step_x = 1

    occupied = _living_occupied(combat_state, exclude_id=target_id)
    cur_x, cur_y = int(t_pos["x"]), int(t_pos["y"])
    moved = False
    for _ in range(max(1, tiles)):
        nx, ny = cur_x + step_x, cur_y + step_y
        if not _in_bounds(nx, ny):
            return {
                "moved": moved,
                "x": cur_x,
                "y": cur_y,
                "pushed_into_chasm": False,
                "blocked": True,
            }
        tile = terrain[ny][nx]
        if tile == "chasm":
            positions[target_id] = {"x": nx, "y": ny}
            return {
                "moved": True,
                "x": nx,
                "y": ny,
                "pushed_into_chasm": True,
                "blocked": False,
            }
        if tile in ("wall", "pillar") or (nx, ny) in occupied:
            return {
                "moved": moved,
                "x": cur_x,
                "y": cur_y,
                "pushed_into_chasm": False,
                "blocked": True,
            }
        cur_x, cur_y = nx, ny
        moved = True

    positions[target_id] = {"x": cur_x, "y": cur_y}
    sync_battlemap_state(combat_state)
    return {
        "moved": moved,
        "x": cur_x,
        "y": cur_y,
        "pushed_into_chasm": False,
        "blocked": False,
    }


def step_ai_toward_target(
    combat_state: Dict[str, Any],
    actor_id: str,
    target_id: str,
    max_steps: int = 2,
) -> Optional[Dict[str, Any]]:
    """Move an AI combatant up to `max_steps` tiles closer to `target_id` (stops adjacent)."""
    bm = combat_state.get("battlemap")
    if not isinstance(bm, dict):
        return None
    positions = bm.get("positions") or {}
    terrain = bm.get("terrain") or []
    a_pos = positions.get(actor_id)
    t_pos = positions.get(target_id)
    if not isinstance(a_pos, dict) or not isinstance(t_pos, dict):
        return None

    ax, ay = int(a_pos["x"]), int(a_pos["y"])
    tx, ty = int(t_pos["x"]), int(t_pos["y"])
    occupied = _living_occupied(combat_state, exclude_id=actor_id)
    moved = False

    for _ in range(max(0, max_steps)):
        cur_dist = max(abs(tx - ax), abs(ty - ay))
        if cur_dist <= 1:
            break
        best: Optional[Tuple[int, int]] = None
        best_dist = cur_dist
        for dx, dy in _NEIGHBORS_8:
            nx, ny = ax + dx, ay + dy
            if not _in_bounds(nx, ny):
                continue
            if terrain[ny][nx] in BLOCKING_TERRAIN:
                continue
            if (nx, ny) in occupied:
                continue
            d = max(abs(tx - nx), abs(ty - ny))
            # Prefer stepping strictly closer; prefer high ground on tie
            if d < best_dist or (d == best_dist and terrain[ny][nx] == "high_ground" and terrain[ay][ax] != "high_ground"):
                best_dist = d
                best = (nx, ny)
        if not best:
            break
        ax, ay = best
        moved = True

    if not moved:
        return None
    positions[actor_id] = {"x": ax, "y": ay}
    sync_battlemap_state(combat_state)
    return {"actor_id": actor_id, "x": ax, "y": ay}
