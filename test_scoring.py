import unittest

import scoring


class TestScoring(unittest.TestCase):
    def test_generate_perfect_centers_bounds(self):
        centers = scoring.generate_perfect_centers(rounds=20)
        self.assertEqual(len(centers), 20)
        for c in centers:
            self.assertGreaterEqual(c, 4.00)
            self.assertLessEqual(c, 8.50)
            self.assertEqual(c, round(c, 2))

    def test_boundaries_fast_round_c_4_00(self):
        c = 4.00
        cases = [
            (2.99, "RAW", 5.00, 1.01),
            (3.00, "UNDER", 1.00, 1.00),
            (3.49, "UNDER", 0.51, 0.51),
            (3.50, "PERFECT", 0.00, 0.50),
            (4.50, "PERFECT", 0.00, 0.50),
            (4.51, "OVER", 0.51, 0.51),
            (5.00, "OVER", 1.00, 1.00),
            (5.01, "BURNT", 5.00, 1.01),
        ]
        for tap, expected_stage, expected_disp, expected_raw in cases:
            with self.subTest(tap=tap):
                res = scoring.score_tap(c, tap)
                self.assertEqual(res["stage"], expected_stage)
                self.assertEqual(res["displayed_score"], expected_disp)
                self.assertEqual(res["raw_deviation"], expected_raw)
                self.assertFalse(res["timed_out"])

    def test_boundaries_slow_round_c_8_50(self):
        c = 8.50
        cases = [
            (7.49, "RAW", 5.00, 1.01),
            (7.50, "UNDER", 1.00, 1.00),
            (8.00, "PERFECT", 0.00, 0.50),
            (9.00, "PERFECT", 0.00, 0.50),
            (9.50, "OVER", 1.00, 1.00),
            (9.51, "BURNT", 5.00, 1.01),
        ]
        for tap, expected_stage, expected_disp, expected_raw in cases:
            with self.subTest(tap=tap):
                res = scoring.score_tap(c, tap)
                self.assertEqual(res["stage"], expected_stage)
                self.assertEqual(res["displayed_score"], expected_disp)
                self.assertEqual(res["raw_deviation"], expected_raw)

    def test_rounding_to_two_decimal_places(self):
        res_down = scoring.score_tap(5.00, 4.504)
        self.assertEqual(res_down["tap_time"], 4.50)
        self.assertEqual(res_down["stage"], "PERFECT")
        self.assertEqual(res_down["raw_deviation"], 0.50)

        res_up = scoring.score_tap(5.00, 5.506)
        self.assertEqual(res_up["tap_time"], 5.51)
        self.assertEqual(res_up["stage"], "OVER")
        self.assertEqual(res_up["displayed_score"], 0.51)

    def test_afk_timeout_loses_tiebreaker_against_early_raw_tap(self):
        c = 8.50
        afk_res = scoring.score_tap(c, None)
        raw_res = scoring.score_tap(c, 2.00)

        self.assertEqual(afk_res["stage"], "BURNT")
        self.assertEqual(afk_res["displayed_score"], 5.00)
        self.assertEqual(afk_res["raw_deviation"], 10.00)
        self.assertTrue(afk_res["timed_out"])

        self.assertEqual(raw_res["stage"], "RAW")
        self.assertEqual(raw_res["displayed_score"], 5.00)
        self.assertEqual(raw_res["raw_deviation"], 6.50)

        players = [
            {"id": "p_afk", "nickname": "AFK", "is_host": False},
            {"id": "p_raw", "nickname": "RawTapper", "is_host": True},
        ]
        rounds = [
            {
                "results": [
                    {"player_id": "p_afk", **afk_res},
                    {"player_id": "p_raw", **raw_res},
                ]
            }
        ]
        summary = scoring.compute_podium_and_group_score(players, rounds)
        self.assertEqual(summary["podium"][0]["player_id"], "p_raw")
        self.assertEqual(summary["podium"][1]["player_id"], "p_afk")
        self.assertEqual(summary["group_score"], 5.00)

    def test_podium_tiebreak_and_group_average_solo_and_multi(self):
        players = [
            {"id": "p1", "nickname": "Alice", "is_host": True},
            {"id": "p2", "nickname": "Bob", "is_host": False},
        ]
        # Both get 3/3 Perfect (0.00 displayed), but Bob has smaller raw deviation.
        rounds = [
            {
                "results": [
                    {"player_id": "p1", "stage": "PERFECT", "displayed_score": 0.00, "raw_deviation": 0.30},
                    {"player_id": "p2", "stage": "PERFECT", "displayed_score": 0.00, "raw_deviation": 0.10},
                ]
            },
            {
                "results": [
                    {"player_id": "p1", "stage": "PERFECT", "displayed_score": 0.00, "raw_deviation": 0.25},
                    {"player_id": "p2", "stage": "PERFECT", "displayed_score": 0.00, "raw_deviation": 0.15},
                ]
            },
            {
                "results": [
                    {"player_id": "p1", "stage": "UNDER", "displayed_score": 0.70, "raw_deviation": 0.70},
                    {"player_id": "p2", "stage": "UNDER", "displayed_score": 0.70, "raw_deviation": 0.70},
                ]
            },
        ]
        summary = scoring.compute_podium_and_group_score(players, rounds)
        self.assertEqual(summary["podium"][0]["player_id"], "p2")
        self.assertEqual(summary["podium"][0]["rank"], 1)
        self.assertEqual(summary["podium"][1]["player_id"], "p1")
        self.assertEqual(summary["group_score"], 0.70)
        self.assertEqual(summary["group_raw_deviation"], 1.10)

        solo = scoring.compute_podium_and_group_score(
            [{"id": "s1", "nickname": "Solo", "is_host": True}],
            [{"results": [{"player_id": "s1", "stage": "OVER", "displayed_score": 0.80, "raw_deviation": 0.80}]}],
        )
        self.assertEqual(solo["player_count"], 1)
        self.assertEqual(solo["group_score"], 0.80)


if __name__ == "__main__":
    unittest.main()
