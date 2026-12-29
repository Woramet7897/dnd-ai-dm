import copy
import unittest

import state_manager as sm
import validation
from state.companions import prepare_recruit
from api.serializers import CLASS_PRIORITY, serialize_drawer_party


class StoryBuildTests(unittest.TestCase):
    def recruit(self, cls="Fighter", **values):
        raw = {"name": "Karen", "class": cls, "role": "Guard", "persona_seed": "Resilient", **values}
        npc = validation.validate_generated_npc(raw, player_level=1)
        npc["id"] = "gen_npc_test"
        world = {"generated_npcs": {npc["id"]: npc}}
        entry = prepare_recruit(npc["id"], npc)
        comp = sm.recruit_companion(entry, world)["companion"]
        return comp, world

    def test_opening_extraction_to_party(self):
        player = {"name": "Hero", "level": 1, "hp": {"current": 10, "max": 10}}
        world = {"generated_npcs": {}, "current_location": "town_riverside"}
        data = {"generated_npcs": {"guard": {"name": "Karen", "class": "Fighter", "level": 1}},
                "state_updates": {"recruit_companion_id": "guard"}}
        out = validation.validate_extraction_output(data, world_state=world, player_state=player)
        sm.apply_state_updates(out["state_updates"], player, world)
        actor = world["party"]["companions"][0]
        self.assertEqual(actor["stats"], dict(STR=15, CON=14, DEX=13, WIS=12, INT=10, CHA=8))
        self.assertEqual(actor["hp"]["max"], 12)
        self.assertEqual(actor["attacks"][0]["attack_bonus"], 4)
        self.assertEqual(actor["stats"], world["generated_npcs"][actor["id"]]["stats"])
        self.assertEqual(serialize_drawer_party(player, world).companions[0].stats, actor["stats"])

    def test_class_priorities(self):
        for key, priority in CLASS_PRIORITY.items():
            with self.subTest(cls=key):
                c, _ = self.recruit(key, stats=dict(STR=10))
                self.assertEqual([c["stats"][s] for s in priority], [15, 14, 13, 12, 10, 8])

    def test_archer_growth_and_rejoin(self):
        c, w = self.recruit(combat_style="archer", stats=dict.fromkeys(CLASS_PRIORITY["fighter"], 20))
        self.assertEqual(c["stats"]["DEX"], 15)
        self.assertTrue(c["attacks"][0]["ranged"])
        sm.sync_companions_level(w, 5)
        self.assertEqual(c["stats"]["DEX"], 17)
        self.assertEqual(c["attacks"][0]["attack_bonus"], 6)
        self.assertEqual(c["attacks"][0]["damage"], "1d6+3")
        saved = copy.deepcopy(c)
        sm.dismiss_companion(c["id"], w)
        again = sm.recruit_companion(prepare_recruit(c["id"], w["generated_npcs"][c["id"]]), w)["companion"]
        for key in ("stats", "hp", "attacks", "ac", "persona_seed"):
            self.assertEqual(again[key], saved[key])

    def test_reject_malformed_style_and_scores(self):
        c, _ = self.recruit(combat_style=["archer"], stats={"STR": float("inf"), "CON": float("nan")})
        self.assertEqual(c["stats"]["STR"], 15)

    def test_armor_overrides_base_and_survives_level_up(self):
        c, w = self.recruit()
        player = {"inventory": [{"item_id": "chain_mail", "quantity": 1}]}
        self.assertEqual(c["ac"], 11)
        self.assertTrue(sm.equip_item_on_companion(c["id"], "chain_mail", player, w)[0])
        sm.sync_companions_level(w, 4)
        self.assertEqual(c["ac"], 16)
        self.assertTrue(sm.unequip_item_from_companion(c["id"], "chest", player, w)[0])
        self.assertEqual(c["ac"], 11)

    def test_authored_companion_unchanged(self):
        stats = dict(STR=12, DEX=16, CON=12, INT=10, WIS=14, CHA=10)
        c, _ = self.recruit(stats=stats, hp=22, ac=15, attacks=[dict(name="Rapier", damage="1d8+3")])
        self.assertEqual(c["stats"], stats)
        self.assertEqual(c["hp"]["max"], 22)
        self.assertEqual(c["attacks"][0]["name"], "Rapier")


if __name__ == "__main__":
    unittest.main()
