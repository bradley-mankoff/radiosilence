"""RadioSilence: tells a fan, without spoilers, whether each followed NBA team's game is worth watching
from behind.

The phone names its teams, its tracked players and its Presets with each request, and the server keeps no
per-fan state. judging.py works out a team's answer from ESPN's public JSON and the fan's Presets;
players.py judges each tracked player's night from the same saved game and the player's usual minutes, and
this file folds every player's answer into his team's row; players.py also serves this season's rosters at
/players for setup's search; catchup.py rebuilds the score, box score and plays as of the moment the fan
names; highlights.py finds each started game's highlight reel without
giving away its title, thumbnail or length; pre_game_line.py keeps each game's Pre-Game Line from The Odds
API, read in words on the card; page.py turns the rows into the list and the catch-up answer
into the catch-up screen; and this file serves them all, sharing ESPN answers for a short while. Only the
catch-up answer and screen carry a score, clock or quarter, and only for the plays at or before the moment
the fan names: every other answer holds no score, clock, quarter, win-probability percentage, or a started
game's tip-off time.
"""

import json
import os
import threading
import time
import urllib.request
from collections import namedtuple
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, urlsplit

import highlights
import freemix
import page
import players
import pre_game_line
import presets
from catchup import TIP_OFF, catch_up, moment_seconds
from judging import (ESPN, TEAM_LIST, combined_verdict, espn_abbreviation, espn_abbreviations,
                     espn_logos, next_event, opponent_of, preview_of, row, schedule_for, start_time,
                     started_game, team_key, unknown_row, verdict)

CACHE_SECONDS = 30  # one ESPN fetch per URL per cycle; the page refreshes every 60 seconds
TEAM_LIST_SECONDS = 24 * 60 * 60  # ESPN's team list changes only between seasons
PORT = int(os.environ.get("PORT", "8765"))

# The server setting naming where game data comes from. ESPN's terms allow personal, noncommercial use only,
# so ESPN is the default for one person's own copy; a hosted copy selects the $0 mix.
DATA_SOURCE = "RADIOSILENCE_DATA_SOURCE"
ESPN_SOURCE = "espn"
FREE_MIX_SOURCE = "free-mix"
DEFAULT_SOURCE = ESPN_SOURCE

STATIC_DIR = Path(__file__).resolve().with_name("static")


def lifetime_for(url):
    """How long an ESPN answer is reused: a game's JSON for a cycle, and the team list or the answers about
    players for a day."""
    return TEAM_LIST_SECONDS if url == TEAM_LIST or players.lasts_a_day(url) else CACHE_SECONDS


# One kept ESPN answer: when it was fetched, how long it lasts, and the JSON it holds.
Saved = namedtuple("Saved", "at lifetime body")


def fetch(url):
    with urllib.request.urlopen(url, timeout=10) as response:
        return json.load(response)


# YouTube serves its playlist page to a browser and may refuse a bare Python client, so ask as one.
USER_AGENT = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/120 Safari/537.36")


def fetch_page(url):
    """The text at `url`, read with a browser's user agent so YouTube serves its playlist page."""
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=10) as response:
        return response.read().decode("utf-8", "replace")


def oembed(video_id):
    """YouTube's keyless oEmbed answer for `video_id`, or an error when it is gone or cannot be embedded."""
    url = (f"https://www.youtube.com/oembed?format=json&url=https://www.youtube.com/watch?v="
           f"{quote(video_id, safe='')}")
    with urllib.request.urlopen(url, timeout=10) as response:
        return json.load(response)


class Cached:
    """Wraps a fetch so each URL's JSON is reused for its lifetime, shared by every request."""

    def __init__(self, get, clock=time.monotonic):
        self.get, self.clock = get, clock
        self.saved = {}  # url -> Saved
        self.lock = threading.Lock()  # so two requests at once cannot both fetch the same URL

    def __call__(self, url):
        with self.lock:
            now = self.clock()
            self.saved = {cached_url: entry for cached_url, entry in self.saved.items()
                          if now - entry.at < entry.lifetime}
            if url not in self.saved:
                self.saved[url] = Saved(now, lifetime_for(url), self.get(url))
            return self.saved[url].body


