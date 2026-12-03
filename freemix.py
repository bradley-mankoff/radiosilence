"""Live Verdicts on the free mix: score and clock from balldontlie's free tier.

With the free mix selected the server polls balldontlie's free tier for tonight's games, keeps a record of
each game's score and clock as it goes, turns each moment into a Reading with our own win probability and
the Pre-Game Line, and judges each followed team with the fan's Presets exactly as the ESPN copy does. The
free tier gives only the current moment, so a game's record starts when the server first sees it; a server
started mid-game judges from what it has.
"""

import re
import threading
import time
import urllib.request
from datetime import datetime
from urllib.parse import quote

from judging import REGULATION, instant, team_key, verdict
from winprob import home_win_chance

BALLDONTLIE_GAMES = "https://api.balldontlie.io/nba/v1/games"
# A copy without a key asks balldontlie for nothing and shows no Verdicts on the free mix.
KEY_SETTING = "RADIOSILENCE_BALLDONTLIE_API_KEY"
# One league answer per cycle, cached: the page refreshes every 60 seconds, and the free tier allows 5
# requests a minute. A refused poll backs off before the next try.
POLL_SECONDS = 30
BACKOFF_SECONDS = 60

# balldontlie spells some teams the way the league does, where ESPN uses its own short names.
BALLDONTLIE_TO_ESPN = {"GSW": "GS", "NOP": "NO", "NYK": "NY", "SAS": "SA", "UTA": "UTAH",
                       "WAS": "WSH"}
ESPN_TO_BALLDONTLIE = {espn: balldontlie for balldontlie, espn in BALLDONTLIE_TO_ESPN.items()}

# The league's own team ids, by the ESPN abbreviation the rows judge by, for the badge the card shows.
# Team logos are NBA and team trademarks: fine for the Boss-only copy, but the App Store epic
# (radiosilence-lww) revisits them before a public launch.
NBA_TEAM_IDS = {
    "ATL": 1610612737, "BOS": 1610612738, "BKN": 1610612751, "CHA": 1610612766,
    "CHI": 1610612741, "CLE": 1610612739, "DAL": 1610612742, "DEN": 1610612743,
    "DET": 1610612765, "GS": 1610612744, "HOU": 1610612745, "IND": 1610612754,
    "LAC": 1610612746, "LAL": 1610612747, "MEM": 1610612763, "MIA": 1610612748,
    "MIL": 1610612749, "MIN": 1610612750, "NO": 1610612740, "NY": 1610612752,
    "OKC": 1610612760, "ORL": 1610612753, "PHI": 1610612755, "PHX": 1610612756,
    "POR": 1610612757, "SAC": 1610612758, "SA": 1610612759, "TOR": 1610612761,
    "UTAH": 1610612762, "WSH": 1610612764,
}


def nba_logo(abbreviation):
    """The team's badge from the NBA's own image server, by NBA team id, or None for a team the
    league's list does not know. The card sits on a dark background, so the badge is the variant
    made for dark backgrounds (primary/D); a team with no badge keeps its abbreviation as text on
    the card. The free-mix copy never reads ESPN, so its badge cannot come from there."""
    team_id = NBA_TEAM_IDS.get(canonical(abbreviation))
    if team_id is None:
        return None
    return f"https://cdn.nba.com/logos/nba/{team_id}/primary/D/logo.svg"

# balldontlie not answering (including a 429 refusal, which arrives as HTTPError, an OSError),
# or answering with bad JSON.
UNREACHABLE = (OSError, ValueError)


def canonical(abbreviation):
    """The one spelling two names for the same team share: ESPN's abbreviation, so a fan naming GSW and a
    balldontlie game listing GSW meet the ESPN copy's GS."""
    upper = (abbreviation or "").strip().upper()
    return team_key(BALLDONTLIE_TO_ESPN.get(upper, upper))


_CLOCK = re.compile(r"(\d+)\s*:\s*(\d+(?:\.\d+)?)")
_BARE_SECONDS = re.compile(r"^\s*\d+(?:\.\d+)?\s*$")


def _clock_parts(text):
    """(minutes, seconds) from the M:SS in `text`, or None when it holds none."""
    match = _CLOCK.search(text)
    if not match:
        return None
    try:
        return int(match.group(1)), float(match.group(2))
    except ValueError:
        return None


