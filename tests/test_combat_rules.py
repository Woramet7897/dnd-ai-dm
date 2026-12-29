"""Deterministic combat checks using an in-memory battlemap."""
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import combat_manager as cm
import state_manager as sm
from api.serializers import get_combat_action_economy, get_available_check_bonuses


class CombatRules(unittest.TestCase):
    def setUp(self):
        self.p = {"id": "player", "side": "player", "hp": {"current": 20, "max": 20},
                  "stats": {"INT": 16}, "class": "Wizard", "ac": 14, "active_conditions": []}
        self.e = {"id": "e", "side": "enemy", "hp": {"current": 100, "max": 100},
                  "ac": 15, "active_conditions": []}
        self.cs = {"player_combatant": self.p, "enemies": [self.e], "companions": []}
        board = cm.init_battlemap(self.cs)
        board["terrain"] = [["floor"] * 10 for _ in range(8)]
        self.pos = board["positions"]
        self.pos.update(player={"x": 1, "y": 3}, e={"x": 7, "y": 3})
        self.bow = {"name": "Shortbow", "ranged": True, "attack_bonus": 5, "damage": "1d6"}
        self.blade = {"name": "Rapier", "finesse": True, "attack_bonus": 5, "damage": "1d8"}

    def attack(self, weapon, rolls):
        with patch.object(cm, "_roll_d20", side_effect=rolls):
            return cm.resolve_attack(self.p, self.e, weapon, self.cs)

    def spell(self, rolls):
        with patch.object(sm, "_roll_d20", side_effect=rolls):
            return sm.resolve_spell_attack(self.p, self.e, sm.get_spell_catalog({})["fire_bolt"], self.cs)

    def test_prone_distance(self):
        self.e["active_conditions"] = ["prone"]
        self.assertEqual(self.attack(self.bow, [4, 17])["raw_roll"], 4)
        self.assertEqual(self.spell([4, 17])["raw_roll"], 4)
        self.assertEqual(self.attack(self.blade, [4, 17])["raw_roll"], 17)

    def test_old_bow_without_ranged_flag_does_not_approach(self):
        self.e["active_conditions"] = ["prone"]
        old_bow = dict(self.bow)
        del old_bow["ranged"]
        self.assertEqual(self.attack(old_bow, [17, 4])["raw_roll"], 4)
        self.assertEqual(self.cs["movement_used_ft"], 0)

    def test_held_needs_hit_within_five_feet(self):
        self.e["active_conditions"] = ["held"]
        self.assertFalse(self.attack(self.bow, [2, 3])["hit"])
        self.assertFalse(self.attack(self.bow, [13, 14])["crit"])
        self.assertFalse(self.spell([1, 1])["hit"])
        self.assertFalse(self.spell([14, 15])["crit"])
        self.assertFalse(self.attack(self.blade, [2, 3])["hit"])
        self.assertTrue(self.attack(self.blade, [14, 15])["crit"])

    def test_threat_includes_other_enemies(self):
        other = dict(self.e, id="guard")
        self.cs["enemies"].append(other)
        self.pos["guard"] = {"x": 2, "y": 4}
        self.assertEqual(self.attack(self.bow, [18, 3])["raw_roll"], 3)
        self.assertEqual(self.spell([18, 3])["raw_roll"], 3)
        for cond in ("stunned", "sleeping", "blinded", "held"):
            other["active_conditions"] = [cond]
            self.assertEqual(self.attack(self.bow, [18])["raw_roll"], 18)
        other["active_conditions"] = []
        self.p["active_conditions"] = ["vow_of_enmity"]
        self.assertEqual(self.attack(self.bow, [15])["raw_roll"], 15)

    def test_sneak_needs_eligible_ally_and_resets(self):
        self.p["class"] = "Rogue"
        ally = {"id": "a", "hp": {"current": 12}, "side": "player"}
        self.cs["companions"].append(ally)
        self.pos["a"] = {"x": 1, "y": 1}
        self.assertFalse(self.attack(self.bow, [15])["sneak_attack_damage"])
        self.pos["a"] = {"x": 7, "y": 4}
        ally["active_conditions"] = ["stunned"]
        self.assertFalse(self.attack(self.bow, [15])["sneak_attack_damage"])
        ally["active_conditions"] = []
        self.assertFalse(self.attack(self.bow, [2])["sneak_attack_damage"])
        self.assertTrue(self.attack(self.bow, [15])["sneak_attack_damage"])
        self.assertFalse(self.attack(self.bow, [15])["sneak_attack_damage"])
        self.cs["round"] = 2
        self.assertTrue(self.attack(self.bow, [15])["sneak_attack_damage"])

    def test_sneak_weapon(self):
        self.p.update({"class": "Rogue", "active_conditions": ["hidden"]})
        self.assertFalse(self.attack(dict(self.blade, name="Maul", finesse=False), [14, 16])["sneak_attack_damage"])
        self.p["active_conditions"] = ["hidden"]
        self.assertTrue(self.attack(self.blade, [14, 16])["sneak_attack_damage"])

    def test_bardic_source_level(self):
        for level, die in [(4, "1d6"), (5, "1d8"), (10, "1d10"), (12, "1d10")]:
            bard = {"class": "Bard", "level": level, "bardic_inspiration": {"current": 1, "max": 1}}
            with patch.object(sm, "_roll_dice", return_value=3) as dice:
                sm.resolve_check("DEX", "medium", self.p, use_bardic_inspiration=True, buffer_state=bard)
                dice.assert_called_once_with(die)
            self.assertEqual(bard["bardic_inspiration"]["current"], 0)

    def test_inspired_ally_uses_donor_die(self):
        self.p.update({"class": "Bard", "level": 10, "bardic_inspiration": {"current": 1, "max": 1}})
        ally = dict(self.p, id="ally", level=1, active_conditions=[])
        option = next(b for b in get_available_check_bonuses(self.p, {}) if b.id == "bardic_inspiration")
        self.assertEqual(option.value, "1d10")
        cm.resolve_class_action(self.p, "bardic_inspiration", ally, self.cs)
        with patch.object(cm, "_roll_d20", return_value=13), patch.object(cm, "roll_dice", return_value=2) as dice:
            cm.resolve_attack(ally, self.e, self.bow)
            self.assertEqual(dice.call_args_list[0].args, ("1d10",))
        self.assertNotIn("bardic_inspired", cm._get_condition_set(ally))

    def test_reaction_charge_and_shield_duration(self):
        self.p.update(spell_slots={"1": {"current": 2, "max": 2}}, known_spells=["shield", "shield_spell"])
        world = {"combat_state": self.cs}
        self.cs.update(round=1, turn_order=[], round_log=[])
        result = sm.cast_spell(self.p, self.p, "shield_spell", self.p, world)
        self.assertTrue(result["success"])
        self.assertEqual(result["action_cost"], "reaction")
        self.assertFalse(sm.cast_spell(self.p, self.p, "shield", self.p, world)["success"])
        self.assertEqual(self.p["spell_slots"]["1"]["current"], 1)
        self.assertIn("shielded", cm._get_condition_set(self.p))
        cm.resolve_round(self.cs)
        self.assertIn("shielded", cm._get_condition_set(self.p))
        self.assertEqual(get_combat_action_economy(self.p, self.p, self.cs).reaction_remaining, 1)
        cm.resolve_round(self.cs)
        self.assertNotIn("shielded", cm._get_condition_set(self.p))

    def test_spell_inspiration_once_per_cast(self):
        self.p["active_conditions"] = [{"condition": "bardic_inspired", "die": "1d10"}]
        spell = sm.get_spell_catalog({})["scorching_ray"]
        with patch.object(sm, "_roll_d20", return_value=6), patch.object(sm, "_roll_dice", return_value=6) as dice:
            result = sm.resolve_spell_attack(self.p, self.e, spell, self.cs)
        self.assertEqual([r["hit"] for r in result["ray_results"]], [True, False, False])
        self.assertEqual(sum(c.args == ("1d10",) for c in dice.call_args_list), 1)
        self.assertNotIn("bardic_inspired", cm._get_condition_set(self.p))

    def test_dazed_blocks_reaction(self):
        self.p["active_conditions"] = ["dazed"]
        self.p["spell_slots"] = {"1": {"current": 1, "max": 1}}
        self.assertEqual(get_combat_action_economy(self.p, self.p, self.cs).reaction_remaining, 0)
        res = sm.cast_spell(self.p, self.p, "shield", self.p, {"combat_state": self.cs})
        self.assertFalse(res["success"])
        self.assertEqual(self.p["spell_slots"]["1"]["current"], 1)

    def test_reaction_independent(self):
        self.cs["bonus_actions_used"] = 1
        econ = get_combat_action_economy(self.p, self.p, self.cs)
        self.assertEqual(econ.bonus_remaining, 0)
        self.assertEqual(econ.reaction_remaining, 1)


if __name__ == "__main__":
    unittest.main()
