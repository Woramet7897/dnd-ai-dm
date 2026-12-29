"""
llm/prompts.py — Tiered system prompt construction (Tiers 0-4), token budget enforcement,
history window formatting, and action suggestion / single-pass JSON parsing.
"""

import json
import logging
import re
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger("llm_handler")

DEFAULT_NUM_CTX = 4096
MAX_PROMPT_RATIO = 0.70

CONDENSED_RULESET = """
D&D 5e Rules Cheat-Sheet for DM Narration:
- Ability Checks & Skills: d20 + modifier + proficiency (if proficient) vs DC. Nat 20 is a critical success; Nat 1 is a critical failure.
- Saving Throws: Triggered by spells, traps, or hazards. Death saves: 3 successes stabilize, 3 failures result in death.
- Combat & Damage: Attacks compare d20 + attack bonus vs Target AC. Hits deal rolled damage. Critical hits double damage dice.
- Concentration: When taking damage while concentrating on a spell, must succeed on a Constitution save or lose concentration.
- Downed / 0 HP: At 0 HP, character falls unconscious and makes death saves. Healing restores consciousness immediately.
- Role of the DM: You narrate the world, NPCs, and outcomes of checks/combat. Do NOT invent or recalculate numerical results; obey System Roll/Round Results exactly.
""".strip()

DEFAULT_ACTION_SUGGESTIONS: List[str] = [
    "โจมตีศัตรูที่ใกล้ที่สุด",
    "ตั้งท่าป้องกัน (Dodge)",
    "สำรวจหาจุดได้เปรียบ",
]

SUGGESTIONS_EMPTY_NOTICE: str = "ไม่มีตัวเลือกแนะนำ พิมพ์เองได้"

SUGGESTIONS_DIRECTIVE: str = (
    "\n\n[Action Suggestions Directive]\n"
    "In exploration scenes (out of combat), guide the player by concluding with clear points of interest or questions about their next move.\n"
    "At the very end of your response, provide exactly 3 short suggested actions "
    "(under 8 words each, concrete, context-appropriate to the scene just narrated, in Thai, in first-person or imperative). "
    "Output them strictly as a trailing JSON block:\n"
    "```json\n"
    '{"suggestions": ["<action 1>", "<action 2>", "<action 3>"]}\n'
    "```"
)

