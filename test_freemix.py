"""Free-mix live Verdicts from balldontlie's free tier (radiosilence-0kr.4).

With the free mix selected, each followed team with a game under way gets its Verdict from balldontlie's
free-tier score and clock, judged by the fan's Presets with the shipped Judge from and Freeze at. Tests read
recorded balldontlie answers through the team rows JSON seam, never the module's internals.
"""

import os
import unittest
from datetime import datetime
from unittest import mock

os.environ["TZ"] = "America/Chicago"
import time
time.tzset()

import freemix
from app import DATA_SOURCE, respond
from presets import Settings

GAME_DAY = datetime(2026, 10, 23).date()
NOW = datetime(2026, 10, 23, 19, 0).astimezone()


def team(abbreviation, full_name=None, city=None, name=None):
    return {"id": abs(hash(abbreviation)) % 1000, "abbreviation": abbreviation,
            "full_name": full_name or f"City {abbreviation}",
            "city": city or "City", "name": name or abbreviation}


def game(game_id, home, away, home_score, away_score, period, clock, status_state,
         date="2026-10-23", datetime_="2026-10-23T23:10:00.000Z"):
    return {"id": game_id, "date": date, "season": 2026, "status": clock, "status_state": status_state,
            "period": period, "time": clock, "postseason": False,
            "home_team_score": home_score, "visitor_team_score": away_score,
            "datetime": datetime_, "home_team": home, "visitor_team": away}


DAL = team("DAL", "Dallas Mavericks", "Dallas", "Mavericks")
HOU = team("HOU", "Houston Rockets", "Houston", "Rockets")


def board_for(games):
    def get(url):
        return {"data": games, "meta": {"per_page": 100}}
    return freemix.Board("test-key", get, clock=lambda: 0)