# ESPN not answering, or answering with bad JSON; a bug in judging must not read as ESPN being down.
ESPN_UNREACHABLE = (OSError, ValueError)
JSON_TYPE = "application/json; charset=utf-8"
HTML_TYPE = "text/html; charset=utf-8"
TEXT_TYPE = "text/plain; charset=utf-8"


def json_answer(status, payload):
    """One JSON answer: its status, the JSON content type and the encoded body."""
    return status, JSON_TYPE, json.dumps(payload).encode()


# Only these files are served from disk, so a request cannot reach any other path.
STATIC_FILES = {
    "manifest.webmanifest": "application/manifest+json; charset=utf-8",
    "icon-180.png": "image/png",
    "icon-512.png": "image/png",
}


def data_source():
    """The data source this server was started with: `espn` unless RADIOSILENCE_DATA_SOURCE names another.

    An empty setting means the default, so a blank line in a launchd plist leaves the page as it was.
    """
    return os.environ.get(DATA_SOURCE, DEFAULT_SOURCE).strip().lower() or DEFAULT_SOURCE


def teams_only():
    """Whether this copy serves teams only: true with the free mix selected, which has no plays and no
    in-game player stats, so it cannot judge a tracked player or rebuild the catch-up view."""
    return data_source() == FREE_MIX_SOURCE


# Every NBA team by the abbreviation ESPN lists it under, so the teams-only copy offers its team picker
# without reading ESPN. The next bead serving live Verdicts may swap in the free mix's own team list.
TEAMS_ONLY_TEAMS = ("ATL", "BOS", "BKN", "CHA", "CHI", "CLE", "DAL", "DEN", "DET", "GS", "HOU",
             "IND", "LAC", "LAL", "MEM", "MIA", "MIL", "MIN", "NO", "NY", "OKC", "ORL",
             "PHI", "PHX", "POR", "SAC", "SA", "TOR", "UTAH", "WSH")


def source_notice(source):
    """The phone's words for a data source this build cannot read, so ESPN is never read in its place.

    The words speak to the fan and never name the server setting or its value: whoever runs the server
    finds `RADIOSILENCE_DATA_SOURCE` in the README instead."""
    if source == FREE_MIX_SOURCE:
        return "This copy isn't set up yet, so it has no Verdicts to show."
    return "This copy isn't set up yet, so it has no Verdicts to show."


# The teams-only copy's plain words for what the free mix cannot give: no plays to rebuild the catch-up
# view from, and no in-game player stats to judge a tracked player by.
CATCHUP_REFUSAL = "This copy does not offer the catch-up view."
PLAYERS_REFUSAL = "This copy does not offer tracked players."

# Each refused JSON answer on the teams-only copy, by path, so adding one edits one map.
TEAMS_ONLY_REFUSALS = {"/players": PLAYERS_REFUSAL, "/catchup": CATCHUP_REFUSAL}


def espn_outage(error):
    """The phone's words for ESPN not answering, the same in a row's error and on the page."""
    return f"Couldn't reach ESPN ({type(error).__name__})."


def named_teams(values):
    """The team names in a query's `teams` values, whether repeated or one comma-joined value."""
    names = []
    for value in values:
        names.extend(value.split(","))
    return list(dict.fromkeys(name.strip().upper() for name in names if name.strip()))


def picks_from_query(params):
    """The fan's picks and settings a request's `params` name: its teams, its Presets, and each tracked
    player with his own checks."""
    return page.Picks(named_teams(params.get("teams", [])), presets.from_query(params),
                      players.following_from_query(params))


class NoGame(Exception):
    """A catch-up request with no game to show: no such team, or no started game on the Game day."""


