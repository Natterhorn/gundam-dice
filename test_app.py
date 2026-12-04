import unittest

from app import (
    CRIT_EFFECTS,
    crit_probabilities,
    damage_probabilities,
    disarm_damage_probabilities,
    format_percentage,
    render_page,
)


class ProbabilityTests(unittest.TestCase):
    def test_crit_threshold_probabilities(self):
        self.assertEqual(crit_probabilities(1), [(1, 0.2)])
        self.assertEqual(crit_probabilities(2), [(1, 0.36), (2, 0.04)])

    def test_percentages_are_rounded_to_two_decimal_places(self):
        self.assertEqual(format_percentage(0.123456), "12.35%")
        self.assertEqual(format_percentage(0.2), "20.00%")

    def test_disarm_rerolls_successes_and_replaces_original(self):
        self.assertEqual(disarm_damage_probabilities(1), [(1, 0.49)])
        self.assertEqual(disarm_damage_probabilities(1, success_floor=10), [(1, 0.01)])
        self.assertEqual(
            disarm_damage_probabilities(2),
            [(1, 0.7399), (2, 0.2401)],
        )

    def test_success_floor_applies_to_damage_and_crit_effects(self):
        self.assertEqual(
            damage_probabilities(1, success_floor=10),
            [(1, 0.1)],
        )
        self.assertEqual(
            damage_probabilities(1, "damage_1", success_floor=9),
            [(1, 0.2), (2, 0.2)],
        )
        self.assertEqual(
            damage_probabilities(1, "damage_1", success_floor=10),
            [(1, 0.1), (2, 0.1)],
        )

    def test_damage_probabilities_for_crit_effects(self):
        self.assertEqual(damage_probabilities(1), [(1, 0.7)])
        self.assertEqual(damage_probabilities(1, "damage_1"), [(1, 0.7), (2, 0.2)])
        self.assertEqual(
            damage_probabilities(1, "damage_2"),
            [(1, 0.7), (2, 0.2), (3, 0.2)],
        )
        self.assertEqual(
            damage_probabilities(1, "damage_3"),
            [(1, 0.7), (2, 0.2), (3, 0.2), (4, 0.2)],
        )
        self.assertEqual(
            damage_probabilities(1, "damage_4"),
            [(1, 0.7), (2, 0.2), (3, 0.2), (4, 0.2), (5, 0.2)],
        )
        self.assertEqual(
            damage_probabilities(1, "extra_dice"),
            [(1, 0.7), (2, 0.182), (3, 0.098)],
        )
        self.assertEqual(
            damage_probabilities(2, "damage_per_crit"),
            [(1, 0.91), (2, 0.61), (3, 0.24), (4, 0.04)],
        )

    def test_damage_results_include_effect_selector_and_crit_probabilities(self):
        page = render_page(
            dice_value="2",
            dice=2,
            crit_effect="damage_1",
            success_floor=6,
            success_floor_value="6",
        )
        self.assertIn("1 or more", page)
        self.assertIn("2 or more", page)
        self.assertIn("Damage probabilities", page)
        self.assertIn("Critical success probabilities", page)
        self.assertIn('value="damage_1" selected', page)
        self.assertIn('id="success-floor" name="success_floor"', page)
        self.assertIn('max="10" step="1" required', page)
        self.assertIn('value="6"', page)
        self.assertIn("36.00%", page)
        self.assertIn("4.00%", page)

    def test_disarm_results_hide_crit_information(self):
        page = render_page(
            dice_value="1",
            dice=1,
            disarm=True,
            crit_effect="damage_1",
        )
        self.assertIn("49.00%", page)
        self.assertIn('id="disarm" name="disarm" type="checkbox" checked', page)
        self.assertIn('id="crit-effect-group" disabled', page)
        self.assertNotIn('id="crit-effect-group" hidden', page)
        self.assertIn('<option value="none" selected>N/A</option>', page)
        self.assertIn('critEffectSelect.value = "none";', page)
        self.assertNotIn("Critical success probabilities", page)

    def test_crit_effect_options_are_available(self):
        page = render_page()
        for option in CRIT_EFFECTS.values():
            self.assertIn(option, page)


if __name__ == "__main__":
    unittest.main()
