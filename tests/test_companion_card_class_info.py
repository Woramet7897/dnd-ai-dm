"""tests/test_companion_card_class_info.py — Party companion card exposes class/level/stats/attacks/secret."""

import unittest

import state_manager
import validation
from api.serializers import serialize_drawer_party


def _player():
    return {"name": "STAR", "level": 1, "class": "Bard", "hp": {"current": 10, "max": 10}, "stats": {"CHA": 16}}


def _world(approval=60):
    comp = {
        "id": "elara_vane",
        "name": "เอลาร่า แวนด์ (Elara Vane)",
        "role": "อดีตทหารรับจ้าง · เงาแห่งวิมเบิร์ก",
        "hp": {"current": 14, "max": 14},
        "ac": 15,
        "stats": {"STR": 15, "DEX": 13, "CON": 14, "INT": 10, "WIS": 12, "CHA": 10},
        "attacks": [{"name": "Longsword", "attack_bonus": 4, "damage": "1d8+2", "damage_type": "slashing"}],
        "secret": "เคยถูกลอร์ดทิ้งกองทัพ",
        "approval": approval,
    }
    return {
        "current_location": "town_riverside",
        "party": {"companions": [comp], "former_companions": []},
        "companions_approval": {"elara_vane": {"approval": approval}},
        "generated_npcs": {},
    }


class TestCompanionCardClassInfo(unittest.TestCase):
    def test_infer_class_from_thai_and_english_role(self):
        from validators.entities import infer_npc_class
        self.assertEqual(infer_npc_class("อดีตทหารรับจ้าง"), "Fighter")
        self.assertEqual(infer_npc_class("แม่ชี"), "Cleric")
        self.assertEqual(infer_npc_class("Scout"), "Ranger")
        self.assertEqual(infer_npc_class("โจรสายลับ"), "Rogue")

    def test_validate_generated_npc_keeps_or_infers_class_level(self):
        a = validation.validate_generated_npc({"name": "Kael", "role": "x", "class": "Rogue", "level": 2}, player_level=2)
        self.assertEqual((a["class_name"], a["level"]), ("Rogue", 2))
        b = validation.validate_generated_npc({"name": "Mira", "role": "Scout archer"}, player_level=1)
        self.assertEqual((b["class_name"], b["level"]), ("Ranger", 1))

    def test_party_dto_includes_class_stats_attacks_and_gated_secret(self):
        dto = serialize_drawer_party(_player(), _world(approval=60)).companions[0]
        self.assertEqual(dto.class_name, "Fighter")
        self.assertEqual(dto.level, 1)
        self.assertEqual(dto.stats["STR"], 15)
        self.assertEqual(dto.attacks[0].name, "Longsword")
        self.assertIsNone(dto.secret)

        dto2 = serialize_drawer_party(_player(), _world(approval=70)).companions[0]
        self.assertEqual(dto2.secret, "เคยถูกลอร์ดทิ้งกองทัพ")


if __name__ == "__main__":
    unittest.main()
