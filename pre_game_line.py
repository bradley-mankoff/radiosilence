"""Pre-Game Line: who was favored and by how much, as the betting line stood before tip-off.

The Odds API supplies the line in every copy, because ESPN's own line is missing for about one game in five.
Each game keeps the last line taken before its tip-off, and a card reads it in words, such as "POR -4.5"
or "Even", so a line that moves during the game never shows.
"""

import threading
from collections import namedtuple
from datetime import timedelta
from urllib.parse import quote

from judging import instant, start_time

ODDS = "https://api.the-odds-api.com/v4/sports/basketball_nba/odds"
KEY_SETTING = "RADIOSILENCE_ODDS_API_KEY"  # a copy without a key shows no line and asks The Odds API for nothing
ASK_EVERY = timedelta(hours=4)  # six asks a day, about 180 a month of the free plan's 500
UNREACHABLE = (OSError, ValueError)  # The Odds API not answering, or answering with bad JSON
EVEN = "Even"

# One game's last line taken before tip-off: the day and the two teams' names as The Odds API spells them, the
# favorite's name (None for an even line) and the spread's margin in points.
Line = namedtuple("Line", "day teams favorite margin")


def request_url(key):
    """The Odds API's address for NBA spreads from US bookmakers, signed with `key`."""
    return f"{ODDS}/?apiKey={quote(key, safe='')}&regions=us&markets=spreads"


def line_of(bookmakers, teams):
    """(favorite, margin) from the first bookmaker with a spreads market for both `teams`, or None.

    The favorite is the team with the lower point, and a zero line has none.
    """
    for bookmaker in bookmakers:
        for market in bookmaker.get("markets", []):
            if market.get("key") != "spreads":
                continue
            points = {outcome["name"]: outcome.get("point") for outcome in market.get("outcomes", [])}
            if all(points.get(team) is not None for team in teams):
                lower = min(teams, key=points.__getitem__)
                margin = abs(points[lower])
                return (None if margin == 0 else lower), margin
    return None


def named(team, odds_name):
    """Whether ESPN's `team` is the team The Odds API calls `odds_name`: its display name, or the name ending
    in its nickname, so "LA Clippers" and "Los Angeles Clippers" both match. The nickname is shortDisplayName,
    which ESPN's schedule carries; its team has no name field."""
    return odds_name == team["displayName"] or odds_name.endswith(" " + team["shortDisplayName"])


def balldontlie_named(team, odds_name):
    """Whether balldontlie's `team` is the team The Odds API calls `odds_name`: its full name, or the name ending
    in its nickname, so "Los Angeles Clippers" matches balldontlie's full_name of the same words."""
    return odds_name == team.get("full_name") or odds_name.endswith(" " + (team.get("name") or ""))


def balldontlie_sides(game):
    """The two teams' dicts in balldontlie's `game`."""
    return [game.get("home_team") or {}, game.get("visitor_team") or {}]


def balldontlie_line_words(line, game):
    """The Pre-Game Line in words for balldontlie's `game`: the favorite's abbreviation as balldontlie spells
    it, then its spread as a negative number ("POR -4.5", "POR -4"), or EVEN for a zero line."""
    if line.favorite is None:
        return EVEN
    favorite = next(team for team in balldontlie_sides(game) if balldontlie_named(team, line.favorite))
    return f"{favorite['abbreviation']} -{line.margin:g}"


def balldontlie_spread_home(line, game):
    """The Pre-Game Line in points from the home side for balldontlie's `game`: negative when the home team
    is favored, None for an even line, which counts as a toss-up."""
    if line.favorite is None:
        return None
    home = game.get("home_team") or {}
    return -line.margin if balldontlie_named(home, line.favorite) else line.margin


def sides(event):
    """The two competitors' teams in ESPN's `event`."""
    return [side["team"] for side in event["competitions"][0]["competitors"]]


def line_words(line, event):
    """The Pre-Game Line in words for `event`: the favorite's abbreviation as ESPN spells it, then its spread as a
    negative number ("POR -4.5", "POR -4"), or EVEN for a zero line."""
    if line.favorite is None:
        return EVEN
    favorite = next(team for team in sides(event) if named(team, line.favorite))
    return f"{favorite['abbreviation']} -{line.margin:g}"


class PreGameLines:
    """The Pre-Game Lines the server keeps. `get` returns the JSON for a URL, as the server's fetch does, so a
    test can pass a saved Odds API answer."""

    def __init__(self, key, get):
        self.key, self.get = key, get
        self.asked_at = None  # when The Odds API was last asked, whether or not it answered
        self.taken = {}  # (day, frozenset of team names) -> Line
        # Guards asked_at and taken, so two requests at once cannot both ask. The request itself runs outside
        # the lock, so a slow answer does not hold up every page request meanwhile.
        self.lock = threading.Lock()

    def refresh(self, now):
        """Keep each game's line as the Odds API lists it at `now`, but only for a game not yet tipped off: a
        line taken later follows the score, so the last one taken before tip-off stays. The API is asked at
        most every ASK_EVERY, and a copy without a key never asks."""
        with self.lock:
            if not self.key or (self.asked_at is not None and now - self.asked_at < ASK_EVERY):
                return
            self.asked_at = now
        try:
            listing = self.get(request_url(self.key))
        except UNREACHABLE:  # no line this time; the page shows its Verdict without one
            return
        if not isinstance(listing, list):  # an error answer, such as {"message": ...}, lists no games
            return
        found = {}
        for game in listing:
            try:
                tip_off = instant(game["commence_time"])
                teams = (game["home_team"], game["away_team"])
                line = line_of(game.get("bookmakers", []), teams)
            except (AttributeError, KeyError, TypeError, ValueError):  # skip a garbled game, not the rest
                continue
            if now >= tip_off or line is None:
                continue
            found[(tip_off.date(), frozenset(teams))] = Line(tip_off.date(), teams, *line)
        with self.lock:
            self.taken.update(found)

    def words(self, event):
        """The Pre-Game Line in words for ESPN's `event`, or None when no line was kept for its game."""
        with self.lock:
            kept = list(self.taken.values())
        day = start_time(event).date()
        for line in kept:
            if line.day == day and all(any(named(team, name) for team in sides(event)) for name in line.teams):
                return line_words(line, event)
        return None

    def words_for_balldontlie(self, game):
        """The Pre-Game Line in words for balldontlie's `game`, or None when no line was kept for it."""
        from freemix import game_day as freemix_day
        with self.lock:
            kept = list(self.taken.values())
        try:
            day = freemix_day(game)
        except (AttributeError, KeyError, TypeError, ValueError):
            return None
        sides = balldontlie_sides(game)
        for line in kept:
            if line.day == day and all(any(balldontlie_named(team, name) for team in sides)
                                       for name in line.teams):
                return balldontlie_line_words(line, game)
        return None

    def spread_for_balldontlie(self, game):
        """The Pre-Game Line in points from the home side for balldontlie's `game`, or None without one."""
        from freemix import game_day as freemix_day
        with self.lock:
            kept = list(self.taken.values())
        try:
            day = freemix_day(game)
        except (AttributeError, KeyError, TypeError, ValueError):
            return None
        sides = balldontlie_sides(game)
        for line in kept:
            if line.day == day and all(any(balldontlie_named(team, name) for team in sides)
                                       for name in line.teams):
                return balldontlie_spread_home(line, game)
        return None