def game_id_and_summary(names, now, get):
    """ESPN's id for the started game on the Game day of the first of `names` that has one, and its
    summary.

    Raises NoGame with the phone's words when no name is an NBA team or none has a started game.
    """
    known = espn_abbreviations(get)
    abbreviations = [espn_abbreviation(name, known) for name in names]
    if not any(abbreviations):
        raise NoGame("ESPN doesn't list an NBA team by that name.")
    day = now.date()
    games = get(f"{ESPN}/scoreboard?dates={day:%Y%m%d}")
    today_games = [event for event in games["events"] if start_time(event).date() == day]
    game = next((started_game(today_games, abbreviation)
                 for abbreviation in abbreviations if abbreviation), None)
    if game is None:
        raise NoGame("That team has no started game on the Game day.")
    return game["id"], get(f"{ESPN}/summary?event={game['id']}")


def named_moment(params):
    """The period, minutes and seconds a request names, or None when it names no three numbers."""
    try:
        return params["period"][0], int(params["minutes"][0]), int(params["seconds"][0])
    except (KeyError, ValueError):
        return None


def picked_moment(params):
    """The moment a catch-up screen's pickers name, or Tip-off when the request names none or names a
    moment no clock has."""
    moment = named_moment(params)
    if moment is None:
        return TIP_OFF
    try:
        # The call only asks whether a clock has this moment; the screen names the moment itself.
        moment_seconds(*moment)
    except ValueError:
        return TIP_OFF
    return moment


def catchup_page(team, params, picks, now, get):
    """The catch-up screen for `team`'s game, at the moment the request's pickers name and on the tab it
    asks for, or the words for why the team has no game to show and the way back to the list."""
    # Back returns to the list as the request named it; a fan who follows only players has no team card to
    # return to, so the team whose game it is must not be added to their picks.
    picks = picks._replace(teams=picks.teams or ([] if picks.following else [team]))
    moment = picked_moment(params)
    tab = page.catchup_tab(params.get("tab", [""])[0])
    try:
        game_id, summary = game_id_and_summary([team], now, get)
    except NoGame as error:
        return page.catchup_notice(picks, str(error))
    except ESPN_UNREACHABLE as error:  # say so plainly; a missing answer must not look like a Verdict
        return page.catchup_notice(picks, espn_outage(error))
    return page.catchup_screen(team, picks, game_id, catch_up(summary, *moment), moment, tab)


def pre_game_words(now, pre_game_lines=None):
    """A function giving a game's Pre-Game Line in words, after `pre_game_lines` is refreshed at `now`;
    without `pre_game_lines` every game has none."""
    if pre_game_lines is None:
        return lambda event: None
    pre_game_lines.refresh(now)
    return pre_game_lines.words


def highlight_buttons(now, reels=None):
    """A function giving each started game's ESPN event its highlights button at `now`.

    `reels` finds a game's button, such as a highlights.Highlights; without one every game waits, disabled,
    because no reel was looked for.
    """
    if reels is None:
        return lambda event: highlights.waiting()
    return lambda event: reels.button(highlights.game_of(event), now)


# One row's team and the tracked players on it: the name the request gave the team, ESPN's abbreviation for
# judging it, and the players whose checks fold into its Verdict.
Group = namedtuple("Group", "name abbreviation following")


def row_groups(picks, known):
    """The one row each followed team gets: a team the fan picked, in the order picked, then the team of
    every tracked player whose team no row names yet, with each row's tracked players.

    Two names for one team — a pick of GSW and a player whose team is GS — make one row. `known` is
    ESPN's team list, empty when the caller cannot reach it and only needs the rows' names.
    """
    groups = []
    by_name = {}
    for name in picks.teams:
        key = team_key(name)
        if key in by_name:
            continue
        group = Group(name, espn_abbreviation(name, known), [])
        groups.append(group)
        by_name[key] = group
    for followed in picks.following:
        key = team_key(followed.player.team)
        group = by_name.get(key)
        if group is None:
            group = Group(followed.player.team, espn_abbreviation(followed.player.team, known), [])
            groups.append(group)
            by_name[key] = group
        group.following.append(followed)
    return groups


