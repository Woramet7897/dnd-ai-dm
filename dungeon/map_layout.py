"""
dungeon/map_layout.py — Compass-grid world node map layout with Fog of War.

Builds a deterministic, collision-free node-and-edge graph covering ALL rooms
(static town/wilderness/dungeon rooms + LLM-created dynamic_rooms) for the
offline SVG World Node Map on /travel.

Architecture rule: NEVER import dungeon_manager at module top level.
Import dungeon_manager inside functions to avoid circular imports.
"""

from collections import deque
from typing import Any, Dict, List, Optional, Set, Tuple

_DIRECTION_DELTAS: Dict[str, Tuple[int, int]] = {
    "north": (0, -1),
    "south": (0, 1),
    "east": (1, 0),
    "west": (-1, 0),
}

_DIRECTION_ORDER = ("north", "east", "south", "west")

_ROOM_TYPE_LABELS_TH: Dict[str, str] = {
    "town": "เมือง",
    "wilderness": "ป่า / กลางแจ้ง",
    "dungeon": "ดันเจี้ยน",
}

_STEP_X = 206
_STEP_Y = 108
_PAD_X = 114
_PAD_Y = 66


def _collect_quest_targets(world_state: Dict[str, Any]) -> Dict[str, List[str]]:
    """Return {room_id: [quest_title, ...]} for active/accepted quests targeting a room."""
    targets: Dict[str, List[str]] = {}

    def _add(room_id: Any, title: Any) -> None:
        if not room_id or not isinstance(room_id, str):
            return
        rid = room_id.strip()
        if not rid:
            return
        label = str(title or "ภารกิจ").strip() or "ภารกิจ"
        bucket = targets.setdefault(rid, [])
        if label not in bucket:
            bucket.append(label)

    nb = world_state.get("notice_board")
    if isinstance(nb, dict):
        for entry in nb.get("entries") or []:
            if not isinstance(entry, dict):
                continue
            if entry.get("status") == "accepted":
                _add(entry.get("target_room_id"), entry.get("title"))

    for list_key in ("quests", "active_quests"):
        q_list = world_state.get(list_key)
        if not isinstance(q_list, list):
            continue
        for q in q_list:
            if not isinstance(q, dict):
                continue
            status = str(q.get("status") or "active").lower()
            if status in ("active", "accepted", "in_progress"):
                _add(q.get("target_room_id") or q.get("location_id"), q.get("title") or q.get("name"))

    return targets


def _spiral_free_slot(
    desired: Tuple[int, int],
    occupied: Set[Tuple[int, int]],
) -> Tuple[int, int]:
    """Find the nearest unoccupied integer grid cell around `desired`."""
    if desired not in occupied:
        return desired
    bx, by = desired
    for radius in range(1, 20):
        for dy in range(-radius, radius + 1):
            for dx in range(-radius, radius + 1):
                if max(abs(dx), abs(dy)) != radius:
                    continue
                cand = (bx + dx, by + dy)
                if cand not in occupied:
                    return cand
    return (bx + len(occupied) + 1, by)