SINGLE_PASS_DIRECTIVE = (
    "\n\n[Action Suggestions & State Updates Directive / คำสั่งระบบปิดท้าย]\n"
    "In exploration scenes (out of combat), guide the player by concluding with clear points of interest or questions about their next move.\n"
    "คำสั่งสำคัญ: หลังจากบรรยายเนื้อเรื่องภาษาไทย 3-4 ย่อหน้าอย่างละเอียดเสร็จแล้ว ในบรรทัดล่างสุดให้ปิดท้ายคำตอบด้วยบล็อก JSON เสมอ (output exactly one trailing JSON block at the very end):\n"
    "```json\n"
    "{\n"
    '  "suggestions": ["<action 1 in Thai>", "<action 2 in Thai>", "<action 3 in Thai>"],\n'
    '  "state_updates": {\n'
    '    "hp_change": null,\n'
    '    "add_item_id": null,\n'
    '    "remove_item_id": null,\n'
    '    "gold_change": null,\n'
    '    "move_to_location_id": null,\n'
    '    "recruit_companion_id": null\n'
    '  },\n'
    '  "requires_roll": null,\n'
    '  "party_moment": null,\n'
    '  "observations": null,\n'
    '  "npc_memory": null,\n'
    '  "npc_facts": null,\n'
    '  "generated_npcs": null,\n'
    '  "scene_npcs": null,\n'
    '  "generated_events": null,\n'
    '  "generated_monsters": null,\n'
    '  "combat_start": null,\n'
    '  "world_updates": null,\n'
    '  "npc_relationship_change": null,\n'
    '  "quest_updates": null\n'
    "}\n"
    "```\n"
    "Rules:\n"
    "- suggestions: exactly 3 short actions (under 10 words each, in Thai). Include at least 1-2 expressive dialogue or roleplay options when NPCs/companions are present. If an action involves a skill check or uses the player's Class/Background identity, prefix it in brackets like Tabletop D&D / BG3 (e.g. '[Persuasion] เจรจาขอต่อรองอย่างสุภาพ', '[Insight] สังเกตพิรุธในแววตา', '[Deception] โกหกปั้นน้ำเป็นตัว', '[Bard] ร้องเพลงกล่อมให้คลายกังวล').\n"
    "- If gold was earned or spent, set gold_change to integer (e.g. 5, -2) otherwise null.\n"
    "- party_moment: only for a NEW explicit player decision actually carried out: mercy (spared someone), threat, deceive or protect. Otherwise null. The game adds companion reactions.\n"
    '- npc_memory: {"npc_id":"witness ID","kind":"help|lie|promise|kept|broken"} ONLY for a NEW act affecting this witness. Lie only when exposed. Promise = player promised them, kept/broken = resolved promise. Otherwise null.\n'
    "- observations: up to 3 short Thai visible clues at the final location (empty list if gone, null if unchanged). npc_facts: up to 3 objects with id (known NPC ID or alias) and fact (short Thai fact about what that NPC learned or what happened to them, only if explicit).\n"
    "- If player moved to another room, set move_to_location_id otherwise null.\n"
    "- If a new notable NPC or companion appears (including any shopkeeper, herbalist, nun, guard, or informant who speaks or interacts with the player), define them in generated_npcs: {\"<alias>\": {\"name\": \"...\", \"role\": \"...\", \"class\": \"Fighter|Rogue|Cleric|Wizard|Ranger|Bard|...\", \"level\": 1, \"persona_seed\": \"...\"}} (for a potential companion choose class, level and combat_style: class by default, archer for a bow fighter or melee for a sword fighter. Omit stats/hp/ac/attacks; the game computes them on recruitment). If an NPC or companion joins the player's party, set state_updates.recruit_companion_id to their alias or ID.\n"
    "- scene_npcs: list ONLY NPC IDs or generated_npcs aliases physically standing right next to the player at the end of this turn (NEVER copy absent NPCs from \"Other NPCs Elsewhere in This Area\", and NEVER include NPCs who were only talked about in dialogue; companions always stay with the player). Set null ONLY if the exact same NPCs remain present.\n"
    "- quest_updates: {\"new_quest\": {\"title\": \"...\", \"quest_type\": \"side\"|\"main\", \"description\": \"...\", \"reward_gold\": 25, \"objectives\": [\"...\"]}, \"objective_update\": {\"quest_id\": \"...\", \"objective_index\": 0, \"done\": true}, \"complete_quest\": {\"quest_id\": \"<id or title>\", \"status\": \"completed\"|\"failed\", \"reward_gold\": 25, \"reward_xp\": 50}} (all keys optional; set quest_updates null if no quest changed).\n"
    "- generated_events: if a major rumor/bounty/world event is discovered that should appear on the village notice board, define {\"<alias>\": {\"title\": \"...\", \"location_id\": \"<room_id>\", \"context_line\": \"...\", \"rumor_text\": \"...\", \"post_to_notice_board\": true, \"reward_gold\": 0}} otherwise null.\n"
    "- Ability checks are resolved by the game before narration. Keep requires_roll null.\n"
    "- If combat started, set combat_start to {\"enemies\": [\"enemy_id\"]} otherwise null. Standard catalog IDs include low-level (goblin_scout, goblin_warrior, goblin_boss, goblin_shaman, skeleton, bandit, bandit_captain, giant_spider, wolf, dire_wolf, orc, zombie, cultist, town_guard, ogre, ghoul) and mid/high-level (owlbear, veteran_knight, shadow_assassin, ettin, troll, vampire_spawn, wyvern, stone_golem_guardian, frost_giant_warlord, young_red_dragon). For any custom or story-specific enemy/boss not in the catalog, define it in generated_monsters: {\"<alias>\": {\"name\": \"...\", \"hp\": 25, \"ac\": 13, \"stats\": {\"STR\":12,\"DEX\":14,\"CON\":12,\"INT\":10,\"WIS\":10,\"CHA\":10}, \"attacks\": [{\"name\": \"...\", \"attack_bonus\": 4, \"damage\": \"1d8+2\", \"damage_type\": \"slashing\", \"applies_condition\": null, \"ranged\": false}], \"xp_value\": 100, \"challenge_rating\": 1.0, \"is_boss\": false}} (optional \"boss_surface\": \"fire\"|\"grease\"|\"acid\"|\"water\"|\"ice\" when \"is_boss\" is true), place \"<alias>\" inside combat_start.enemies, and scale stats to the player's current level.\n"
    "- If a new dungeon room, cave, or town area was discovered, set world_updates to {\"new_location\": {\"id\": \"unique_snake_id\", \"name\": \"Area Name\", \"type\": \"dungeon\"|\"wilderness\"|\"town\", \"description\": \"...\", \"exits\": {\"south\": \"<current_location_id>\", \"north\": null, \"east\": null, \"west\": null}, \"is_safe\": false}} otherwise null.\n"
    "- Output ONLY the JSON block at the end. Do not add any prose after it."
)