def player_answers(summary, following, today, get):
    """Each tracked player's (verdict, detail) for `summary`, a player's own ESPN answer failing kept as
    a note so the other players and the team still judge."""
    answers = []
    for followed in following:
        try:
            answers.append(players.night(summary, followed, get, today))
        except players.BAD_ANSWER:
            answers.append((None, players.COULDNT_REACH))
    return answers


def team_row(group, today, today_games, get, fan, highlights, logos, words):
    """One row for `group`'s team on the Game day `today`: the team's Presets and every tracked player on
    it folded into one Verdict, or its Next-game preview when no game has started.

    The row never says which of them earned the Verdict. A player whose own ESPN answer fails contributes a
    note rather than a Verdict, so the team's and the other players' answers still decide. Every row
    carries the team's logo for the card's badge, so the badge shows before any game has started too, and
    the game's Pre-Game Line in words, `words` giving it from ESPN's event, or None.
    """
    abbreviation = group.abbreviation
    logo = logos.get(abbreviation)
    game = started_game(today_games, abbreviation)
    if game is None:
        event = next_event(schedule_for(abbreviation, get), abbreviation)
        if event is None:
            return {**row(group.name, detail="No more games scheduled."), "logo": logo, "pre_game_line": None}
        preview = preview_of(event, today, abbreviation)
        preview["logo"] = logos.get(preview["opponent"])
        return {**row(group.name, preview=preview), "logo": logo,
                "pre_game_line": words(event)}
    summary = get(f"{ESPN}/summary?event={game['id']}")
    answers = player_answers(summary, group.following, today, get)
    if fan.presets or not group.following:
        answers.append(verdict(summary, abbreviation, fan))
    game_verdict, detail = combined_verdict([answer for answer, _ in answers])
    if game_verdict is None:
        detail = next((note for _, note in answers if note), None)
    opponent = opponent_of(game, abbreviation)
    opponent["logo"] = logos.get(opponent["opponent"])
    line = row(group.name, game_verdict=game_verdict, detail=detail, opponent=opponent)
    line["highlights"] = highlights(game)
    line["logo"] = logo
    line["pre_game_line"] = words(game)
    return line


def freemix_unknown_row(name):
    """The row for a name balldontlie lists no NBA team by, made without any games request for it."""
    return row(name, detail=f"balldontlie doesn't list an NBA team called {name}.")


def freemix_opponent_of(game, abbreviation):
    """The started game's opponent for the team named `abbreviation`: its abbreviation as the setup chips
    use, and whether our team is home. Only those two, so the row says nothing about whether the game is
    over."""
    wanted = freemix.canonical(abbreviation)
    home, away = freemix.home_abbreviation(game), freemix.away_abbreviation(game)
    ours_home = freemix.canonical(home) == wanted
    opponent = away if ours_home else home
    return {"opponent": freemix.BALLDONTLIE_TO_ESPN.get(opponent, opponent), "home": ours_home}


def freemix_key(board):
    """The balldontlie key `board` polls with: its own, or the server's when it carries none."""
    key = getattr(board, "key", None)
    if key:
        return key
    return os.environ.get(freemix.KEY_SETTING, "").strip()


