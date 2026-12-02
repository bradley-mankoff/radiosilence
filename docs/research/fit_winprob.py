"""Fit winprob.py's constants on game outcomes, then check its Stay away calls against the earlier model's.

Usage: python3 docs/research/fit_winprob.py [cache folder]
The cache folder holds one ESPN summary JSON per finished Mavericks game, named by event id. Standard library only.

The fit reads each game's score, clock, Pre-Game Line and final result, and never ESPN's winprobability array,
because ESPN's terms bar collecting its win-probability numbers. A grid search scores each scored play by the chance
the model gave the team that won, then keeps the sigma and spread weight with the lowest mean log-loss among the
grid points that pass the safety check: no Stay away call in a game decided by FINAL_MARGIN_LIMIT points or fewer,
and no more Stay away calls than the earlier model makes on the same games. The safety check reads the same games
the fit reads, so passing it on this season says nothing about another season; the split-half check is the only
out-of-sample evidence.

The check replays the shipped No blowout losses rule: the opponent's chance at or above the shipped line, at any
play from the Judge from moment to the Freeze at moment. It runs the earlier model (docs/research/own_model.py, with
its deployment parameters and inferred possession) through the same window, so the two models' calls can be compared.
"""

import glob
import json
import math
import os
import statistics
import sys
from collections import namedtuple

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))
import own_model  # noqa: E402
from judging import elapsed, seconds_left  # noqa: E402
from presets import BLOW, FREEZE_AT, JUDGE_FROM  # noqa: E402
from winprob import SIGMA, SPREAD_WEIGHT, home_win_chance  # noqa: E402

SIGMAS = [round(0.20 + 0.01 * step, 2) for step in range(31)]  # 0.20 to 0.50
SPREAD_WEIGHTS = [0.0, 0.25, 0.5, 0.75, 1.0, 1.25, 1.5]
STAY_AWAY_LINE = BLOW.sliders[0].default / 100  # the Stay away line No blowout losses ships with, 0.98
FINAL_MARGIN_LIMIT = 5  # a game decided by this many points or fewer must never read Stay away, won or lost
TEAM = "DAL"
# The earlier model's deployment parameters: docs/research/own_model.py's sigma, spread weight and possession.
EARLIER_SIGMA, EARLIER_WEIGHT, EARLIER_POSSESSION = 0.33, 1.0, 0.5

Fit = namedtuple("Fit", "sigma spread_weight log_loss games plays")


def seconds_remaining(period, clock):
    """Regulation time still to play, or in overtime the current period's time left, treated as the last period."""
    left = seconds_left(clock)
    if period <= 4:
        return (4 - period) * 720 + left
    return left


def final_margin(summary):
    """The team named TEAM's final points ahead, negative when it lost."""
    competitors = summary["header"]["competitions"][0]["competitors"]
    team = next(c for c in competitors if c["team"]["abbreviation"] == TEAM)
    other = next(c for c in competitors if c is not team)
    return int(team["score"]) - int(other["score"])


def team_won(summary):
    """Whether the team named TEAM won the game."""
    return final_margin(summary) > 0


def pregame_line(summary):
    """The Pre-Game Line in points from the home side, or None when ESPN has no line for the game."""
    pickcenter = summary.get("pickcenter") or []
    if pickcenter and pickcenter[0].get("spread") is not None:
        return float(pickcenter[0]["spread"])
    return None


def scored_plays(summary):
    """(home lead, seconds remaining, Pre-Game Line or None, whether home won), one per play that carries a score."""
    competitors = summary["header"]["competitions"][0]["competitors"]
    home = next(side for side in competitors if side["homeAway"] == "home")
    away = next(side for side in competitors if side is not home)
    home_won = int(home["score"]) > int(away["score"])
    line = pregame_line(summary)
    return [(play["homeScore"] - play["awayScore"],
             seconds_remaining(play["period"]["number"], play["clock"]["displayValue"]),
             line, home_won)
            for play in summary.get("plays", []) if "homeScore" in play]


def log_loss(plays, sigma, spread_weight):
    """Mean negative log of the chance the model gave each play's actual winner; lower is better."""
    total = 0.0
    for lead, left, line, home_won in plays:
        chance = min(max(home_win_chance(lead, left, line, sigma, spread_weight), 1e-6), 1 - 1e-6)
        total -= math.log(chance if home_won else 1 - chance)
    return total / len(plays)


def passes_safety_check(summaries, sigma, spread_weight):
    """Whether the constants pass the Stay away safety check: no Stay away call in a game decided by
    FINAL_MARGIN_LIMIT points or fewer, and no more Stay away calls than the earlier model makes on the same games."""
    new_calls = earlier_calls = 0
    for summary in summaries:
        new, earlier = first_stay_away_moments(summary, sigma, spread_weight)
        if new is not None:
            if abs(final_margin(summary)) <= FINAL_MARGIN_LIMIT:
                return False
            new_calls += 1
        if earlier is not None:
            earlier_calls += 1
    return new_calls <= earlier_calls