def clock_seconds(clock):
    """Seconds left in the period from balldontlie's `time`, such as "3:44".

    A blank, missing or "Final" clock has nothing left in its period. The minutes and seconds are read
    wherever they sit in the text, so words around the time ("Q4 2:30") still count: the live clock's
    exact words are still unconfirmed, and only a M:SS in the text counts as time left. A bare seconds
    clock ("45.2", the way the last minute shows) counts as that many seconds."""
    if clock is None:
        return 0
    text = str(clock).strip()
    parts = _clock_parts(text)
    if parts is not None:
        minutes, seconds = parts
        return minutes * 60 + seconds
    if _BARE_SECONDS.match(text):
        try:
            return float(text)
        except ValueError:
            return 0
    return 0


def normalize_clock(clock):
    """M:SS the rows can read, from balldontlie's `time` with any words around it.

    judging.seconds_left reads only M:SS or bare seconds, so the stored snapshot keeps the
    normalized form ("Q4 2:30" becomes "2:30" without its words): a clock with nothing
    readable in it becomes "0:00", counting its period as played."""
    if clock is None:
        return "0:00"
    text = str(clock).strip()
    parts = _clock_parts(text)
    if parts is not None:
        minutes, seconds = parts
        if seconds.is_integer():
            return f"{minutes}:{int(seconds):02d}"
        return f"{minutes}:{seconds:04.1f}"
    if _BARE_SECONDS.match(text):
        try:
            float(text)
            return text
        except ValueError:
            return "0:00"
    return "0:00"


def elapsed_for(period, clock):
    """Seconds played when balldontlie's `period` shows `clock`: regulation quarters count 12 minutes each
    and overtimes 5, with a blank clock counting the period as played."""
    try:
        period = int(period or 0)
    except (TypeError, ValueError):
        return 0
    if period <= 0:
        return 0
    left = clock_seconds(clock)
    if period <= 4:
        return (period - 1) * 720 + 720 - left
    return REGULATION + (period - 5) * 300 + 300 - left


def remaining_for(period, clock):
    """Regulation time still to play, or in overtime the current period's time left."""
    try:
        period = int(period or 0)
    except (TypeError, ValueError):
        return 0
    left = clock_seconds(clock)
    if period <= 4:
        return max((4 - period) * 720 + left, 0)
    return left


def safe_score(value):
    """balldontlie's score as an integer: the schema says it is one, and a bad one counts as 0 rather
    than breaking the rows."""
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def lead_for(game):
    """The home team's points ahead in balldontlie's `game`, negative when behind."""
    return safe_score(game.get("home_team_score")) - safe_score(game.get("visitor_team_score"))


def state_of(game):
    """ESPN's game state for balldontlie's `game`: 'pre', 'in' or 'post'."""
    status = (game.get("status_state") or "").strip().lower()
    if status == "final":
        return "post"
    if status == "in_progress":
        return "in"
    return "pre"


def game_day(game):
    """The Game day of balldontlie's `game`: the local calendar day of its scheduled tip-off."""
    try:
        return instant(game["datetime"]).date()
    except (KeyError, TypeError, ValueError):
        return datetime.fromisoformat(game["date"]).date()


def home_abbreviation(game):
    return (game.get("home_team") or {}).get("abbreviation", "")


def away_abbreviation(game):
    return (game.get("visitor_team") or {}).get("abbreviation", "")


def involves(game, abbreviation):
    """Whether balldontlie's `game` involves the team the fan names `abbreviation`, in either spelling."""
    wanted = canonical(abbreviation)
    return wanted and wanted in (canonical(home_abbreviation(game)), canonical(away_abbreviation(game)))


def fetch_games(url, key):
    """balldontlie's games answer at `url`, read with the free-tier key."""
    request = urllib.request.Request(url, headers={"Authorization": key})
    with urllib.request.urlopen(request, timeout=10) as response:
        import json
        return json.load(response)


def games_url(day):
    """balldontlie's address for every NBA game on the Game day `day`: one league answer per cycle."""
    return f"{BALLDONTLIE_GAMES}?dates[]={day:%Y-%m-%d}&per_page=100"