def freemix_team_row(group, today, today_games, history, fan, pre_game_lines=None):
    """One row for `group`'s team on the Game day `today` from balldontlie's games: its Verdict from the
    recorded score and clock, or a detail when no game has started.

    The free mix has no plays and no in-game player stats, so only the fan's Presets judge, teams only.
    Every row for a team the league knows carries its badge from the NBA's own image server, so the
    card shows no name as text, and the game's Pre-Game Line in
    words, or None. A started game's row keeps its opponent for as long as its Verdict, until midnight. A
    game scheduled for tonight that has not tipped off says so; the full Next-game preview belongs to
    radiosilence-0kr.5, so until then the card names only the opponent and the Pre-Game Line, neither of
    which gives anything away."""
    abbreviation = group.abbreviation
    logo = freemix.nba_logo(abbreviation)
    game = next((game for game in today_games
                 if game.get("id") is not None and freemix.state_of(game) != "pre"
                 and freemix.involves(game, abbreviation)), None)
    if game is None:
        pre = next((game for game in today_games
                    if freemix.state_of(game) == "pre" and freemix.involves(game, abbreviation)),
                   None)
        if pre is not None:
            pre_opponent = freemix_opponent_of(pre, abbreviation)
            pre_opponent["logo"] = freemix.nba_logo(pre_opponent["opponent"])
            line = row(group.name, detail="That game hasn't started yet.", opponent=pre_opponent)
            line["highlights"] = highlights.waiting()
            line["logo"] = logo
            line["pre_game_line"] = (pre_game_lines.words_for_balldontlie(pre)
                                       if pre_game_lines is not None else None)
            return line
        return {**row(group.name, detail="No more games scheduled."),
                "logo": logo,
                "pre_game_line": None, "highlights": highlights.waiting()}
    history.observe([game])
    moments = history.for_game(game["id"])
    game_verdict, detail = freemix.judge_game(game, moments, abbreviation, fan, pre_game_lines)
    started_opponent = freemix_opponent_of(game, abbreviation)
    started_opponent["logo"] = freemix.nba_logo(started_opponent["opponent"])
    line = row(group.name, game_verdict=game_verdict, detail=detail, opponent=started_opponent)
    line["highlights"] = highlights.waiting()
    line["logo"] = logo
    line["pre_game_line"] = (pre_game_lines.words_for_balldontlie(game)
                               if pre_game_lines is not None else None)
    return line


def freemix_judged_rows(picks, now, board, history, pre_game_lines=None):
    """One row per followed team on `now`'s Game day from balldontlie's free tier, each judged by the
    fan's Presets with the shipped Judge from and Freeze at.

    `board` gives the league's games for the day (one cached answer per cycle) and `history` keeps each
    game's recorded score and clock. ESPN is never read. A tracked player still saved on the phone is
    ignored, so only teams decide."""
    today = now.date()
    if pre_game_lines is not None:
        pre_game_lines.refresh(now)
    groups = row_groups(picks._replace(following=()), set(TEAMS_ONLY_TEAMS))
    if not any(group.abbreviation for group in groups):
        return [freemix_unknown_row(group.name) for group in groups]
    if not freemix_key(board):
        # A copy without a key asks balldontlie for nothing, so no Verdicts: each card carries the
        # source notice instead of claiming nothing is scheduled.
        notice = source_notice(FREE_MIX_SOURCE)
        return [{**row(group.name, detail=notice), "logo": freemix.nba_logo(group.abbreviation),
                 "pre_game_line": None,
                 "highlights": highlights.waiting()} if group.abbreviation
                else freemix_unknown_row(group.name) for group in groups]
    games = board.games_for(today) if board is not None else []
    today_games = [game for game in games
                   if isinstance(game, dict) and _freemix_day(game) == today]
    history.observe(today_games)
    return [freemix_team_row(group, today, today_games, history, picks.fan, pre_game_lines)
            if group.abbreviation else freemix_unknown_row(group.name) for group in groups]


def _freemix_day(game):
    """The Game day of balldontlie's `game`, or None when it names no day."""
    try:
        return freemix.game_day(game)
    except (AttributeError, KeyError, TypeError, ValueError):
        return None


def freemix_root_page(query, now, board, history, pre_game_lines=None):
    """The page at `/` for `query` on the free mix: setup, or one card per followed team.

    Setup offers teams and Presets only, with no player search and no tracked-player controls. Cards carry
    no I'm watching button, and ESPN is never read."""
    params = parse_qs(query)
    picks = picks_from_query(params)._replace(following=())
    catchup_team = params.get("catchup", [""])[0].strip().upper()
    if catchup_team:
        return page.catchup_notice(picks, CATCHUP_REFUSAL)
    showing_setup = "setup" in params or not picks.teams
    if showing_setup:
        if not freemix_key(board):
            return page.setup_screen(list(TEAMS_ONLY_TEAMS), picks,
                                     notice_text=source_notice(FREE_MIX_SOURCE),
                                     players_offered=False)
        return page.setup_screen(list(TEAMS_ONLY_TEAMS), picks, players_offered=False)
    return page.list_screen(freemix_judged_rows(picks, now, board, history, pre_game_lines), picks,
                            catchup_offered=False)


