"""Free-mix live Verdicts from balldontlie's free tier (radiosilence-0kr.4).

With the free mix selected, each followed team with a game under way gets its Verdict from balldontlie's
free-tier score and clock, judged by the fan's Presets with the shipped Judge from and Freeze at. Tests read
recorded balldontlie answers through the team rows JSON seam, never the module's internals.
"""

import json
import os
import re
import unittest
import urllib.error
import warnings
from datetime import datetime
from unittest import mock

os.environ["TZ"] = "America/Chicago"
import time
time.tzset()

import freemix
import pre_game_line
from app import DATA_SOURCE, respond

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


def respond_as_free_mix(path, board, history=None, pre_game_lines=None):
    """The team rows JSON seam on the free mix: ESPN is never read."""
    def raising(url):
        raise AssertionError(f"the free-mix copy read ESPN {url} instead of balldontlie")
    with mock.patch.dict(os.environ, {DATA_SOURCE: "free-mix"}):
        return respond(path, NOW, raising, freemix_board=board,
                        freemix_history=history or freemix.History(),
                        pre_game_lines=pre_game_lines)


class FreeMixRowsTest(unittest.TestCase):

    def test_a_blowout_from_judge_from_on_is_stay_away(self):
        # Dallas trails by 20 with 6:00 left in the 4th: the opponent's chance is near certain.
        history = freemix.History()
        # Seed the record from the first half so the blown-out team has a history to judge.
        history.observe([game(1, HOU, DAL, 50, 48, 2, "6:00", "in_progress")])
        history.observe([game(1, HOU, DAL, 100, 80, 4, "6:00", "in_progress")])
        board = board_for([game(1, HOU, DAL, 100, 80, 4, "6:00", "in_progress")])
        status, _, body = respond_as_free_mix("/rows?teams=DAL&presets=blow", board, history)
        rows = json.loads(body)["rows"]
        self.assertEqual(rows[0]["verdict"], "Stay away")

    def test_a_blowout_before_judge_from_is_too_early_to_call(self):
        history = freemix.History()
        history.observe([game(1, HOU, DAL, 30, 10, 2, "11:00", "in_progress")])
        board = board_for([game(1, HOU, DAL, 30, 10, 2, "11:00", "in_progress")])
        status, _, body = respond_as_free_mix("/rows?teams=DAL&presets=blow", board, history)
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
        status, _, body = respond_as_free_mix("/rows?teams=DAL&presets=close", board, history)
        rows = json.loads(body)["rows"]
        self.assertEqual(rows[0]["verdict"], "Watch")

    def test_a_slow_pace_stays_away_under_high_scoring_games_from_the_record(self):
        history = freemix.History()
        history.observe([game(3, HOU, DAL, 40, 38, 2, "6:00", "in_progress")])
        history.observe([game(3, HOU, DAL, 80, 78, 4, "6:00", "in_progress")])
        board = board_for([game(3, HOU, DAL, 80, 78, 4, "6:00", "in_progress")])
        status, _, body = respond_as_free_mix("/rows?teams=DAL&presets=high", board, history)
        rows = json.loads(body)["rows"]
        self.assertEqual(rows[0]["verdict"], "Stay away")

    def odds_lines(self, favorite, margin):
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
        early = game(4, HOU, DAL, 50, 48, 2, "6:00", "in_progress")
        late = game(4, HOU, DAL, 93, 80, 4, "6:00", "in_progress")
        history = freemix.History()
        history.observe([early])
        history.observe([late])
        board = board_for([late])
        _, _, body = respond_as_free_mix("/rows?teams=DAL&presets=blow", board, history)
        self.assertEqual(json.loads(body)["rows"][0]["verdict"], "Watch")
        history = freemix.History()
        history.observe([early])
        history.observe([late])
        _, _, body = respond_as_free_mix("/rows?teams=DAL&presets=blow", board, history,
                                              pre_game_lines=self.odds_lines("Houston Rockets", 6.0))
        rows = json.loads(body)["rows"]
        self.assertEqual(rows[0]["verdict"], "Stay away")
        self.assertEqual(rows[0]["pre_game_line"], "HOU -6")

    def test_the_phone_gets_only_the_verdict_and_its_detail(self):
        history = freemix.History()
        history.observe([game(5, HOU, DAL, 61, 58, 2, "6:00", "in_progress")])
        history.observe([game(5, HOU, DAL, 113, 87, 4, "6:00", "in_progress")])
        board = board_for([game(5, HOU, DAL, 113, 87, 4, "6:00", "in_progress")])
        status, content_type, body = respond_as_free_mix("/rows?teams=DAL&presets=blow", board,
                                                              history)
        self.assertEqual(status, 200)
        payload = body.decode()
        # The badge URL carries the team's stable league id, whose digits can read as a score
        # (Dallas's id holds "61"), so the scan runs without it: the id never changes with the game.
        redacted = re.sub(r'"logo": "[^"]*"', '"logo": ""', payload)
        for spoiler in ["113", "87", "61", "58", "%", "0.98",
                        "3:00", "6:00", "4th", "Qtr", "Final", "final", "overtime",
                        "23:10"]:
            self.assertNotIn(spoiler, redacted, spoiler)
        row = json.loads(body)["rows"][0]
        self.assertEqual(set(row), {"team", "verdict", "detail", "next_game", "opponent",
                                    "highlights", "logo", "pre_game_line"})
        self.assertIsNone(row["next_game"])

    def test_the_page_source_carries_no_score_clock_or_percentage(self):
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

    def test_a_started_card_shows_the_opponent_logo_from_the_nba_server(self):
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
        self.assertIn(f'<img class="opp" src="{freemix.nba_logo("MIA")}" alt="MIA">', page)
        self.assertIn("cdn.nba.com", freemix.nba_logo("MIA"))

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
        self.assertIn(f'<img class="opp" src="{freemix.nba_logo("MIA")}" alt="MIA">', page)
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
        self.assertIn(f'<img class="opp" src="{freemix.nba_logo("IND")}" alt="IND">',
                      body.decode())

    def test_a_pregame_card_shows_the_opponent_logo(self):
        tonight = {"id": 25, "date": "2026-10-23", "season": 2026, "status": "7:30 PM CT",
                   "status_state": "scheduled", "period": 0, "time": None, "postseason": False,
                   "home_team_score": 0, "visitor_team_score": 0,
                   "datetime": "2026-10-23T23:10:00.000Z",
                   "home_team": HOU, "visitor_team": DAL}
        board = board_for([tonight])
        with mock.patch.dict(os.environ, {DATA_SOURCE: "free-mix"}):
            _, _, body = respond(
                "/?teams=DAL&presets=blow", NOW, lambda url: (_ for _ in ()).throw(
                    AssertionError(f"the free-mix copy read {url}")),
                freemix_board=board, freemix_history=freemix.History())
        page = body.decode()
        self.assertIn(f'<img class="opp" src="{freemix.nba_logo("HOU")}" alt="HOU">', page)

    def test_an_opponent_the_nba_server_does_not_know_keeps_its_abbreviation(self):
        stranger = team("ZZZ", "Zed Zed Zed", "Zed", "Zeds")
        history = freemix.History()
        history.observe([game(26, stranger, DAL, 88, 91, 3, "5:00", "in_progress")])
        board = board_for([game(26, stranger, DAL, 88, 91, 3, "5:00", "in_progress")])
        _, _, body = respond_as_free_mix("/rows?teams=DAL&presets=blow", board, history)
        row = json.loads(body)["rows"][0]
        self.assertEqual(row["opponent"], {"opponent": "ZZZ", "home": False, "logo": None})
        with mock.patch.dict(os.environ, {DATA_SOURCE: "free-mix"}):
            _, _, body = respond(
                "/?teams=DAL&presets=blow", NOW, lambda url: (_ for _ in ()).throw(
                    AssertionError(f"the free-mix copy read {url}")),
                freemix_board=board, freemix_history=history)
        page = body.decode()
        self.assertIn("at ZZZ", re.sub(r"<[^>]+>", "", page))
        self.assertNotIn('class="opp"', page)

    def test_a_name_balldontlie_does_not_list_gets_its_own_row(self):
        board = board_for([])
        _, _, body = respond_as_free_mix("/rows?teams=ZZZ&presets=blow", board,
                                              freemix.History())
        row = json.loads(body)["rows"][0]
        self.assertIn("balldontlie", row["detail"])
        self.assertIn("ZZZ", row["detail"])

    def test_wins_for_my_team_waits_for_the_final(self):
        history = freemix.History()
        history.observe([game(8, HOU, DAL, 50, 48, 2, "6:00", "in_progress")])
        board = board_for([game(8, HOU, DAL, 50, 48, 2, "6:00", "in_progress")])
        _, _, body = respond_as_free_mix("/rows?teams=DAL&presets=wins", board, history)
        self.assertEqual(json.loads(body)["rows"][0]["verdict"], "Too early to call")
        history = freemix.History()
        history.observe([game(9, HOU, DAL, 90, 110, 4, "Final", "final")])
        board = board_for([game(9, HOU, DAL, 90, 110, 4, "Final", "final")])
        _, _, body = respond_as_free_mix("/rows?teams=DAL&presets=wins", board, history)
        self.assertEqual(json.loads(body)["rows"][0]["verdict"], "Watch")

    def test_polling_reads_one_league_answer_per_cycle_and_backs_off_when_refused(self):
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
            raise urllib.error.HTTPError(url, 429, "Too Many Requests", {}, None)
        clock = [1000.0]
        board = freemix.Board("key", failing, clock=lambda: clock[0])
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", ResourceWarning)
            games = board.games_for(day)  # the free tier refuses with a real 429
            self.assertEqual(games, [])
            board.games_for(day)  # still backing off: no second fetch
            self.assertEqual(len(refused), 1)
            # Past the poll cache but inside the back-off: still no fetch, so the
            # back-off itself holds the request back, not the poll cache.
            clock[0] += freemix.POLL_SECONDS + 1
            games = board.games_for(day)
            self.assertEqual(len(refused), 1)
            self.assertEqual(games, [])
            clock[0] += freemix.BACKOFF_SECONDS  # the wait is over: it tries again
            board.games_for(day)
        self.assertEqual(len(refused), 2)