class Board:
    """One league answer per cycle from balldontlie's free tier, cached and backed off when refused.

    `get` returns the JSON for a URL, as the server's fetch does, so a test can pass recorded answers.
    The board never raises: a refused poll keeps the last games and waits BACKOFF_SECONDS before trying
    again, so the rows keep judging from the record they have.
    """

    def __init__(self, key, get, clock=time.monotonic):
        self.key, self.get, self.clock = key, get, clock
        self.games = []  # the last games answer that arrived
        self.fetched_at = None  # when the league was last asked, whether or not it answered
        self.backoff_until = None  # when a refused poll may be tried again
        self.lock = threading.Lock()

    def games_for(self, day):
        """Every game balldontlie lists for the Game day `day`: one fetch per POLL_SECONDS, and no fetch at
        all while backing off after a refusal. A copy without a key asks for nothing and keeps no games."""
        if not self.key:
            return self.games
        with self.lock:
            now = self.clock()
            if self.fetched_at is not None and now - self.fetched_at < POLL_SECONDS:
                return self.games
            if self.backoff_until is not None and now < self.backoff_until:
                return self.games
            self.fetched_at = now
        try:
            answer = self.get(games_url(day))
        except UNREACHABLE:
            with self.lock:
                self.backoff_until = self.clock() + BACKOFF_SECONDS
                return self.games
        with self.lock:
            self.backoff_until = None
            games = answer.get("data", []) if isinstance(answer, dict) else []
            self.games = [game for game in games if isinstance(game, dict)]
            return self.games


class History:
    """Each game's score and clock as the polls saw it: game id -> snapshots in the order seen.

    A snapshot is the (period, clock, home score, away score) the poll saw, with the seconds played, the
    home lead and the regulation time left worked out from them. A poll that sees nothing new appends
    nothing, so a stalled clock leaves no duplicate moment. The record starts when the server first sees a
    game; a server started mid-game judges from what it has.
    """

    def __init__(self):
        self.moments = {}  # game id -> list of snapshots
        self.lock = threading.Lock()

    def observe(self, games):
        """Record the current moment of each game in `games` that has tipped off."""
        with self.lock:
            for game in games:
                if state_of(game) != "pre" and game.get("id") is not None:
                    try:
                        period = int(game.get("period") or 0)
                    except (TypeError, ValueError):
                        continue
                    if period <= 0:
                        continue
                    clock = normalize_clock(game.get("time"))
                    snapshot = {"period": period,
                                "clock": clock,
                                "home": safe_score(game.get("home_team_score")),
                                "away": safe_score(game.get("visitor_team_score")),
                                "elapsed": elapsed_for(period, clock),
                                "remaining": remaining_for(period, clock),
                                "lead": lead_for(game)}
                    seen = self.moments.setdefault(game["id"], [])
                    last = (seen[-1]["elapsed"], seen[-1]["home"], seen[-1]["away"]) if seen else None
                    if last != (snapshot["elapsed"], snapshot["home"], snapshot["away"]):
                        seen.append(snapshot)
            return self

    def for_game(self, game_id):
        with self.lock:
            return list(self.moments.get(game_id, []))


def summary_for(game, moments, spread_home=None):
    """An ESPN-shaped summary for balldontlie's `game` from its recorded `moments`, for judging.verdict.

    Each moment becomes one play carrying the score after it and one Reading carrying our own win
    probability at that moment, with the Pre-Game Line as its prior (a toss-up without one). The header
    carries the game's current score and state, so Wins for my team reads the final and High-scoring games
    reads the total.
    """
    home = home_abbreviation(game)
    away = away_abbreviation(game)
    home_score, away_score = safe_score(game.get("home_team_score")), safe_score(
        game.get("visitor_team_score"))
    competitors = [
        {"homeAway": "home", "score": str(home_score),
         "team": {"abbreviation": BALLDONTLIE_TO_ESPN.get(home, home) if home else home, "id": "home"}},
        {"homeAway": "away", "score": str(away_score),
         "team": {"abbreviation": BALLDONTLIE_TO_ESPN.get(away, away) if away else away, "id": "away"}},
    ]
    plays = [{"id": str(i), "period": {"number": snapshot["period"]},
              "clock": {"displayValue": snapshot["clock"]},
              "homeScore": snapshot["home"], "awayScore": snapshot["away"]}
             for i, snapshot in enumerate(moments)]
    readings = [{"playId": str(i),
                 "homeWinPercentage": home_win_chance(snapshot["lead"], snapshot["remaining"],
                                                      spread_home)}
                for i, snapshot in enumerate(moments)]
    return {"header": {"competitions": [{"status": {"type": {"state": state_of(game)}},
                                         "competitors": competitors}]},
            "plays": plays, "winprobability": readings}


def judge_game(game, moments, abbreviation, fan, pre_game_lines=None):
    """The (verdict, detail) for the team named `abbreviation` in balldontlie's started `game`, judged from
    its recorded `moments` with the fan's Presets."""
    spread = pre_game_lines.spread_for_balldontlie(game) if pre_game_lines is not None else None
    summary = summary_for(game, moments, spread)
    espn_abbreviation = canonical(abbreviation)
    return verdict(summary, espn_abbreviation, fan)
