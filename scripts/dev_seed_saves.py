"""
scripts/dev_seed_saves.py — Seed isolated temporary save presets for Phase 1B /start screenshot review.

Never touches real saves in c:\\DnD\\saves, c:\\DnD\\world_saves, or c:\\DnD\\save_backups!
Creates 3 presets under c:\\DnD\\.dev_seed_saves (gitignored):
  1. multi  : 3 saves (newest 'Valeros' has pending_narration -> shows pending badge,
              plus 'Ezren' and 'Kyra' so 'ดูเซฟทั้งหมด (3)' can also be tested)
  2. empty  : 0 saves (empty saves/ and world_saves/ directories)
  3. single : 1 save ('Valeros' clean save without pending_narration)

Usage:
  python -X utf8 scripts/dev_seed_saves.py
  python -X utf8 scripts/dev_seed_saves.py --out-dir C:\\temp\\dnd_seed
"""

import argparse
import os
import shutil
import sys
import time
from typing import Any, Dict

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import character_creator
import paths
import state_manager


def _write_save_into_preset(
    preset_root: str,
    char_name: str,
    player_state: Dict[str, Any],
    world_state: Dict[str, Any],
    mtime_epoch: float,
) -> None:
    saves_dir = os.path.join(preset_root, "saves")
    world_dir = os.path.join(preset_root, "world_saves")
    backup_dir = os.path.join(preset_root, "save_backups")
    os.makedirs(saves_dir, exist_ok=True)
    os.makedirs(world_dir, exist_ok=True)
    os.makedirs(backup_dir, exist_ok=True)

    orig_s, orig_w, orig_b = state_manager.SAVES_DIR, state_manager.WORLD_SAVES_DIR, state_manager.BACKUP_DIR
    try:
        state_manager.SAVES_DIR = saves_dir
        state_manager.WORLD_SAVES_DIR = world_dir
        state_manager.BACKUP_DIR = backup_dir
        state_manager.save_character(char_name, player_state)
        state_manager.save_world(char_name, world_state)
    finally:
        state_manager.SAVES_DIR = orig_s
        state_manager.WORLD_SAVES_DIR = orig_w
        state_manager.BACKUP_DIR = orig_b

    c_path = os.path.join(saves_dir, f"{char_name}.json")
    w_path = os.path.join(world_dir, f"{char_name}_world.json")
    os.utime(c_path, (mtime_epoch, mtime_epoch))
    os.utime(w_path, (mtime_epoch, mtime_epoch))