class FreeMixRowsTest(unittest.TestCase):
    def respond_as_free_mix(self, path, board, history=None, pre_game_lines=None):
        def raising(url):
            raise AssertionError(f"the free-mix copy read ESPN {url} instead of balldontlie")
        with mock.patch.dict(os.environ, {DATA_SOURCE: "free-mix"}):
            return respond(path, NOW, raising, freemix_board=board,
                            freemix_history=history or freemix.History(),
                            pre_game_lines=pre_game_lines)

    def test_a_blowout_from_judge_from_on_is_stay_away(self):
        # Dallas trails by 20 with 6:00 left in the 4th: the opponent's chance is near certain.
        history = freemix.History()
        # Seed the record from the first half so the blown-out team has a history to judge.
        history.observe([game(1, HOU, DAL, 50, 48, 2, "6:00", "in_progress")])
        history.observe([game(1, HOU, DAL, 100, 80, 4, "6:00", "in_progress")])
        board = board_for([game(1, HOU, DAL, 100, 80, 4, "6:00", "in_progress")])
        status, _, body = self.respond_as_free_mix("/rows?teams=DAL&presets=blow", board, history)
        import json
        rows = json.loads(body)["rows"]
        self.assertEqual(rows[0]["verdict"], "Stay away")

    def test_a_blowout_before_judge_from_is_too_early_to_call(self):
        history = freemix.History()
        history.observe([game(1, HOU, DAL, 30, 10, 2, "11:00", "in_progress")])
        board = board_for([game(1, HOU, DAL, 30, 10, 2, "11:00", "in_progress")])
        status, _, body = self.respond_as_free_mix("/rows?teams=DAL&presets=blow", board, history)
        import json
        rows = json.loads(body)["rows"]
        self.assertEqual(rows[0]["verdict"], "Too early to call")

    def test_the_server_records_each_score_and_clock_as_it_polls(self):
        history = freemix.History()
        first = game(1, HOU, DAL, 50, 48, 2, "6:00", "in_progress")
        history.observe([first])
        self.assertEqual(len(history.for_game(1)), 1)
        # A stalled clock appends nothing.
        history.observe([game(1, HOU, DAL, 50, 48, 2, "6:00", "in_progress")])
        self.assertEqual(len(history.for_game(1)), 1)
        history.observe([game(1, HOU, DAL, 52, 48, 2, "5:30", "in_progress")])
        moments = history.for_game(1)
        self.assertEqual(len(moments), 2)
        self.assertEqual((moments[0]["home"], moments[0]["away"]), (50, 48))
        self.assertEqual((moments[1]["home"], moments[1]["away"]), (52, 48))

    def test_a_close_game_watches_under_close_games_from_the_record(self):
        history = freemix.History()
        history.observe([game(2, HOU, DAL, 50, 50, 2, "6:00", "in_progress")])
        history.observe([game(2, HOU, DAL, 100, 99, 4, "6:00", "in_progress")])
        board = board_for([game(2, HOU, DAL, 100, 99, 4, "6:00", "in_progress")])
        status, _, body = self.respond_as_free_mix("/rows?teams=DAL&presets=close", board, history)
        import json
        rows = json.loads(body)["rows"]
        self.assertEqual(rows[0]["verdict"], "Watch")

    def test_a_slow_pace_stays_away_under_high_scoring_games_from_the_record(self):
        history = freemix.History()
        history.observe([game(3, HOU, DAL, 40, 38, 2, "6:00", "in_progress")])
        history.observe([game(3, HOU, DAL, 80, 78, 4, "6:00", "in_progress")])
        board = board_for([game(3, HOU, DAL, 80, 78, 4, "6:00", "in_progress")])
        status, _, body = self.respond_as_free_mix("/rows?teams=DAL&presets=high", board, history)
        import json
        rows = json.loads(body)["rows"]
        self.assertEqual(rows[0]["verdict"], "Stay away")

    def odds_lines(self, favorite, margin):
        import pre_game_line
        listing = [{"commence_time": "2026-10-23T23:10:00Z", "home_team": "Houston Rockets",
                    "away_team": "Dallas Mavericks", "bookmakers": [
                        {"markets": [{"key": "spreads", "outcomes": [
                            {"name": "Houston Rockets",
                             "point": -margin if favorite == "Houston Rockets" else margin},
                            {"name": "Dallas Mavericks",
                             "point": -margin if favorite == "Dallas Mavericks" else margin}]}]}]}]
        lines = pre_game_line.PreGameLines("odds-key", lambda url: listing)
        lines.refresh(datetime(2026, 10, 23, 17, 0).astimezone())  # before tip-off, so it is kept
        return lines

    def test_the_pre_game_line_is_the_prior_and_a_toss_up_without_one(self):
        # Houston leads Dallas by 13 with 6:00 left in the 4th: a toss-up reads Watch,
        # while Houston favored by 6 reads Stay away.
        import json
        early = game(4, HOU, DAL, 50, 48, 2, "6:00", "in_progress")
        late = game(4, HOU, DAL, 93, 80, 4, "6:00", "in_progress")
        history = freemix.History()
        history.observe([early])
        history.observe([late])
        board = board_for([late])
        _, _, body = self.respond_as_free_mix("/rows?teams=DAL&presets=blow", board, history)
        self.assertEqual(json.loads(body)["rows"][0]["verdict"], "Watch")
        history = freemix.History()
        history.observe([early])
        history.observe([late])
        _, _, body = self.respond_as_free_mix("/rows?teams=DAL&presets=blow", board, history,
                                              pre_game_lines=self.odds_lines("Houston Rockets", 6.0))
        rows = json.loads(body)["rows"]
        self.assertEqual(rows[0]["verdict"], "Stay away")
        self.assertEqual(rows[0]["pre_game_line"], "HOU -6")

    def test_the_phone_gets_only_the_verdict_and_its_detail(self):
        import json
        history = freemix.History()
        history.observe([game(5, HOU, DAL, 61, 58, 2, "6:00", "in_progress")])
        history.observe([game(5, HOU, DAL, 113, 87, 4, "6:00", "in_progress")])
        board = board_for([game(5, HOU, DAL, 113, 87, 4, "6:00", "in_progress")])
        status, content_type, body = self.respond_as_free_mix("/rows?teams=DAL&presets=blow", board,
                                                              history)
        self.assertEqual(status, 200)
        payload = body.decode()
        for spoiler in ["113", "87", "61", "58", "%", "0.98",
                        "3:00", "6:00", "4th", "Qtr", "Final", "final", "overtime",
                        "23:10"]:
            self.assertNotIn(spoiler, payload, spoiler)
        row = json.loads(body)["rows"][0]
        self.assertEqual(set(row), {"team", "verdict", "detail", "next_game", "opponent",
                                    "highlights", "logo", "pre_game_line"})
        self.assertIsNone(row["next_game"])

    def test_the_page_source_carries_no_score_clock_or_percentage(self):
        import re
        history = freemix.History()
        history.observe([game(6, HOU, DAL, 61, 57, 2, "6:00", "in_progress")])
        history.observe([game(6, HOU, DAL, 117, 104, 4, "6:00", "in_progress")])
        board = board_for([game(6, HOU, DAL, 117, 104, 4, "6:00", "in_progress")])
        with mock.patch.dict(os.environ, {DATA_SOURCE: "free-mix"}):
            status, content_type, body = respond(
                "/?teams=DAL&presets=blow", NOW, lambda url: (_ for _ in ()).throw(
                    AssertionError(f"the free-mix copy read {url}")),
                freemix_board=board, freemix_history=history)
        self.assertEqual(status, 200)
        page = body.decode()
        # The scores name no number the fan's own settings also name: 117 and 104 appear
        # nowhere in the setup gear's sliders, unlike a short count the settings share.
        for spoiler in ["117", "104"]:
            self.assertNotIn(spoiler, page, spoiler)
        summaries = re.findall(r"<summary>(.*?)</summary>", page, re.S)
        self.assertTrue(summaries)
        for summary in summaries:
            for spoiler in ["3:00", "6:00", "4th", "Qtr", "%", "Final", "23:10",
                            "7:30 PM", ".98", "0.9"]:
                self.assertNotIn(spoiler, summary, spoiler)

    def test_a_started_card_names_only_the_opponent(self):
        history = freemix.History()
        ind = team("IND", "Indiana Pacers", "Indiana", "Pacers")
        mia = team("MIA", "Miami Heat", "Miami", "Heat")
        history.observe([game(7, mia, ind, 88, 91, 3, "5:00", "in_progress")])
        board = board_for([game(7, mia, ind, 88, 91, 3, "5:00", "in_progress")])
        with mock.patch.dict(os.environ, {DATA_SOURCE: "free-mix"}):
            _, _, body = respond(
                "/?teams=IND&presets=blow", NOW, lambda url: (_ for _ in ()).throw(
                    AssertionError(f"the free-mix copy read {url}")),
                freemix_board=board, freemix_history=history)
        page = body.decode()
        self.assertIn("at MIA", page)
        import re
        summaries = re.findall(r"<summary>(.*?)</summary>", page, re.S)
        self.assertTrue(summaries)
        for summary in summaries:
            for spoiler in ["Today", "Sat", "7:30 PM", "12:00 PM", "post", "final",
                            "overtime", "Final"]:
                self.assertNotIn(spoiler, summary, spoiler)
        with mock.patch.dict(os.environ, {DATA_SOURCE: "free-mix"}):
            _, _, body = respond(
                "/?teams=MIA&presets=blow", NOW, lambda url: (_ for _ in ()).throw(
                    AssertionError(f"the free-mix copy read {url}")),
                freemix_board=board, freemix_history=history)
        self.assertIn("vs IND", body.decode())

    def test_a_name_balldontlie_does_not_list_gets_its_own_row(self):
        import json
        board = board_for([])
        _, _, body = self.respond_as_free_mix("/rows?teams=ZZZ&presets=blow", board,
                                              freemix.History())
        row = json.loads(body)["rows"][0]
        self.assertIn("balldontlie", row["detail"])
        self.assertIn("ZZZ", row["detail"])

    def test_wins_for_my_team_waits_for_the_final(self):
        import json
        history = freemix.History()
        history.observe([game(8, HOU, DAL, 50, 48, 2, "6:00", "in_progress")])
        board = board_for([game(8, HOU, DAL, 50, 48, 2, "6:00", "in_progress")])
        _, _, body = self.respond_as_free_mix("/rows?teams=DAL&presets=wins", board, history)
        self.assertEqual(json.loads(body)["rows"][0]["verdict"], "Too early to call")
        history = freemix.History()
        history.observe([game(9, HOU, DAL, 90, 110, 4, "Final", "final")])
        board = board_for([game(9, HOU, DAL, 90, 110, 4, "Final", "final")])
        _, _, body = self.respond_as_free_mix("/rows?teams=DAL&presets=wins", board, history)
        self.assertEqual(json.loads(body)["rows"][0]["verdict"], "Watch")

    def test_polling_reads_one_league_answer_per_cycle_and_backs_off_when_refused(self):
        import urllib.error
        asked = []
        day = GAME_DAY

        def get(url):
            asked.append(url)
            return {"data": [], "meta": {"per_page": 100}}
        board = freemix.Board("key", get, clock=lambda: 0)
        first = board.games_for(day)
        second = board.games_for(day)
        self.assertEqual(len(asked), 1)
        self.assertIs(first, second)
        self.assertEqual(asked[0], freemix.games_url(day))

        refused = []

        def failing(url):
            refused.append(url)
            raise urllib.error.URLError("rate limited")
        clock = [1000.0]
        board = freemix.Board("key", failing, clock=lambda: clock[0])
        board.games_for(day)
        board.games_for(day)  # still backing off: no second fetch
        self.assertEqual(len(refused), 1)
        clock[0] += freemix.BACKOFF_SECONDS + 1
        board.games_for(day)  # the wait is over: it tries again
        self.assertEqual(len(refused), 2)


if __name__ == "__main__":
    unittest.main()