EXTRACTION_INSTRUCTION = """
Analyze the DM Narrative and Player Action below. Output a SINGLE JSON object detailing any state changes that occurred.
Do NOT invent DC numbers. The game resolves checks before narration. Keep requires_roll null.
If an entirely new monster appears in combat not present in standard enemies (goblin_scout, goblin_warrior, goblin_boss, goblin_shaman, skeleton, bandit, bandit_captain, giant_spider, wolf, dire_wolf, orc, zombie, cultist, town_guard, ogre, ghoul, owlbear, veteran_knight, shadow_assassin, ettin, troll, vampire_spawn, wyvern, stone_golem_guardian, frost_giant_warlord, young_red_dragon), specify its definition under "generated_monsters" keyed by an alias name, and put that alias in "combat_start.enemies".
If an entirely new custom item is found/rewarded not present in standard catalog, specify its definition under "generated_items" keyed by an alias name, and put that alias in "state_updates.add_item_id".
If an entirely new NPC or companion appears or joins the party, specify their definition under "generated_npcs" keyed by an alias name (for civilian NPCs, name, role, and persona_seed are enough; hp/ac/stats/attacks may be null). For a party companion specify class and combat_style (class, archer, melee) based on their story. Leave hp/ac/stats/attacks null for the rules engine. If they join the party, put that alias in "state_updates.recruit_companion_id".
For "scene_npcs", list ONLY NPCs physically standing with the player at the end of the narrative (never absent town NPCs or people merely mentioned in dialogue).
If an entirely new world event, rumor, or notice board announcement occurs, specify its definition under "generated_events" keyed by an alias name.
If an entirely new custom spell or ancient scroll is learned/discovered, specify its definition under "generated_spells" keyed by an alias name. If the player learns it, put that alias in "state_updates.learn_spell_id".
If an entirely new dungeon room, town, or wilderness area is discovered or entered, specify it under "world_updates.new_location" with fields: "id" (unique snake_case string), "name" (str), "type" ("town"|"wilderness"|"dungeon"), "description" (str), "exits" (dict with "north","south","east","west" mapping at least one direction back to an existing room ID), and "is_safe" (bool).

JSON Schema (all fields optional/nullable):
{
  "state_updates": {"hp_change": (int|null), "add_item_id": (str|null), "remove_item_id": (str|null), "gold_change": (int|null), "move_to_location_id": (str|null), "recruit_companion_id": (str|null), "learn_spell_id": (str|null)},
  "party_moment": ("mercy"|"threat"|"deceive"|"protect"|null, only a new player decision actually carried out),
  "observations": [short Thai visible clues at the final location, up to 3, null if unchanged],
  "npc_memory": {"npc_id": (eligible witness ID), "kind": ("help"|"lie"|"promise"|"kept"|"broken")}, only a NEW interaction personally experienced by that NPC. Lie only if exposed. Promise = player promised them, kept/broken = player resolved the promise. Otherwise null,
  "npc_facts": [{"id": (NPC id or alias), "fact": (short Thai fact explicitly known by or about this NPC)}],
  "requires_roll": null,
  "generated_monsters": {"<enemy_alias>": {"name": (str), "hp": {"current": (int), "max": (int)}, "ac": (int), "stats": {"STR":(int),"DEX":(int),"CON":(int),"INT":(int),"WIS":(int),"CHA":(int)}, "attacks": [{"name":(str),"attack_bonus":(int),"damage":(str),"damage_type":(str),"applies_condition":(str|null),"ranged":(bool|null)}], "xp_value":(int), "gold_drop":{"min":(int),"max":(int)}, "challenge_rating":(float), "is_boss":(bool|null), "boss_surface":(str|null)}},
  "generated_items": {"<item_alias>": {"name": (str), "type": ("weapon"|"wearable"|"consumable"|"tool"|"food"), "slot": (str|null), "effects": (object), "rarity": ("common"|"uncommon"|"rare"), "value_gold": (int), "description": (str)}},
  "generated_npcs": {"<npc_alias>": {"name": (str), "role": (str|null), "class": (str|null), "combat_style": ("class"|"archer"|"melee"|null), "level": (int|null), "persona_seed": (str|null), "secret": (str|null), "hp": (int|null), "ac": (int|null), "stats": {"STR":(int),"DEX":(int),"CON":(int),"INT":(int),"WIS":(int),"CHA":(int)}, "attacks": [{"name":(str),"attack_bonus":(int),"damage":(str),"damage_type":(str)}], "approval":(int|null)}},
  "generated_events": {"<event_alias>": {"title": (str), "location_id": (str|null), "context_line": (str), "rumor_text": (str|null), "post_to_notice_board": (bool|null), "reward_gold": (int|null)}},
  "generated_spells": {"<spell_alias>": {"name": (str), "level": (int), "type": ("attack_roll"|"attack_save"|"heal"|"buff"|"utility"), "save_stat": (str|null), "effect": (object), "description": (str)}},
  "scene_npcs": [(str)],
  "combat_start": {"enemies": [(str)]},
  "world_updates": {"new_location": {"id": (str), "name": (str), "type": ("town"|"wilderness"|"dungeon"), "description": (str), "exits": {"north":(str|null),"south":(str|null),"east":(str|null),"west":(str|null)}, "is_safe": (bool), "loot": [(object)], "encounter_table": [(str)], "npcs": [(str)]}},
  "quest_updates": {"new_quest": (object|null), "objective_update": (object|null), "complete_quest": (object|null)},
  "action_tags": [(str)],
  "npc_relationship_change": {"npc_id": (str), "delta": (int)}
}
""".strip()