def seed_all_presets(base_out_dir: str) -> Dict[str, str]:
    real_saves = os.path.abspath(os.path.join(paths.BASE_DIR, "saves"))
    target_abs = os.path.abspath(base_out_dir)
    if target_abs == os.path.abspath(paths.BASE_DIR) or target_abs == real_saves:
        raise ValueError("Refusing to overwrite repository root or real saves/ directory!")

    if os.path.exists(target_abs):
        shutil.rmtree(target_abs)

    now = time.time()
    presets: Dict[str, str] = {}

    # ── Preset 1: multi (3 saves, newest has pending_narration) ───────────────
    multi_dir = os.path.join(target_abs, "multi")
    presets["multi"] = multi_dir

    valeros = character_creator.create_character(
        name="Valeros",
        race="Human",
        class_name="Fighter",
        background="Folk Hero",
        stats={"STR": 15, "DEX": 13, "CON": 14, "INT": 10, "WIS": 12, "CHA": 8},
        fighting_style="defence",
    )
    state_manager.award_xp(350, valeros)
    state_manager.apply_level_up(valeros)
    valeros["currency"] = {"gp": 150, "sp": 5, "cp": 30}
    valeros["gold"] = 150
    world_valeros = {
        "schema_version": 4,
        "character_name": "Valeros",
        "current_location": "town_riverside",
        "visited_rooms": ["town_riverside", "forest_edge"],
        "cleared_rooms": ["forest_edge"],
        "dynamic_rooms": {},
        "game_time": {"day": 2, "period": "afternoon", "steps_since_period_start": 1},
        "pending_narration": {
            "user_input": "[Persuasion] พูดคุยสอบถามข่าวลือจาก Innkeeper Mira",
            "roll_result": "[System: Persuasion Check (CHA) — Rolled 16 (total 16) vs DC 13 -> SUCCESS]",
        },
    }
    _write_save_into_preset(multi_dir, "Valeros", valeros, world_valeros, mtime_epoch=now - 180)

    ezren = character_creator.create_character(
        name="Ezren",
        race="Elf",
        class_name="Wizard",
        background="Sage",
        stats={"STR": 8, "DEX": 14, "CON": 14, "INT": 15, "WIS": 12, "CHA": 10},
    )
    state_manager.award_xp(950, ezren)
    while state_manager.check_level_up(ezren):
        state_manager.apply_level_up(ezren)
    ezren["currency"] = {"gp": 85, "sp": 0, "cp": 0}
    ezren["gold"] = 85
    world_ezren = {
        "schema_version": 4,
        "character_name": "Ezren",
        "current_location": "forest_clearing",
        "visited_rooms": ["town_riverside", "forest_edge", "forest_clearing"],
        "cleared_rooms": ["forest_edge"],
        "dynamic_rooms": {},
        "game_time": {"day": 4, "period": "evening", "steps_since_period_start": 2},
    }
    _write_save_into_preset(multi_dir, "Ezren", ezren, world_ezren, mtime_epoch=now - 7200)

    kyra = character_creator.create_character(
        name="Kyra",
        race="Human",
        class_name="Cleric",
        background="Acolyte",
        stats={"STR": 12, "DEX": 10, "CON": 14, "INT": 10, "WIS": 15, "CHA": 12},
    )
    world_kyra = {
        "schema_version": 4,
        "character_name": "Kyra",
        "current_location": "town_riverside",
        "visited_rooms": ["town_riverside"],
        "cleared_rooms": [],
        "dynamic_rooms": {},
        "game_time": {"day": 1, "period": "morning", "steps_since_period_start": 0},
    }
    _write_save_into_preset(multi_dir, "Kyra", kyra, world_kyra, mtime_epoch=now - 86400)

    # ── Preset 2: empty (0 saves) ─────────────────────────────────────────────
    empty_dir = os.path.join(target_abs, "empty")
    os.makedirs(os.path.join(empty_dir, "saves"), exist_ok=True)
    os.makedirs(os.path.join(empty_dir, "world_saves"), exist_ok=True)
    os.makedirs(os.path.join(empty_dir, "save_backups"), exist_ok=True)
    presets["empty"] = empty_dir

    # ── Preset 3: single (1 clean save without pending_narration) ─────────────
    single_dir = os.path.join(target_abs, "single")
    presets["single"] = single_dir
    valeros_clean = character_creator.create_character(
        name="Valeros",
        race="Human",
        class_name="Fighter",
        background="Folk Hero",
        stats={"STR": 15, "DEX": 13, "CON": 14, "INT": 10, "WIS": 12, "CHA": 8},
        fighting_style="defence",
    )
    world_clean = {
        "schema_version": 4,
        "character_name": "Valeros",
        "current_location": "town_riverside",
        "visited_rooms": ["town_riverside"],
        "cleared_rooms": [],
        "dynamic_rooms": {},
        "game_time": {"day": 1, "period": "morning", "steps_since_period_start": 0},
    }
    _write_save_into_preset(single_dir, "Valeros", valeros_clean, world_clean, mtime_epoch=now - 300)

    return presets


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed isolated temporary save folders for UI review.")
    parser.add_argument(
        "--out-dir",
        default=os.path.join(paths.BASE_DIR, ".dev_seed_saves"),
        help="Base output folder (default: <repo>/.dev_seed_saves)",
    )
    args = parser.parse_args()

    presets = seed_all_presets(args.out_dir)
    print("Seeded isolated temporary save presets (real saves/ untouched):")
    for key, path in presets.items():
        s_cnt = len([f for f in os.listdir(os.path.join(path, "saves")) if f.endswith(".json")])
        print(f"  - {key:6s}: {path} ({s_cnt} save file(s))")


if __name__ == "__main__":
    main()