def recorded_team(team_id, abbreviation, city, name, conference, division):
    """One balldontlie team shaped like its NBATeam schema, with its real id and names."""
    return {"id": team_id, "abbreviation": abbreviation, "city": city, "name": name,
            "full_name": f"{city} {name}", "conference": conference, "division": division}


RECORDED_DAL = recorded_team(7, "DAL", "Dallas", "Mavericks", "West", "Southwest")
RECORDED_HOU = recorded_team(11, "HOU", "Houston", "Rockets", "West", "Southwest")


def recorded_game(game_id, home, away, home_score, away_score, period, clock_text, status,
                  status_state, period_detail=None, date="2026-10-23",
                  datetime_="2026-10-23T23:10:00.000Z"):
    """One balldontlie game shaped like its NBAGame schema: the league's own `status` words
    ("4th Qtr") alongside the normalized `status_state`, the clock in `time` with its
    `period_detail`, and real team ids and names."""
    return {"id": game_id, "date": date, "season": 2026, "status": status,
            "status_state": status_state, "period": period, "time": clock_text,
            "period_detail": period_detail if period_detail is not None else clock_text,
            "postseason": False, "home_team_score": home_score,
            "visitor_team_score": away_score, "datetime": datetime_,
            "home_team": home, "visitor_team": away}