def judged_rows(picks, now, get, reels=None, pre_game_lines=None):
    """One row per followed team on `now`'s Game day, each judged by the fan's Presets and every tracked
    player on it.

    The teams come first, in the order the fan picked them, then the team of every tracked player whose
    team no row names yet. A request that names no team ESPN lists spares the scoreboard a request of its
    own.
    """
    buttons = highlight_buttons(now, reels)
    today = now.date()
    groups = row_groups(picks, espn_abbreviations(get))
    if not any(group.abbreviation for group in groups):
        return [unknown_row(group.name) for group in groups]
    logos = espn_logos(get)
    words = pre_game_words(now, pre_game_lines)
    scoreboard = get(f"{ESPN}/scoreboard?dates={today:%Y%m%d}")
    today_games = [event for event in scoreboard["events"] if start_time(event).date() == today]
    return [team_row(group, today, today_games, get, picks.fan, buttons, logos, words)
            if group.abbreviation else unknown_row(group.name) for group in groups]


def root_page(query, now, get, reels=None, notice=None, pre_game_lines=None):
    """The page at `/` for `query`: setup, the list of cards for the teams it names with each tracked
    player folded into his team's card, or the catch-up screen of the team it names.

    `notice` is the words for a data source this build cannot read; the page says so and reads nothing.
    """
    params = parse_qs(query)
    picks = picks_from_query(params)
    catchup_team = params.get("catchup", [""])[0].strip().upper()
    if catchup_team:
        if notice:
            if teams_only():
                return page.catchup_notice(picks._replace(following=()), CATCHUP_REFUSAL)
            return page.catchup_notice(picks, notice)
        return catchup_page(catchup_team, params, picks, now, get)
    if teams_only():
        # A tracked player still saved on the phone is ignored, so only teams decide the screen.
        picks = picks._replace(following=())
    showing_setup = "setup" in params or not (picks.teams or picks.following)
    if notice is None:
        try:
            if showing_setup:
                return page.setup_screen(sorted(espn_abbreviations(get)), picks)
            return page.list_screen(judged_rows(picks, now, get, reels, pre_game_lines), picks)
        except ESPN_UNREACHABLE as error:  # say so plainly; a missing answer must not look like a Verdict
            notice = espn_outage(error)
    if teams_only():
        if showing_setup:
            return page.setup_screen(list(TEAMS_ONLY_TEAMS), picks, notice_text=notice,
                                     players_offered=False)
        return page.list_screen([row(group.name) for group in row_groups(picks, set())],
                                picks, notice_text=notice, catchup_offered=False)
    if showing_setup:
        return page.setup_screen([], picks, notice_text=notice)
    return page.list_screen([row(group.name) for group in row_groups(picks, set())], picks,
                            notice_text=notice)


def catchup_answer(params, now, get):
    """The rows and plays as of the moment a catch-up request names, in the game of the first named team
    that has started one on the Game day.

    The query names `teams`, `period`, `minutes` and `seconds`; the moment is the same one the catch-up
    screen's pickers offer. ESPN's team list decides which names are teams, and only a team with a game
    that has started on the Game day has a catch-up answer.
    """
    names = named_teams(params.get("teams", []))
    moment = named_moment(params)
    if moment is None:
        return json_answer(400, {"error": "Name a period, minutes and seconds."})
    try:
        _, summary = game_id_and_summary(names, now, get)
    except NoGame as error:
        return json_answer(404, {"error": str(error)})
    try:
        return json_answer(200, catch_up(summary, *moment))
    except ValueError as error:
        return json_answer(400, {"error": str(error)})