def build_world_map_graph(world_state: Dict[str, Any]) -> Dict[str, Any]:
    """
    Build a compass-oriented node-and-edge graph of the world centered on the current room.

    Visibility (Fog of War):
      - "visited":  in visited_rooms (always includes current_location)
      - "adjacent": unvisited room directly connected by an exit from any visited room
      - "rumored":  unvisited room targeted by an active quest (even if not yet adjacent)

    Deep unvisited rooms with no connection to visited rooms and no active quest are omitted.
    """
    import dungeon_manager

    if not isinstance(world_state, dict):
        return {
            "current_room_id": "",
            "width": 320,
            "height": 200,
            "grid_cols": 1,
            "grid_rows": 1,
            "nodes": [],
            "edges": [],
        }

    static_rooms = dungeon_manager._load_static_catalog() or {}
    dynamic_rooms = world_state.get("dynamic_rooms") or {}
    all_rooms: Dict[str, Dict[str, Any]] = {}
    for rid, rdata in static_rooms.items():
        if isinstance(rdata, dict):
            all_rooms[str(rid)] = rdata
    for rid, rdata in dynamic_rooms.items():
        if isinstance(rdata, dict):
            all_rooms[str(rid)] = rdata

    cur_id = str(world_state.get("current_location") or "")
    if not cur_id and all_rooms:
        cur_id = next(iter(all_rooms.keys()))

    visited_set: Set[str] = {str(r) for r in (world_state.get("visited_rooms") or []) if r}
    if cur_id:
        visited_set.add(cur_id)
    cleared_set: Set[str] = {str(r) for r in (world_state.get("cleared_rooms") or []) if r}
    quest_targets = _collect_quest_targets(world_state)

    # Direct exits from the current room (authoritative for click-to-travel)
    cur_room = all_rooms.get(cur_id) or {}
    cur_exits_raw = cur_room.get("exits") if isinstance(cur_room.get("exits"), dict) else {}
    direct_dir_by_target: Dict[str, str] = {}
    for d in _DIRECTION_ORDER:
        dest = cur_exits_raw.get(d)
        if dest and str(dest) in all_rooms:
            direct_dir_by_target[str(dest)] = d

    # BFS over ALL rooms first so compass coordinates are stable relative to current room
    coords: Dict[str, Tuple[int, int]] = {}
    occupied: Set[Tuple[int, int]] = set()
    if cur_id and cur_id in all_rooms:
        coords[cur_id] = (0, 0)
        occupied.add((0, 0))
        q: deque[str] = deque([cur_id])
        while q:
            rid = q.popleft()
            rx, ry = coords[rid]
            exits = (all_rooms.get(rid) or {}).get("exits") or {}
            if not isinstance(exits, dict):
                continue
            for d in _DIRECTION_ORDER:
                dest = exits.get(d)
                if not dest:
                    continue
                dest_id = str(dest)
                if dest_id not in all_rooms or dest_id in coords:
                    continue
                dx, dy = _DIRECTION_DELTAS[d]
                slot = _spiral_free_slot((rx + dx, ry + dy), occupied)
                coords[dest_id] = slot
                occupied.add(slot)
                q.append(dest_id)

    # Determine Fog-of-War visible room IDs
    adjacent_set: Set[str] = set()
    for v_rid in visited_set:
        v_room = all_rooms.get(v_rid) or {}
        exits = v_room.get("exits") or {}
        if not isinstance(exits, dict):
            continue
        for d in _DIRECTION_ORDER:
            dest = exits.get(d)
            if dest and str(dest) in all_rooms and str(dest) not in visited_set:
                adjacent_set.add(str(dest))

    rumored_set: Set[str] = {
        rid for rid in quest_targets.keys()
        if rid in all_rooms and rid not in visited_set and rid not in adjacent_set
    }

    visible_ids: Set[str] = set(visited_set & set(all_rooms.keys())) | adjacent_set | rumored_set
    if cur_id in all_rooms:
        visible_ids.add(cur_id)

    # Assign coordinates to any disconnected visible rooms (e.g., teleported/dynamic/rumored)
    if visible_ids:
        max_existing_x = max((c[0] for c in coords.values()), default=0)
        base_y = 0
        for rid in sorted(visible_ids):
            if rid not in coords:
                slot = _spiral_free_slot((max_existing_x + 2, base_y), occupied)
                coords[rid] = slot
                occupied.add(slot)
                base_y += 1

    if not visible_ids:
        return {
            "current_room_id": cur_id,
            "width": 320,
            "height": 200,
            "grid_cols": 1,
            "grid_rows": 1,
            "nodes": [],
            "edges": [],
        }

    # Normalize visible grid coordinates to start at (0, 0)
    vis_coords = {rid: coords[rid] for rid in visible_ids}
    min_gx = min(c[0] for c in vis_coords.values())
    min_gy = min(c[1] for c in vis_coords.values())
    max_gx = max(c[0] for c in vis_coords.values())
    max_gy = max(c[1] for c in vis_coords.values())

    grid_cols = max_gx - min_gx + 1
    grid_rows = max_gy - min_gy + 1
    width = max(360, _PAD_X * 2 + (grid_cols - 1) * _STEP_X)
    height = max(220, _PAD_Y * 2 + (grid_rows - 1) * _STEP_Y)

    nodes: List[Dict[str, Any]] = []
    node_pos: Dict[str, Tuple[int, int]] = {}
    for rid in sorted(visible_ids):
        r_obj = all_rooms[rid]
        gx = vis_coords[rid][0] - min_gx
        gy = vis_coords[rid][1] - min_gy
        px = _PAD_X + gx * _STEP_X
        py = _PAD_Y + gy * _STEP_Y
        node_pos[rid] = (px, py)

        r_type = str(r_obj.get("type") or "wilderness")
        r_safe = bool(r_obj.get("is_safe", r_type == "town"))
        if rid in visited_set:
            visibility = "visited"
        elif rid in adjacent_set:
            visibility = "adjacent"
        else:
            visibility = "rumored"

        q_titles = quest_targets.get(rid, [])
        nodes.append(
            {
                "room_id": rid,
                "name": str(r_obj.get("name") or rid.replace("_", " ").title()),
                "room_type": r_type,
                "room_type_th": _ROOM_TYPE_LABELS_TH.get(r_type, r_type),
                "visibility": visibility,
                "is_current": (rid == cur_id),
                "is_safe": r_safe,
                "is_cleared": (rid in cleared_set),
                "is_dynamic": (rid in dynamic_rooms),
                "has_quest": bool(q_titles),
                "quest_titles": q_titles,
                "direction_from_current": direct_dir_by_target.get(rid),
                "gx": gx,
                "gy": gy,
                "x": px,
                "y": py,
            }
        )

    # Sort so current node draws on top
    nodes.sort(key=lambda n: (1 if n["is_current"] else 0, n["gy"], n["gx"]))

    # Deduplicated undirected edges between visible rooms
    seen_pairs: Set[Tuple[str, str]] = set()
    edges: List[Dict[str, Any]] = []
    for rid in sorted(visible_ids):
        r_obj = all_rooms[rid]
        exits = r_obj.get("exits") or {}
        if not isinstance(exits, dict):
            continue
        for d in _DIRECTION_ORDER:
            dest = exits.get(d)
            if not dest:
                continue
            dest_id = str(dest)
            if dest_id not in visible_ids or dest_id == rid:
                continue
            pair = (rid, dest_id) if rid < dest_id else (dest_id, rid)
            if pair in seen_pairs:
                continue
            seen_pairs.add(pair)

            is_direct = (rid == cur_id and dest_id in direct_dir_by_target) or (
                dest_id == cur_id and rid in direct_dir_by_target
            )
            direction_from_cur: Optional[str] = None
            if is_direct:
                other = dest_id if rid == cur_id else rid
                direction_from_cur = direct_dir_by_target.get(other)

            a_id, b_id = pair
            edges.append(
                {
                    "from_room_id": a_id,
                    "to_room_id": b_id,
                    "x1": node_pos[a_id][0],
                    "y1": node_pos[a_id][1],
                    "x2": node_pos[b_id][0],
                    "y2": node_pos[b_id][1],
                    "is_direct_from_current": is_direct,
                    "direction_from_current": direction_from_cur,
                    "is_explored": (a_id in visited_set and b_id in visited_set),
                }
            )

    # Draw explored/direct edges on top of faint edges
    edges.sort(key=lambda e: (1 if e["is_direct_from_current"] else 0, 1 if e["is_explored"] else 0))

    return {
        "current_room_id": cur_id,
        "width": width,
        "height": height,
        "grid_cols": grid_cols,
        "grid_rows": grid_rows,
        "nodes": nodes,
        "edges": edges,
    }
