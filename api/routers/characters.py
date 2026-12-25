"""
api/routers/characters.py — Phase 2 endpoints for 5-step character creation.
Strictly ZERO LLM calls: all math and validation delegate to character_creator & api/serializers.py.
"""

import os
import re
from typing import List, Optional

from fastapi import APIRouter, HTTPException

import character_creator
import state_manager
from api.schemas import (
    CharacterPreviewRequest,
    CharacterPreviewResponse,
    CreateCharacterRequest,
    CreationCatalogResponse,
    GameSessionDTO,
)
from api.serializers import (
    _norm_key,
    build_character_preview,
    build_creation_catalog,
    build_spell_creation_meta,
    serialize_game_session,
    validate_cantrip_selection,
)
from api.session_store import session_store

router = APIRouter(prefix="/api", tags=["characters"])

_SAFE_NAME_RE = re.compile(r"^[^/\\:*?\"<>|\x00-\x1f]{1,80}$")


def _validate_char_name(name: str) -> str:
    cleaned = (name or "").strip()
    if not cleaned or cleaned in (".", "..") or not _SAFE_NAME_RE.match(cleaned):
        raise HTTPException(status_code=400, detail="ชื่อตัวละครไม่ถูกต้องหรือมีอักขระต้องห้าม")
    return cleaned


@router.get("/catalogs/creation", response_model=CreationCatalogResponse)
def get_creation_catalog() -> CreationCatalogResponse:
    return build_creation_catalog()


@router.post("/characters/preview", response_model=CharacterPreviewResponse)
def preview_character(req: CharacterPreviewRequest) -> CharacterPreviewResponse:
    return build_character_preview(req)


@router.post("/characters", response_model=GameSessionDTO)
def create_new_character(req: CreateCharacterRequest) -> GameSessionDTO:
    char_name = _validate_char_name(req.name)

    save_path = os.path.join(state_manager.SAVES_DIR, f"{char_name}.json")
    if os.path.exists(save_path):
        raise HTTPException(
            status_code=409,
            detail=f"มีบันทึกตัวละครชื่อ '{char_name}' อยู่แล้ว กรุณาใช้ชื่ออื่น",
        )

    races_cat = character_creator._load_catalog("races_catalog.json")
    classes_cat = character_creator._load_catalog("classes_catalog.json")
    bgs_cat = character_creator._load_catalog("backgrounds_catalog.json")

    race_id = _norm_key(req.race_id)
    class_id = _norm_key(req.class_id)
    bg_id = _norm_key(req.background_id)

    if race_id not in races_cat:
        raise HTTPException(status_code=400, detail=f"ไม่พบเผ่า '{req.race_id}'")
    if class_id not in classes_cat:
        raise HTTPException(status_code=400, detail=f"ไม่พบคลาส '{req.class_id}'")
    if bg_id not in bgs_cat:
        raise HTTPException(status_code=400, detail=f"ไม่พบภูมิหลัง '{req.background_id}'")

    # Point-buy validation
    pb_ok, pb_err = character_creator.validate_point_buy(req.base_stats)
    if not pb_ok:
        raise HTTPException(status_code=400, detail=pb_err or "Point-Buy ไม่ถูกต้อง")

    # Skill validation (background overlap strictly rejected)
    sk_ok, sk_err = character_creator.validate_skill_selection(
        class_id, bg_id, list(req.chosen_skills)
    )
    if not sk_ok:
        raise HTTPException(status_code=400, detail=sk_err or "ทักษะที่เลือกไม่ถูกต้อง")

    # Subclass & fighting style normalization
    cls_data = classes_cat[class_id]
    sub_id = _norm_key(req.subclass_id) or _norm_key(cls_data.get("default_subclass"))
    if sub_id and sub_id not in (cls_data.get("subclasses") or {}):
        raise HTTPException(status_code=400, detail=f"ไม่พบสายย่อย '{req.subclass_id}' ในคลาสนี้")

    fs_id = _norm_key(req.fighting_style_id) if req.fighting_style_id else None
    cls_styles = character_creator.get_class_fighting_styles(class_id)
    if fs_id and cls_styles and not any(_norm_key(f["id"]) == fs_id for f in cls_styles):
        raise HTTPException(status_code=400, detail=f"ไม่พบรูปแบบการต่อสู้ '{req.fighting_style_id}'")
    if not cls_styles:
        fs_id = None

    # Spell validation (D6: cantrips capped at min(cantrips_known, pool); Lv.1 read-only from defaults)
    spell_meta = build_spell_creation_meta(class_id, sub_id)
    chosen_spells: Optional[List[str]] = None
    if spell_meta.has_spells:
        sp_ok, sp_err = validate_cantrip_selection(spell_meta, list(req.chosen_cantrips))
        if not sp_ok:
            raise HTTPException(status_code=400, detail=sp_err or "Cantrip ที่เลือกไม่ถูกต้อง")
        chosen_spells = list(req.chosen_cantrips) + [
            sp.id for sp in spell_meta.level1_spells_readonly
        ]

    try:
        player = character_creator.create_character(
            name=char_name,
            race=race_id,
            class_name=class_id,
            background=bg_id,
            stats=dict(req.base_stats),
            campaign_tone=req.campaign_tone or "classic",
            subclass=sub_id or None,
            fighting_style=fs_id,
            chosen_skills=list(req.chosen_skills),
            chosen_spells=chosen_spells,
            strict_skills=True,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    inv = player.setdefault("inventory", [])
    if not any(i.get("item_id") == "trail_rations" for i in inv):
        inv.append({"item_id": "trail_rations", "equipped": False, "quantity": 3})

    world = {
        "schema_version": state_manager.SUPPORTED_SCHEMA_VERSION,
        "character_name": char_name,
        "current_location": "town_riverside",
        "visited_rooms": ["town_riverside"],
        "cleared_rooms": [],
        "collected_loot": [],
        "dynamic_rooms": {},
        "game_time": {"day": 1, "period": "morning", "steps_since_period_start": 0},
        "quest_log": {"main": [], "side": []},
        "combat_state": None,
        "narrative_log": [],
        "action_suggestions": [],
    }

    state_manager.save_character(char_name, player)
    state_manager.save_world(char_name, world)
    session_store.set_session(char_name, player, world)
    return serialize_game_session(char_name, player, world)