def respond(path, now, get, reels=None, pre_game_lines=None, freemix_board=None, freemix_history=None):
    """Return (status, content type, body bytes) for a GET of `path`.

    `now` sets the Game day, `get` returns ESPN's JSON for a URL (the server passes a Cached fetch), and
    `reels` finds each started game's highlights button (the server passes the Highlights cache), and
    `pre_game_lines` gives each game's Pre-Game Line in words (the server passes the PreGameLines). With
    the free mix selected, `freemix_board` gives the league's balldontlie games and `freemix_history` keeps
    each game's recorded score and clock (the server passes its shared pair); ESPN is never read. A data
    source this build cannot read gets its notice, and ESPN is never read in its place.
    """
    url = urlsplit(path)
    source = data_source()
    notice = None if source == ESPN_SOURCE else source_notice(source)
    if url.path == "/presets":
        return json_answer(200, presets.definitions())
    if teams_only():
        if url.path in TEAMS_ONLY_REFUSALS:
            return json_answer(503, {"error": TEAMS_ONLY_REFUSALS[url.path]})
        if url.path == "/rows":
            picks = picks_from_query(parse_qs(url.query))
            rows = freemix_judged_rows(picks, now,
                                        freemix_board if freemix_board is not None else FREEMIX_BOARD,
                                        freemix_history if freemix_history is not None else FREEMIX_HISTORY,
                                        pre_game_lines if pre_game_lines is not None else PRE_GAME_LINES)
            return json_answer(200, {"rows": rows})
        if url.path == "/catchup":
            return json_answer(503, {"error": CATCHUP_REFUSAL})
        if url.path == "/":
            return 200, HTML_TYPE, freemix_root_page(
                url.query, now,
                freemix_board if freemix_board is not None else FREEMIX_BOARD,
                freemix_history if freemix_history is not None else FREEMIX_HISTORY,
                pre_game_lines if pre_game_lines is not None else PRE_GAME_LINES).encode()
    if notice and url.path in ("/players", "/rows", "/catchup"):
        return json_answer(503, {"error": notice})
    if url.path == "/players":
        try:
            return json_answer(200, players.served(get))
        except ESPN_UNREACHABLE as error:
            return json_answer(503, {"error": espn_outage(error)})
    if url.path == "/rows":
        params = parse_qs(url.query)
        picks = picks_from_query(params)
        try:
            rows = judged_rows(picks, now, get, reels, pre_game_lines)
        except ESPN_UNREACHABLE as error:
            return json_answer(503, {"error": espn_outage(error)})
        return json_answer(200, {"rows": rows})
    if url.path == "/catchup":
        try:
            return catchup_answer(parse_qs(url.query), now, get)
        except ESPN_UNREACHABLE as error:
            return json_answer(503, {"error": espn_outage(error)})
    static = url.path[1:]
    if static in STATIC_FILES:  # the manifest and its icons, by name, so no other path reaches disk
        return 200, STATIC_FILES[static], (STATIC_DIR / static).read_bytes()
    if url.path == "/":
        return 200, HTML_TYPE, root_page(url.query, now, get, reels, notice, pre_game_lines).encode()
    return 404, TEXT_TYPE, b"Not found"


CACHE = Cached(fetch)
# The playlist page is read only for a game past its wait, and each game's answer is kept for a while.
HIGHLIGHTS = highlights.Highlights(lambda: fetch_page(highlights.PLAYLIST), oembed)
# Every copy reads its Pre-Game Line from The Odds API with its own key; an empty key shows no line.
PRE_GAME_LINES = pre_game_line.PreGameLines(os.environ.get(pre_game_line.KEY_SETTING, "").strip(), fetch)
# The free mix's league board and each game's recorded score and clock, shared by every request.
FREEMIX_BOARD = freemix.Board(os.environ.get(freemix.KEY_SETTING, "").strip(),
                              lambda url: freemix.fetch_games(url, os.environ.get(freemix.KEY_SETTING, "").strip()))
FREEMIX_HISTORY = freemix.History()


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        status, content_type, body = respond(self.path, datetime.now().astimezone(), CACHE, HIGHLIGHTS,
                                             PRE_GAME_LINES)
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
