"""Tests for winprob.py, the iOS copy's own win probability, and docs/research/fit_winprob.py, which fits it.

The fit is checked on small hand-made games, never on the saved season, so the suite needs no network and no cache.
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "docs", "research"))

import fit_winprob  # noqa: E402
import winprob  # noqa: E402
from winprob import home_win_chance  # noqa: E402


def game(home_score, away_score, plays, spread=None):
    """A finished game in ESPN's summary shape, with the home side DAL and the Pre-Game Line from `spread`.

    The pickcenter entry is always present, so a None spread is a game with no line and no test branches on it.
    """
    return {
        "header": {"competitions": [{"competitors": [
            {"homeAway": "home", "score": str(home_score), "team": {"id": "6", "abbreviation": "DAL"}},
            {"homeAway": "away", "score": str(away_score), "team": {"id": "2", "abbreviation": "BOS"}},
        ]}]},
        "plays": plays,
        "pickcenter": [{"spread": spread}],
    }


def play(play_id, period, clock, home_score, away_score):
    return {"id": play_id, "period": {"number": period}, "clock": {"displayValue": clock},
            "type": {"text": "Jump Shot"}, "homeScore": home_score, "awayScore": away_score}


# Home leads 10 with 3:00 left in the 4th and wins; home trails by 10 at the same moment and loses.
HOME_LEADS_AND_WINS = game(110, 98, [
    play("1", 4, "3:00", 100, 90),
    play("2", 4, "0:00", 110, 98),
])
HOME_TRAILS_AND_LOSES = game(98, 110, [
    play("3", 4, "3:00", 90, 100),
    play("4", 4, "0:00", 98, 110),
])
THREE_GAMES = [HOME_LEADS_AND_WINS, HOME_TRAILS_AND_LOSES, game(100, 99, [
    play("5", 1, "11:00", 2, 0), play("6", 2, "5:00", 50, 40), play("7", 3, "1:00", 80, 79)])]

# Dallas trails by 15 with 8:00 left in the 4th and loses by 5. Sigma 0.28, the constants shipped before the
# safety check, calls Stay away at 8:00, inside the Judging window, while the opponent's chance is 99.3%.
LOST_BY_FIVE = game(90, 95, [
    play("8", 4, "8:00", 80, 95),
    play("9", 4, "5:00", 85, 95),
    play("10", 4, "0:00", 90, 95),
])


class WinProbabilityTest(unittest.TestCase):
    def test_tied_at_tip_off_with_no_line_is_even(self):
        self.assertEqual(home_win_chance(0, 2880), 0.5)

    def test_a_missing_line_counts_as_an_even_line(self):
        # Phi(4 / (0.35 * sqrt(900))) = Phi(0.3810), from statistics.NormalDist.
        self.assertAlmostEqual(home_win_chance(4, 900, None), 0.6484, places=4)

    def test_a_big_late_lead_is_near_certain(self):
        self.assertGreater(home_win_chance(20, 60), 0.999)

    def test_a_big_late_deficit_is_near_zero(self):
        self.assertLess(home_win_chance(-20, 60), 0.001)

    def test_a_five_point_lead_with_twelve_minutes_left_matches_the_known_value(self):
        # Phi(5 / (0.33 * sqrt(720))) = Phi(0.5647), from statistics.NormalDist.
        self.assertAlmostEqual(home_win_chance(5, 720, None, sigma=0.33, spread_weight=0.0), 0.7138, places=4)

    def test_a_home_favorite_by_4_5_starts_above_even(self):
        # Phi(4.5 / (0.33 * sqrt(2880))) = Phi(0.2541), from statistics.NormalDist.
        self.assertAlmostEqual(home_win_chance(0, 2880, -4.5, sigma=0.33, spread_weight=1.0), 0.6003, places=4)

    def test_a_home_underdog_by_4_5_starts_below_even(self):
        self.assertLess(home_win_chance(0, 2880, 4.5, sigma=0.33, spread_weight=1.0), 0.5)

    def test_the_same_lead_is_worth_more_with_less_time_left(self):
        self.assertGreater(home_win_chance(5, 60), home_win_chance(5, 720))

    def test_a_lead_at_the_final_buzzer_is_decided(self):
        self.assertGreater(home_win_chance(2, 0), 0.999)


class FitTest(unittest.TestCase):
    def test_counts_each_finished_game(self):
        self.assertEqual(fit_winprob.fit(THREE_GAMES).games, 3)

    def test_counts_every_play_that_carries_a_score(self):
        self.assertEqual(fit_winprob.fit(THREE_GAMES).plays, 7)

    def test_ignores_espn_win_probability_values(self):
        # ESPN's per-play percentages are facts the fit must never read, so wrong ones must not move it.
        bogus = [{"playId": "1", "homeWinPercentage": 0.01}, {"playId": "2", "homeWinPercentage": 0.99}]
        with_bogus = fit_winprob.fit([dict(game(110, 98, HOME_LEADS_AND_WINS["plays"]), winprobability=bogus)])
        without = fit_winprob.fit([HOME_LEADS_AND_WINS])
        self.assertEqual(with_bogus, without)

    def test_a_game_with_no_line_counts_as_an_even_line(self):
        no_line = fit_winprob.fit([HOME_LEADS_AND_WINS, HOME_TRAILS_AND_LOSES])
        even_line = fit_winprob.fit([game(110, 98, HOME_LEADS_AND_WINS["plays"], spread=0.0),
                                     game(98, 110, HOME_TRAILS_AND_LOSES["plays"], spread=0.0)])
        self.assertEqual(no_line, even_line)

    def test_the_fitted_model_reads_a_lead_that_wins_as_a_lead(self):
        fit = fit_winprob.fit([HOME_LEADS_AND_WINS, HOME_TRAILS_AND_LOSES])
        self.assertGreater(home_win_chance(10, 180, None, fit.sigma, fit.spread_weight), 0.5)
        self.assertLess(home_win_chance(-10, 180, None, fit.sigma, fit.spread_weight), 0.5)

    def test_the_fit_calls_no_stay_away_in_a_game_lost_by_five(self):
        fitted = fit_winprob.fit([LOST_BY_FIVE])
        new, _ = fit_winprob.first_stay_away_moments(LOST_BY_FIVE, fitted.sigma, fitted.spread_weight)
        self.assertIsNone(new)


class ShippedModelTest(unittest.TestCase):
    def test_the_shipped_constants_call_no_stay_away_in_a_game_lost_by_five(self):
        new, _ = fit_winprob.first_stay_away_moments(LOST_BY_FIVE, winprob.SIGMA, winprob.SPREAD_WEIGHT)
        self.assertIsNone(new)


if __name__ == "__main__":
    unittest.main()