class RecordedAnswerTest(unittest.TestCase):
    """Recorded balldontlie answers, shaped like the NBAGame schema, through the rows seam."""

    def test_a_recorded_live_game_judges_from_its_status_state_not_its_status(self):
        # Houston leads Dallas by 20 with 6:00 left in the 4th: the league's own status reads
        # "4th Qtr" while the normalized state carries in_progress, and the record judges Stay away.
        history = freemix.History()
        history.observe([recorded_game(101, RECORDED_HOU, RECORDED_DAL, 50, 48, 2, "6:00",
                                        "2nd Qtr", "in_progress", "6:00 - 2nd Qtr")])
        history.observe([recorded_game(101, RECORDED_HOU, RECORDED_DAL, 100, 80, 4, "6:00",
                                        "4th Qtr", "in_progress", "6:00 - 4th Qtr")])
        board = board_for([recorded_game(101, RECORDED_HOU, RECORDED_DAL, 100, 80, 4, "6:00",
                                          "4th Qtr", "in_progress", "6:00 - 4th Qtr")])
        _, _, body = respond_as_free_mix("/rows?teams=DAL&presets=blow", board, history)
        self.assertEqual(json.loads(body)["rows"][0]["verdict"], "Stay away")

    def test_a_clock_with_extra_words_still_counts_its_minutes_and_seconds(self):
        # Until the live clock is observed, the clock may carry words around the time ("Q4 2:30");
        # the minutes and seconds in it still count. A bare seconds clock ("45.2", the last
        # minute) counts as that many seconds rather than as already played.
        self.assertEqual(freemix.clock_seconds("Q4 2:30"), 150)
        self.assertEqual(freemix.clock_seconds("2:30 - 4th Qtr"), 150)
        self.assertEqual(freemix.clock_seconds("6:00"), 360)
        self.assertEqual(freemix.clock_seconds("45.2"), 45.2)
        self.assertEqual(freemix.clock_seconds("Final"), 0)
        self.assertEqual(freemix.clock_seconds(None), 0)

    def test_a_clock_with_words_around_it_judges_through_the_rows(self):
        # Words around the time ("Q4 2:30") must not break /rows: the stored moment reads
        # M:SS, so judging never sees the words.
        history = freemix.History()
        history.observe([recorded_game(103, RECORDED_HOU, RECORDED_DAL, 50, 48, 2, "Q2 6:00",
                                        "2nd Qtr", "in_progress", "6:00 - 2nd Qtr")])
        late = recorded_game(103, RECORDED_HOU, RECORDED_DAL, 100, 80, 4, "Q4 6:00",
                             "4th Qtr", "in_progress", "6:00 - 4th Qtr")
        history.observe([late])
        board = board_for([late])
        status, _, body = respond_as_free_mix("/rows?teams=DAL&presets=blow", board,
                                                   history)
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["rows"][0]["verdict"], "Stay away")

    def test_a_score_that_is_not_a_number_never_breaks_the_rows(self):
        # balldontlie's schema says the score is an integer; a bad one still must not turn
        # /rows into a 500.
        history = freemix.History()
        history.observe([game(11, HOU, DAL, "x", 80, 4, "6:00", "in_progress")])
        board = board_for([game(11, HOU, DAL, "x", 80, 4, "6:00", "in_progress")])
        status, _, body = respond_as_free_mix("/rows?teams=DAL&presets=blow", board,
                                                   history)
        self.assertEqual(status, 200)
        self.assertIn(json.loads(body)["rows"][0]["verdict"],
                      ("Watch", "Stay away", "Too early to call"))

    def test_a_score_that_is_not_a_number_never_breaks_any_preset(self):
        # The header carries the game's current score, so every Preset must read the guarded
        # score: a bad one counts as 0 instead of turning /rows into a 500.
        for preset in ("blow", "close", "high", "wins"):
            history = freemix.History()
            if preset == "wins":
                bad = recorded_game(111, RECORDED_HOU, RECORDED_DAL, "x", 80, 4, "Final",
                                    "Final", "final", "Final")
            else:
                bad = recorded_game(111, RECORDED_HOU, RECORDED_DAL, "x", 80, 4, "6:00",
                                    "4th Qtr", "in_progress", "6:00 - 4th Qtr")
            history.observe([bad])
            board = board_for([bad])
            status, _, body = respond_as_free_mix(f"/rows?teams=DAL&presets={preset}",
                                                       board, history)
            self.assertEqual(status, 200, preset)
            self.assertIn(json.loads(body)["rows"][0]["verdict"],
                          ("Watch", "Stay away", "Too early to call"), preset)

    def test_close_games_measures_from_the_first_recorded_moment(self):
        # A server started mid-game judges from what it has: time before the first recorded
        # moment never counts as tied, so a game first seen in a blowout stays away.
        history = freemix.History()
        history.observe([recorded_game(112, RECORDED_HOU, RECORDED_DAL, 80, 60, 3, "6:00",
                                        "3rd Qtr", "in_progress", "6:00 - 3rd Qtr")])
        late = recorded_game(112, RECORDED_HOU, RECORDED_DAL, 100, 70, 4, "6:00",
                             "4th Qtr", "in_progress", "6:00 - 4th Qtr")
        history.observe([late])
        board = board_for([late])
        _, _, body = respond_as_free_mix("/rows?teams=DAL&presets=close", board,
                                              history)
        self.assertEqual(json.loads(body)["rows"][0]["verdict"], "Stay away")
        close_history = freemix.History()
        close_history.observe([recorded_game(113, RECORDED_HOU, RECORDED_DAL, 70, 70, 3,
                                              "6:00", "3rd Qtr", "in_progress",
                                              "6:00 - 3rd Qtr")])
        close_late = recorded_game(113, RECORDED_HOU, RECORDED_DAL, 90, 89, 4, "6:00",
                                   "4th Qtr", "in_progress", "6:00 - 4th Qtr")
        close_history.observe([close_late])
        close_board = board_for([close_late])
        _, _, body = respond_as_free_mix("/rows?teams=DAL&presets=close", close_board,
                                              close_history)
        self.assertEqual(json.loads(body)["rows"][0]["verdict"], "Watch")

    def test_a_tied_game_seen_only_once_is_too_early_under_close_games(self):
        # One moment is too little to measure Close along the way: a tied game the server
        # has seen only once reads Too early to call, not Stay away.
        history = freemix.History()
        only = recorded_game(114, RECORDED_HOU, RECORDED_DAL, 50, 50, 2, "6:00",
                             "2nd Qtr", "in_progress", "6:00 - 2nd Qtr")
        history.observe([only])
        board = board_for([only])
        _, _, body = respond_as_free_mix("/rows?teams=DAL&presets=close", board,
                                              history)
        self.assertEqual(json.loads(body)["rows"][0]["verdict"], "Too early to call")

    def test_a_started_game_without_an_id_does_not_break_the_rows(self):
        # The schema always sends id; without one the row skips the game instead of
        # turning /rows into a 500.
        bad = recorded_game(115, RECORDED_HOU, RECORDED_DAL, 90, 88, 3, "6:00",
                            "3rd Qtr", "in_progress", "6:00 - 3rd Qtr")
        del bad["id"]
        board = board_for([bad])
        status, _, body = respond_as_free_mix("/rows?teams=DAL&presets=blow", board,
                                                   freemix.History())
        self.assertEqual(status, 200)
        row = json.loads(body)["rows"][0]
        self.assertIn(row["verdict"], ("Watch", "Stay away", "Too early to call", None))

    def test_a_game_that_has_not_started_says_so(self):
        # A team whose game is scheduled for tonight but has not tipped off gets no Verdict yet,
        # and the detail says so instead of claiming nothing is scheduled.
        tonight = recorded_game(102, RECORDED_HOU, RECORDED_DAL, 0, 0, 0, None,
                                "7:30 PM CT", "scheduled", "")
        board = board_for([tonight])
        _, _, body = respond_as_free_mix("/rows?teams=DAL&presets=blow", board,
                                              freemix.History())
        row = json.loads(body)["rows"][0]
        self.assertIsNone(row["verdict"])
        self.assertEqual(row["detail"], "That game hasn't started yet.")
        self.assertNotIn("No more games scheduled", row["detail"])

    def test_a_copy_without_a_key_says_it_is_not_set_up(self):
        # With no balldontlie key the server asks for nothing, ESPN is never read, and each card
        # carries the source notice instead of claiming nothing is scheduled.
        asked = []

        def raising(url):
            asked.append(url)
            raise AssertionError(f"the free-mix copy read {url} with no key set")
        board = freemix.Board("", raising, clock=lambda: 0)
        with mock.patch.dict(os.environ, {DATA_SOURCE: "free-mix"}):
            status, _, body = respond("/rows?teams=DAL&presets=blow", NOW, raising,
                                       freemix_board=board,
                                       freemix_history=freemix.History())
        self.assertEqual(status, 200)
        row = json.loads(body)["rows"][0]
        self.assertIsNone(row["verdict"])
        self.assertIn("isn't set up yet", row["detail"])
        self.assertNotIn("No more games scheduled", row["detail"])
        self.assertEqual(asked, [])

    def test_a_copy_without_a_key_names_the_notice_on_its_page(self):
        with mock.patch.dict(os.environ, {DATA_SOURCE: "free-mix"}):
            _, _, body = respond(
                "/?teams=DAL&presets=blow", NOW,
                lambda url: (_ for _ in ()).throw(
                    AssertionError(f"the free-mix copy read {url} with no key set")),
                freemix_board=freemix.Board("", lambda url: {"data": []}, clock=lambda: 0),
                freemix_history=freemix.History())
        page = body.decode()
        self.assertIn("set up yet", page)
        self.assertNotIn("No more games scheduled", page)
        with mock.patch.dict(os.environ, {DATA_SOURCE: "free-mix"}):
            _, _, body = respond(
                "/?setup=1", NOW,
                lambda url: (_ for _ in ()).throw(
                    AssertionError(f"the free-mix copy read {url} with no key set")),
                freemix_board=freemix.Board("", lambda url: {"data": []}, clock=lambda: 0),
                freemix_history=freemix.History())
        setup = body.decode()
        self.assertIn("set up yet", setup)
        self.assertIn("Which teams do you follow?", setup)