def fit(summaries):
    """The grid point with the lowest mean log-loss over every scored play of the finished games in `summaries`,
    among the grid points that pass passes_safety_check."""
    plays = [play for summary in summaries for play in scored_plays(summary)]
    by_loss = sorted((log_loss(plays, sigma, weight), sigma, weight)
                     for sigma in SIGMAS for weight in SPREAD_WEIGHTS)
    for loss, sigma, spread_weight in by_loss:
        if passes_safety_check(summaries, sigma, spread_weight):
            return Fit(sigma, spread_weight, loss, len(summaries), len(plays))
    raise ValueError("no grid constants pass the Stay away safety check")


def opponent_chance(home_chance, team_is_home):
    """The chance TEAM's opponent wins, from the home team's chance: the away side's when TEAM is home."""
    return 1 - home_chance if team_is_home else home_chance


def first_stay_away_moments(summary, sigma, spread_weight):
    """Game seconds of the first Stay away in the Judging window for the new model and the earlier one, or None each.

    The window is the shipped one: from Judge from to Freeze at, in game time. The earlier model's possession is
    inferred from play types in sequence order, as own_model.py does, because ESPN publishes no possession flag.
    """
    competitors = summary["header"]["competitions"][0]["competitors"]
    team_is_home = any(c["homeAway"] == "home" and c["team"]["abbreviation"] == TEAM for c in competitors)
    idmap = {c["team"]["id"]: c.get("homeAway") for c in competitors}
    in_sequence = sorted(summary["plays"],
                         key=lambda p: (int(p.get("sequenceNumber") or 0), p.get("wallclock") or ""))
    possession = own_model.possession_after(in_sequence, idmap)
    line = pregame_line(summary)
    prior = -line if line is not None else 0.0
    first_new = first_earlier = None
    for play in sorted(summary["plays"], key=elapsed):
        if "homeScore" not in play:
            continue
        moment = elapsed(play)
        if moment < JUDGE_FROM.default or moment > FREEZE_AT.default:
            continue
        lead = play["homeScore"] - play["awayScore"]
        remaining = seconds_remaining(play["period"]["number"], play["clock"]["displayValue"])
        new_home = home_win_chance(lead, remaining, line, sigma, spread_weight)
        earlier_home = own_model.model_home(lead, remaining, prior, possession.get(play["id"], 0),
                                            EARLIER_SIGMA, EARLIER_WEIGHT, EARLIER_POSSESSION)
        if first_new is None and opponent_chance(new_home, team_is_home) >= STAY_AWAY_LINE:
            first_new = moment
        if first_earlier is None and opponent_chance(earlier_home, team_is_home) >= STAY_AWAY_LINE:
            first_earlier = moment
    return first_new, first_earlier


def compare(summaries, sigma, spread_weight):
    """Print how many games each model calls Stay away in the Judging window, and where they agree."""
    pairs = [first_stay_away_moments(summary, sigma, spread_weight) for summary in summaries]
    new = [first for first, _ in pairs if first is not None]
    earlier = [first for _, first in pairs if first is not None]
    both = [(first, other) for first, other in pairs if first is not None and other is not None]
    print(f"  {len(summaries)} games: new model Stay away in {len(new)}, earlier model in {len(earlier)}; "
          f"both {len(both)}, new only {sum(1 for f, o in pairs if f is not None and o is None)}, "
          f"earlier only {sum(1 for f, o in pairs if f is None and o is not None)}, "
          f"neither {sum(1 for f, o in pairs if f is None and o is None)}")
    if both:
        lags = [(first - other) / 60 for first, other in both]
        print(f"  first-call lag, new minus earlier, minutes: median {statistics.median(lags):+.1f}, "
              f"mean {statistics.mean(lags):+.1f}, worst {max(lags, key=abs):+.1f}")


def main():
    cache = sys.argv[1] if len(sys.argv) > 1 else "/tmp/radiosilence-0kr.2/season"
    summaries = [json.load(open(path)) for path in glob.glob(os.path.join(cache, "*.json"))]
    summaries.sort(key=lambda summary: summary["header"]["competitions"][0]["date"])
    wins = sum(1 for summary in summaries if team_won(summary))
    print(f"{len(summaries)} finished games, {wins} wins; shipped Stay away line {STAY_AWAY_LINE:.2f}")

    everything = fit(summaries)
    print(f"fit on all games: sigma {everything.sigma}, spread weight {everything.spread_weight}, "
          f"log-loss {everything.log_loss:.4f} over {everything.plays} plays")
    compare(summaries, everything.sigma, everything.spread_weight)

    half = len(summaries) // 2
    first_half, second_half = fit(summaries[:half]), summaries[half:]
    print(f"split half: fit on the first {half} games gives sigma {first_half.sigma}, "
          f"spread weight {first_half.spread_weight}; check on the last {len(second_half)}:")
    compare(second_half, first_half.sigma, first_half.spread_weight)

    print(f"shipped constants, sigma {SIGMA}, spread weight {SPREAD_WEIGHT}, on each half:")
    print("  first half:")
    compare(summaries[:half], SIGMA, SPREAD_WEIGHT)
    print("  second half:")
    compare(second_half, SIGMA, SPREAD_WEIGHT)


if __name__ == "__main__":
    main()