def count_tokens(text: str) -> int:
    """Fast integer token estimation (~4 characters per token average in English)."""
    if not text:
        return 0
    return max(0, len(text) // 4)


def build_system_prompt_tiers(
    player_state: Dict[str, Any],
    world_state: Dict[str, Any],
    lore_entries: Optional[List[Any]] = None,
    companions_present: Optional[List[Dict[str, Any]]] = None,
    prefs_override: Optional[Dict[str, Any]] = None,
) -> Dict[int, str]:
    """Build system prompt components in priority tiers (0 to 4) per Spec Section 12a."""
    tier_0 = (
        "[SYSTEM OVERRIDE — ABSOLUTE MATH AUTHORITY]\n"
        "Python owns all numerical calculations, dice rolls, difficulty classes (DC), armor classes (AC), "
        "hit points (HP), and damage.\n"
        "You must treat all [System: Roll Result] and [System: Round Result] blocks as absolute truth.\n"
        "Never contradict, recompute, or modify any numerical result or outcome provided by the system."
    )

    char_name = player_state.get("name", "Adventurer")
    char_race = player_state.get("race", "Unknown Race")
    char_class = player_state.get("class_name", player_state.get("class", "Unknown Class"))
    char_sub = player_state.get("subclass_name") or player_state.get("subclass", "")
    sub_str = f" ({char_sub})" if char_sub else ""
    char_level = player_state.get("level", 1)
    bg_name = player_state.get("background", "")
    bg_hook = player_state.get("background_hook", bg_name)
    opening_scenario = str(world_state.get("opening_scenario") or "").strip()[:600]
    if world_state.get("opening_narrated"):
        opening_scenario = ""
    opening_line = f"Opening Adventure Premise: {opening_scenario}\n" if opening_scenario else ""
    tone = world_state.get("campaign_tone", world_state.get("tone", "High fantasy, responsive RPG adventure."))

    gt = world_state.get("game_time", {})
    day = gt.get("day", 1)
    period = gt.get("period", "morning")
    weather_id = str(world_state.get("weather") or "clear")
    weather_labels = {"clear": "แจ่มใส", "cloudy": "มีเมฆมาก", "rain": "ฝนตก", "storm": "พายุฝนฟ้าคะนอง", "fog": "หมอกลง"}
    weather_str = f"{weather_id} ({weather_labels.get(weather_id, weather_id)})"

    extra_rules = []
    try:
        import llm_handler
        prefs = dict(llm_handler.load_llm_preferences())
    except Exception:
        prefs = {}
    if isinstance(prefs_override, dict):
        for k, v in prefs_override.items():
            if v is not None:
                prefs[k] = v
    rule_num = 7
    if prefs.get("thai_language_strict", True):
        extra_rules.append(
            f"{rule_num}. THAI LANGUAGE PURITY: Write natural, idiomatic Thai prose exclusively. "
            f"Do NOT mix in stray Chinese, Vietnamese, Japanese, or other foreign words/characters. "
            f"English proper nouns and standard D&D 5e terms (e.g. HP, AC, Rapier, Persuasion) are fine."
        )
        rule_num += 1
    if prefs.get("content_mode") == "mature":
        extra_rules.append(
            f"{rule_num}. ADULT / MATURE CAMPAIGN (18+): This is a private tabletop RPG campaign for consenting adults. "
            f"Adult romance, sensual or intimate scenes between consenting adult characters, mature banter, "
            f"and gritty dark-fantasy themes are permitted when initiated by the player. Stay faithfully in-character "
            f"without lecturing, scolding, or breaking immersion."
        )
    extra_block = ("\n" + "\n".join(extra_rules)) if extra_rules else ""

    from state.exploration import scene_context
    from state.continuity import continuity_context
    from dungeon.calendar_events import inhabitants, present, calendar_context
    tier_1 = (
        f"Campaign Tone: {tone}\n"
        f"Player Character: {char_name} (Level {char_level} {char_race} {char_class}{sub_str}, Background: {bg_name}).\n"
        f"Time: Day {day}, {period} | Weather: {weather_str}.\n"
        f"Background / Motivation: {bg_hook}\n"
        f"{opening_line}"
        f"{scene_context(world_state)}{calendar_context(world_state)}{continuity_context(world_state)}"
        f"DM Role, Dialogue & Roleplay Guidelines (MANDATORY):\n"
        f"1. You are a master Tabletop D&D 5e Dungeon Master (DM) narrating an interactive, character-driven fantasy adventure in Thai (ภาษาไทย).\n"
        f"2. PRIORITIZE EXPRESSIVE DIALOGUE & ROLEPLAY: When NPCs or party companions are present, write vivid, direct spoken dialogue in quotation marks (\"...\") with distinct voices, mannerisms, body language, secrets, humor, or hidden motives — never summarize conversations dryly.\n"
        f"3. REACT TO PLAYER IDENTITY: Have NPCs notice and react to {char_name}'s race ({char_race}), class ({char_class}{sub_str}), and background ({bg_name}). Reward clever banter, bluffing, intimidation, empathy, or unorthodox tabletop problem-solving.\n"
        f"4. ACTIVE COMPANION BANTER: If companions are in the party, let them chime in with short remarks, banter, advice, or emotional reactions during conversations and exploration.\n"
        f"5. Always write rich, immersive, multi-paragraph responses (2-4 paragraphs) and conclude non-combat scenes with clear hooks, NPC questions, or intriguing choices.\n"
        f"6. ADVANCE THE PLOT EVERY TURN (NO LOOPING OR VERBATIM REPETITION): Never copy, paraphrase, or re-enact paragraphs, dialogue, or props already presented in earlier turns (e.g. never re-offer the same bottle/item or re-state the same fear twice). Once a threat is defeated or a player succeeds on a check/helps an NPC, IMMEDIATELY deliver concrete new progress (specific names, destinations, actionable leads, or scene transitions) instead of stalling or teasing."
        f"{extra_block}"
    )

    tier_2_parts = []
    if isinstance(world_state, dict) and isinstance(world_state.get("faction_reputation"), dict):
        rep_items = [
            f"{fid}={int(val):+d}"
            for fid, val in world_state["faction_reputation"].items()
            if int(val or 0) != 0
        ]
        if rep_items:
            tier_2_parts.append(f"- Faction Reputation: {', '.join(rep_items)}.")
    if isinstance(world_state, dict) and int(world_state.get("pacified_count", 0)) > 0:
        p_cnt = int(world_state.get("pacified_count", 0))
        pm_title = world_state.get("peacemaker_title", "Silver-Tongued Diplomat")
        tier_2_parts.append(
            f"- Player Social Reputation: {pm_title} (Resolved {p_cnt} conflicts peacefully without bloodshed; NPCs respect the player's diplomacy and eloquence)."
        )
    active_comps = companions_present
    if active_comps is None and isinstance(world_state, dict):
        active_comps = world_state.get("party", {}).get("companions", [])
    if active_comps:
        for comp in active_comps:
            if not isinstance(comp, dict):
                continue
            c_id = comp.get("id") or comp.get("name", "Companion")
            c_name = comp.get("name", "Companion")
            c_seed = comp.get("persona_seed", comp.get("description", ""))
            from state.journeys import prompt_context
            context = prompt_context(world_state or {}, comp)
            c_seed = f"{c_seed} [Relationship and past experiences: {context}. Respect friendship boundaries. Do not replay prior scenes.]"
            c_secret = comp.get("secret", "")
            c_app = world_state.get("companions_approval", {}).get(c_id, {}).get("approval", comp.get("approval", 50)) if isinstance(world_state, dict) else 50
            sec_tag = ""
            if c_secret:
                if c_app >= 65:
                    sec_tag = f" [SECRET UNLOCKED — WILLING TO SHARE: {c_secret}]"
                else:
                    sec_tag = f" [HIDDEN SECRET (reveal on high trust or successful social check): {c_secret}]"
            if c_seed:
                tier_2_parts.append(f"- {c_name} (Approval: {c_app}/100): {c_seed}{sec_tag}")
            else:
                tier_2_parts.append(f"- {c_name} (Approval: {c_app}/100){sec_tag}")

    # Include Local NPCs split strictly into current scene vs elsewhere in the area so DM never dumps absent town NPCs into scene_npcs
    if isinstance(world_state, dict):
        cur_loc_id = world_state.get("current_location")
        room_npcs = []
        if cur_loc_id:
            try:
                import dungeon_manager
                c_room = dungeon_manager.get_current_room(world_state)
                if isinstance(c_room, dict):
                    room_npcs = inhabitants(world_state, c_room)
            except Exception:
                pass
        comp_ids = {
            str(c.get("id") or "")
            for c in (active_comps or [])
            if isinstance(c, dict) and c.get("id")
        }
        npc_rels = world_state.get("npc_relationships", {})
        gen_npcs = world_state.get("generated_npcs", {})
        try:
            from rules import _get_npc_catalog
            static_npcs = _get_npc_catalog()
        except Exception:
            static_npcs = {}

        def _format_npc_line(rn: Any) -> str:
            rn_str = str(rn)
            rel_val = npc_rels.get(rn_str, 0)
            rel_str = f", Attitude: {rel_val:+d}" if rel_val else ""
            g_info = next((v for k, v in gen_npcs.items() if isinstance(v, dict) and (k == rn_str or v.get("name") == rn_str)), None)
            if not g_info and isinstance(static_npcs, dict):
                g_info = static_npcs.get(rn_str) or next((v for k, v in static_npcs.items() if isinstance(v, dict) and v.get("name") == rn_str), None)
            disp_name = g_info.get("name", rn_str) if isinstance(g_info, dict) else rn_str
            p_str = f" — {g_info.get('role', '')}: {g_info.get('persona_seed', '')}" if g_info else ""
            from state.social import memories
            history = memories(world_state, rn_str)
            if history:
                p_str += " [Past interactions: " + "; ".join(history) + ". Let these guide trust, do not replay.]"
            n_secret = g_info.get("secret", "") if isinstance(g_info, dict) else ""
            if n_secret:
                if rel_val >= 15:
                    p_str += f" [SECRET UNLOCKED — WILLING TO SHARE: {n_secret}]"
                else:
                    p_str += f" [HIDDEN SECRET (reveal if player succeeds on Persuasion/Deception/Intimidation/Insight or builds trust): {n_secret}]"
            return f"- {disp_name} ({rn_str}){rel_str}{p_str}" if disp_name != rn_str else f"- {rn_str}{rel_str}{p_str}"

        raw_scene_npcs = world_state.get("scene_npcs")
        if isinstance(raw_scene_npcs, list):
            raw_scene_npcs = [n for n in raw_scene_npcs if present(world_state, n)]
            scene_set = {str(n) for n in raw_scene_npcs if n}
            scene_lines = [_format_npc_line(rn) for rn in raw_scene_npcs if rn and str(rn) not in comp_ids]
            other_lines = [
                _format_npc_line(rn)
                for rn in room_npcs
                if rn and str(rn) not in scene_set and str(rn) not in comp_ids
            ]
            if scene_lines:
                tier_2_parts.append("NPCs Currently Standing With the Player (in this exact scene):\n" + "\n".join(scene_lines))
            else:
                tier_2_parts.append("NPCs Currently Standing With the Player: (none besides party companions)")
            if other_lines:
                tier_2_parts.append(
                    "Other NPCs Elsewhere in This Area (NOT in the current scene unless the player walks to them):\n"
                    + "\n".join(other_lines)
                )
        else:
            area_lines = [_format_npc_line(rn) for rn in room_npcs if rn and str(rn) not in comp_ids]
            if area_lines:
                tier_2_parts.append(
                    "NPCs Elsewhere in This Area (not necessarily standing right next to the player until approached):\n"
                    + "\n".join(area_lines)
                )

    tier_2 = "Active Companions & Scene NPCs:\n" + "\n".join(tier_2_parts) if tier_2_parts else ""

    tier_3_parts = []
    if isinstance(world_state, dict):
        try:
            from state.chronicle import build_chronicle_prompt_block
            chron_block = build_chronicle_prompt_block(world_state)
            if chron_block:
                tier_3_parts.append(chron_block)
        except Exception:
            pass
    cur_loc = world_state.get("current_location")
    event_flags = world_state.get("world_event_flags")
    if cur_loc and isinstance(event_flags, dict) and cur_loc in event_flags:
        loc_flags = event_flags.get(cur_loc, [])
        for flag in loc_flags:
            import dungeon_manager
            info = dungeon_manager.WORLD_EVENT_DEFINITIONS.get(flag)
            if not info:
                info = world_state.get("dynamic_world_events", {}).get(flag, {})
            c_line = info.get("context_line")
            if c_line:
                tier_3_parts.append(f"- [WORLD EVENT] {c_line}")

    if lore_entries:
        for entry in lore_entries:
            if isinstance(entry, dict):
                l_text = entry.get("text", "")
                l_type = entry.get("type", "lore")
                if l_text:
                    tier_3_parts.append(f"- [{l_type.upper()}] {l_text}")
            elif isinstance(entry, str) and entry.strip():
                tier_3_parts.append(f"- {entry.strip()}")
    tier_3 = "RELEVANT CAMPAIGN LORE & PAST EVENTS:\n" + "\n".join(tier_3_parts) if tier_3_parts else ""

    tier_4 = CONDENSED_RULESET

    return {
        0: tier_0.strip(),
        1: tier_1.strip(),
        2: tier_2.strip(),
        3: tier_3.strip(),
        4: tier_4.strip(),
    }


def enforce_context_budget(
    tiers: Dict[int, str],
    num_ctx: int = DEFAULT_NUM_CTX,
    max_ratio: float = MAX_PROMPT_RATIO,
) -> Tuple[Dict[int, str], List[str]]:
    """Enforce context budget by dropping tiers from bottom (4 -> 3 -> 2) if total tokens exceed ~70% of num_ctx."""
    limit = int(num_ctx * max_ratio)
    adjusted = dict(tiers)
    dropped_logs = []

    def total_cost() -> int:
        return sum(count_tokens(text) for text in adjusted.values() if text)

    current_total = total_cost()
    logger.debug(f"Budget check: total_tokens={current_total}, limit={limit} ({int(max_ratio*100)}% of num_ctx {num_ctx}).")

    if current_total <= limit:
        return adjusted, dropped_logs

    if adjusted.get(4):
        tokens_before = count_tokens(adjusted[4])
        adjusted[4] = ""
        dropped_logs.append(f"Dropped Tier 4 (condensed rules cheat-sheet, -{tokens_before} tokens)")
        logger.debug(dropped_logs[-1])
        if total_cost() <= limit:
            return adjusted, dropped_logs

    if adjusted.get(3):
        lines = [line for line in adjusted[3].split("\n") if line.strip()]
        major_lines = [l for l in lines if "[MAJOR]" in l]
        if len(lines) > 1 and major_lines:
            reduced_t3 = "RELEVANT CAMPAIGN LORE & PAST EVENTS:\n" + major_lines[0]
            tokens_saved = count_tokens(adjusted[3]) - count_tokens(reduced_t3)
            adjusted[3] = reduced_t3
            dropped_logs.append(f"Reduced Tier 3 (RAG lore kept 1 major entry, -{tokens_saved} tokens)")
            logger.debug(dropped_logs[-1])
            if total_cost() <= limit:
                return adjusted, dropped_logs

        tokens_before = count_tokens(adjusted[3])
        adjusted[3] = ""
        dropped_logs.append(f"Dropped Tier 3 (RAG lore, -{tokens_before} tokens)")
        logger.debug(dropped_logs[-1])
        if total_cost() <= limit:
            return adjusted, dropped_logs

    if adjusted.get(2):
        tokens_before = count_tokens(adjusted[2])
        adjusted[2] = ""
        dropped_logs.append(f"Dropped Tier 2 (companion persona seeds, -{tokens_before} tokens)")
        logger.debug(dropped_logs[-1])
        if total_cost() <= limit:
            return adjusted, dropped_logs

    final_total = total_cost()
    logger.debug(f"Budget enforcement complete. Final prompt tokens={final_total} (Tiers 0 and 1 preserved).")
    return adjusted, dropped_logs


def assemble_system_prompt(
    player_state: Dict[str, Any],
    world_state: Dict[str, Any],
    lore_entries: Optional[List[Any]] = None,
    companions_present: Optional[List[Dict[str, Any]]] = None,
    num_ctx: int = DEFAULT_NUM_CTX,
    max_ratio: float = MAX_PROMPT_RATIO,
    prefs_override: Optional[Dict[str, Any]] = None,
) -> Tuple[str, Dict[int, int], List[str]]:
    """Build, budget-check, and assemble the final system prompt string."""
    raw_tiers = build_system_prompt_tiers(
        player_state,
        world_state,
        lore_entries,
        companions_present,
        prefs_override=prefs_override,
    )
    tier_costs = {t: count_tokens(text) for t, text in raw_tiers.items()}

    logger.debug(
        f"System prompt tier token costs: Tier 0={tier_costs[0]}, Tier 1={tier_costs[1]}, "
        f"Tier 2={tier_costs[2]}, Tier 3={tier_costs[3]}, Tier 4={tier_costs[4]} "
        f"(Raw Total={sum(tier_costs.values())})"
    )

    adjusted_tiers, dropped_logs = enforce_context_budget(raw_tiers, num_ctx, max_ratio)

    ordered_parts = [adjusted_tiers[i] for i in range(5) if adjusted_tiers.get(i)]
    prompt_str = "\n\n".join(ordered_parts)

    return prompt_str, tier_costs, dropped_logs


def format_llm_history(history: Optional[List[Dict[str, str]]], max_turns: int = 6) -> List[Dict[str, str]]:
    """Format llm_context_window — a fixed sliding window sent to the model."""
    if not history:
        return []

    valid_msgs = [m for m in history if isinstance(m, dict) and m.get("role") in ("user", "assistant")]
    max_msgs = max_turns * 2
    return valid_msgs[-max_msgs:]


def parse_suggestions_with_status(raw_text: str) -> Tuple[str, List[str], List[str], str]:
    """
    Parse trailing action suggestions JSON block and strip JSON leakage from narrative.

    Returns:
        (clean_narrative, padded_suggestions, raw_suggestions, suggestions_status)
        where suggestions_status is one of: 'ok', 'missing', 'malformed'.
    """
    suggestions: List[str] = []
    suggestions_status = "missing"

    fence_pattern = r"```(?:json)?\s*(\{[\s\S]*?\"suggestions\"[\s\S]*?\})\s*```"
    match = re.search(fence_pattern, raw_text, flags=re.DOTALL | re.IGNORECASE)

    json_candidate = None
    if match:
        json_candidate = match.group(1).strip()
    else:
        raw_pattern = r"(\{[\s\r\n]*\"suggestions\"[\s\S]*?\})"
        match_raw = re.search(raw_pattern, raw_text, flags=re.DOTALL | re.IGNORECASE)
        if match_raw:
            json_candidate = match_raw.group(1).strip()

    has_broken_marker = bool(
        re.search(r"```(?:json)?[\s\S]*$|\"suggestions\"", raw_text, flags=re.DOTALL | re.IGNORECASE)
    )

    if json_candidate:
        try:
            sanitized = re.sub(r",\s*([\]}])", r"\1", json_candidate)
            data = json.loads(sanitized)
            if isinstance(data, dict) and "suggestions" in data and isinstance(data["suggestions"], list):
                for item in data["suggestions"]:
                    s = str(item).strip()
                    if s:
                        suggestions.append(s)
                suggestions_status = "ok" if suggestions else "malformed"
            else:
                suggestions_status = "malformed"
        except Exception as parse_err:
            logger.debug(f"Action suggestions parse failed: {parse_err}")
            suggestions_status = "malformed"
    elif has_broken_marker:
        suggestions_status = "malformed"

    raw_suggestions: List[str] = []
    for s in suggestions:
        if len(raw_suggestions) < 3 and s not in raw_suggestions:
            raw_suggestions.append(s)

    cleaned_suggestions = list(raw_suggestions)
    for default_s in DEFAULT_ACTION_SUGGESTIONS:
        if len(cleaned_suggestions) >= 3:
            break
        if default_s not in cleaned_suggestions:
            cleaned_suggestions.append(default_s)

    while len(cleaned_suggestions) < 3:
        cleaned_suggestions.append(DEFAULT_ACTION_SUGGESTIONS[len(cleaned_suggestions)])

    clean_narrative = raw_text
    clean_narrative = re.sub(r"```json\s*[\s\S]*?```", "", clean_narrative, flags=re.DOTALL).strip()
    clean_narrative = re.sub(r"```\s*\{[\s\S]*?\}\s*```", "", clean_narrative, flags=re.DOTALL).strip()
    raw_sug_pattern = r"\{[\s\r\n]*\"suggestions\"[\s\S]*?\}"
    clean_narrative = re.sub(raw_sug_pattern, "", clean_narrative, flags=re.DOTALL | re.IGNORECASE).strip()
    clean_narrative = re.sub(r"(?:```(?:json)?\s*)?\{[\s\r\n]*\"suggestions\"[\s\S]*$", "", clean_narrative, flags=re.DOTALL | re.IGNORECASE).strip()
    clean_narrative = re.sub(r"```(?:json)?[\s\S]*$", "", clean_narrative, flags=re.DOTALL).strip()

    return clean_narrative, cleaned_suggestions, raw_suggestions, suggestions_status


def extract_and_strip_suggestions(raw_text: str) -> Tuple[str, List[str]]:
    """Extract trailing action suggestions JSON block and strip all JSON leakage from narrative."""
    clean_narrative, cleaned_suggestions, _, _ = parse_suggestions_with_status(raw_text)
    return clean_narrative, cleaned_suggestions


def parse_single_pass_with_status(
    raw_text: str,
    world_state: Optional[Dict[str, Any]] = None,
    player_state: Optional[Dict[str, Any]] = None,
) -> Tuple[str, List[str], List[str], str, Optional[Dict[str, Any]]]:
    """Parse single-pass trailing JSON with explicit suggestions_status ('ok' | 'missing' | 'malformed')."""
    suggestions: List[str] = []
    state_updates_res: Optional[Dict[str, Any]] = None
    suggestions_status = "missing"

    fence_pattern = r"```(?:json)?\s*(\{[\s\S]*?\})\s*```"
    matches = list(re.finditer(fence_pattern, raw_text, flags=re.DOTALL))

    json_candidate = None
    if matches:
        json_candidate = matches[-1].group(1).strip()
    else:
        raw_pattern = r"(\{[\s\r\n]*\"(?:suggestions|state_updates)\"[\s\S]*\})\s*$"
        m_raw = re.search(raw_pattern, raw_text, flags=re.DOTALL)
        if m_raw:
            json_candidate = m_raw.group(1).strip()

    has_broken_marker = bool(
        re.search(r"```(?:json)?[\s\S]*$|\"(?:suggestions|state_updates)\"", raw_text, flags=re.DOTALL | re.IGNORECASE)
    )

    if json_candidate:
        try:
            sanitized = re.sub(r",\s*([\]}])", r"\1", json_candidate)
            data = json.loads(sanitized)
            if isinstance(data, dict):
                if "suggestions" in data and isinstance(data["suggestions"], list):
                    for item in data["suggestions"]:
                        s = str(item).strip()
                        if s:
                            suggestions.append(s)
                    suggestions_status = "ok" if suggestions else "malformed"
                else:
                    suggestions_status = "missing"
                try:
                    import validation
                    state_updates_res = validation.validate_extraction_output(
                        data, world_state=world_state, player_state=player_state, strict=True
                    )
                except Exception as val_err:
                    logger.debug(f"Single-pass validation failed: {val_err}")
                    state_updates_res = None
            else:
                suggestions_status = "malformed"
        except Exception as parse_err:
            logger.debug(f"Single-pass json parse failed: {parse_err}")
            suggestions_status = "malformed"
    elif has_broken_marker:
        suggestions_status = "malformed"

    raw_suggestions: List[str] = []
    for s in suggestions:
        if len(raw_suggestions) < 3 and s not in raw_suggestions:
            raw_suggestions.append(s)

    cleaned_suggestions = list(raw_suggestions)
    for default_s in DEFAULT_ACTION_SUGGESTIONS:
        if len(cleaned_suggestions) >= 3:
            break
        if default_s not in cleaned_suggestions:
            cleaned_suggestions.append(default_s)
    while len(cleaned_suggestions) < 3:
        cleaned_suggestions.append(DEFAULT_ACTION_SUGGESTIONS[len(cleaned_suggestions)])

    clean_narrative = raw_text
    clean_narrative = re.sub(r"```json\s*[\s\S]*?```", "", clean_narrative, flags=re.DOTALL).strip()
    clean_narrative = re.sub(r"```\s*\{[\s\S]*?\}\s*```", "", clean_narrative, flags=re.DOTALL).strip()
    clean_narrative = re.sub(r"\{[\s\r\n]*\"(?:suggestions|state_updates)\"[\s\S]*$", "", clean_narrative, flags=re.DOTALL | re.IGNORECASE).strip()
    clean_narrative = re.sub(r"```(?:json)?[\s\S]*$", "", clean_narrative, flags=re.DOTALL).strip()

    return clean_narrative, cleaned_suggestions, raw_suggestions, suggestions_status, state_updates_res


def extract_and_strip_single_pass(
    raw_text: str,
    world_state: Optional[Dict[str, Any]] = None,
    player_state: Optional[Dict[str, Any]] = None,
) -> Tuple[str, List[str], Optional[Dict[str, Any]]]:
    """Extract single-pass trailing JSON block, strip all JSON from narrative, and validate extracted state updates."""
    clean_narrative, cleaned_suggestions, _, _, state_updates_res = parse_single_pass_with_status(
        raw_text, world_state=world_state, player_state=player_state
    )
    return clean_narrative, cleaned_suggestions, state_updates_res


def is_passive_exploration_turn(user_input: str, narrative_text: str = "") -> bool:
    """Determine if a turn is a purely narrative/dialogue/observational interaction."""
    if not user_input:
        return True

    text = (str(user_input) + " " + (str(narrative_text[:300]) if narrative_text else "")).lower()

    thai_active_triggers = [
        "โจมตี", "ฟัน", "ยิง", "สู้", "ฆ่า", "ร่ายมนต์", "แทง", "ต่อสู้",
        "ซื้อ", "ขาย", "จ่าย", "เช่า", "ขโมย", "ล้วงกระเป๋า", "เก็บ", "หยิบ", "เปิดหีบ", "ค้น", "มอบ", "ให้", "แลก", "ปล้น",
        "รับ", "ตกลง", "ภารกิจ", "เควส",
        "เรียนรู้", "คาถา", "ม้วนคัมภีร์",
        "เข้าร่วม", "จ้าง", "ชวน",
        "กิน", "ดื่ม", "ใช้ยา", "พักผ่อน", "นอนพัก",
        "เดินทางไป", "มุ่งหน้าสู่", "ออกจาก", "ลงดันเจี้ยน", "เข้าไปใน", "เปิดประตู", "สำรวจ",
    ]
    for trigger in thai_active_triggers:
        if trigger in text:
            return False

    en_pattern = (
        r"\b(?:attack|fight|cast|strike|shoot|kill|"
        r"buy|sell|pay|steal|loot|take|give|trade|search|explore|"
        r"drink|eat|potion|rest|sleep|"
        r"accept|quest|learn|join|recruit|hire|"
        r"travel to|go to|leave|enter|open door|dungeon)\b"
    )
    if re.search(en_pattern, text):
        return False

    return True