class FreeMixLogosTest(unittest.TestCase):

    def test_a_started_row_carries_the_nba_logo(self):
        # Dallas on the free mix carries its badge from the NBA's own image server, never ESPN's.
        history = freemix.History()
        history.observe([game(21, HOU, DAL, 50, 48, 2, "6:00", "in_progress")])
        history.observe([game(21, HOU, DAL, 100, 80, 4, "6:00", "in_progress")])
        board = board_for([game(21, HOU, DAL, 100, 80, 4, "6:00", "in_progress")])
        _, _, body = respond_as_free_mix("/rows?teams=DAL&presets=blow", board, history)
        row = json.loads(body)["rows"][0]
        self.assertEqual(row["logo"],
                         "https://cdn.nba.com/logos/nba/1610612742/primary/D/logo.svg")

    def test_a_free_mix_card_shows_the_badge_and_no_abbreviation_as_text(self):
        # The card names the team by its badge, as the ESPN copy does: only the opponent reads.
        history = freemix.History()
        history.observe([game(22, HOU, DAL, 88, 91, 3, "5:00", "in_progress")])
        board = board_for([game(22, HOU, DAL, 88, 91, 3, "5:00", "in_progress")])
        with mock.patch.dict(os.environ, {DATA_SOURCE: "free-mix"}):
            _, _, body = respond(
                "/?teams=DAL&presets=blow", NOW, lambda url: (_ for _ in ()).throw(
                    AssertionError(f"the free-mix copy read {url}")),
                freemix_board=board, freemix_history=history)
        page = body.decode()
        self.assertIn('<img class="logo" '
                      'src="https://cdn.nba.com/logos/nba/1610612742/primary/D/logo.svg" '
                      'alt="DAL">', page)
        summaries = re.findall(r"<summary>(.*?)</summary>", page, re.S)
        self.assertTrue(summaries)
        for summary in summaries:
            self.assertNotIn("DAL", re.sub(r"<[^>]+>", "", summary))

    def test_a_balldontlie_spelling_gets_the_same_nba_logo(self):
        # GSW spells Golden State the league's way; the rows judge it as GS and badge it the same.
        history = freemix.History()
        history.observe([game(23, HOU, team("GSW"), 50, 48, 2, "6:00", "in_progress")])
        history.observe([game(23, HOU, team("GSW"), 100, 80, 4, "6:00", "in_progress")])
        board = board_for([game(23, HOU, team("GSW"), 100, 80, 4, "6:00", "in_progress")])
        _, _, body = respond_as_free_mix("/rows?teams=GSW&presets=blow", board, history)
        row = json.loads(body)["rows"][0]
        self.assertEqual(row["logo"],
                         "https://cdn.nba.com/logos/nba/1610612744/primary/D/logo.svg")

    def test_a_game_that_has_not_started_carries_the_badge_too(self):
        tonight = {"id": 24, "date": "2026-10-23", "season": 2026, "status": "7:30 PM CT",
                   "status_state": "scheduled", "period": 0, "time": None, "postseason": False,
                   "home_team_score": 0, "visitor_team_score": 0,
                   "datetime": "2026-10-23T23:10:00.000Z",
                   "home_team": HOU, "visitor_team": DAL}
        board = board_for([tonight])
        _, _, body = respond_as_free_mix("/rows?teams=DAL&presets=blow", board,
                                              freemix.History())
        row = json.loads(body)["rows"][0]
        self.assertIsNone(row["verdict"])
        self.assertEqual(row["logo"],
                         "https://cdn.nba.com/logos/nba/1610612742/primary/D/logo.svg")

    def test_a_copy_without_a_key_still_badges_a_known_team(self):
        board = freemix.Board("", lambda url: {"data": []}, clock=lambda: 0)
        _, _, body = respond_as_free_mix("/rows?teams=DAL&presets=blow", board,
                                              freemix.History())
        row = json.loads(body)["rows"][0]
        self.assertEqual(row["logo"],
                         "https://cdn.nba.com/logos/nba/1610612742/primary/D/logo.svg")

    def test_a_team_the_logo_source_does_not_know_keeps_its_name_as_text(self):
        board = board_for([])
        _, _, body = respond_as_free_mix("/rows?teams=ZZZ&presets=blow", board,
                                              freemix.History())
        row = json.loads(body)["rows"][0]
        self.assertIsNone(row.get("logo"))

    def test_every_badge_is_the_dark_background_variant(self):
        # The card sits on a dark background, so every badge and opponent logo is the variant
        # made for dark backgrounds (primary/D), keeping dark logos such as Utah's visible.
        self.assertIn("/primary/D/", freemix.nba_logo("UTAH"))
        self.assertNotIn("/primary/L/", freemix.nba_logo("UTAH"))


if __name__ == "__main__":
    unittest.main()
