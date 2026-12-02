"""Pre-Game Line: who was favored and by how much, as the betting line stood before tip-off.

The Odds API supplies the line in every copy, because ESPN's own line is missing for about one game in five.
Each game keeps the last line taken before its tip-off, and a card reads it in words, such as "Mavericks
favored by 4.5" or "Even", so a line that moves during the game never shows.
"""

import threading
from collections import namedtuple
from datetime import timedelta
from urllib.parse import quote

from judging import instant

ODDS = "https://api.the-odds-api.com/v4/sports/basketball_nba/odds"
KEY_SETTING = "RADIOSILENCE_ODDS_API_KEY"  # a copy without a key shows no line and asks The Odds API for nothing
ASK_EVERY = timedelta(hours=4)  # six asks a day, about 180 a month of the free plan's 500
UNREACHABLE = (OSError, ValueError)  # The Odds API not answering, or answering with bad JSON
EVEN = "Even"

# One game's last line taken before tip-off: the day and the two teams' names as The Odds API spells them, the
# favorite's name (None for an even line) and the spread's margin in points.
Taken = namedtuple("Taken", "day teams favorite margin")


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


def sides(event):
    """The two competitors' teams in ESPN's `event`."""
    return [side["team"] for side in event["competitions"][0]["competitors"]]


def line_words(taken, event):
    """The Pre-Game Line in words for `event`, naming the favorite by its nickname as ESPN spells it."""
    if taken.favorite is None:
        return EVEN
    favorite = next(team for team in sides(event) if named(team, taken.favorite))
    return f"{favorite['shortDisplayName']} favored by {taken.margin:g}"


class PreGameLines:
    """The Pre-Game Lines the server keeps. `get` returns the JSON for a URL, as the server's fetch does, so a
    test can pass a saved Odds API answer."""

    def __init__(self, key, get):
        self.key, self.get = key, get
        self.asked_at = None  # when The Odds API was last asked, whether or not it answered
        self.taken = {}  # (day, frozenset of team names) -> Taken
        self.lock = threading.Lock()  # so two requests at once cannot both ask and write the same lines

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
            for game in listing:
                try:
                    tip_off = instant(game["commence_time"])
                    teams = (game["home_team"], game["away_team"])
                    line = line_of(game.get("bookmakers", []), teams)
                except (AttributeError, KeyError, TypeError, ValueError):  # skip a garbled game, not the rest
                    continue
                if now >= tip_off or line is None:
                    continue
                self.taken[(tip_off.date(), frozenset(teams))] = Taken(tip_off.date(), teams, *line)

    def words(self, event):
        """The Pre-Game Line in words for ESPN's `event`, or None when no line was kept for its game."""
        with self.lock:
            kept = list(self.taken.values())
        day = instant(event["date"]).date()
        for taken in kept:
            if taken.day == day and all(any(named(team, name) for team in sides(event)) for name in taken.teams):
                return line_words(taken, event)
        return None
