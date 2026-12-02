"""The home team's chance to win, worked out from the score, the time left and the Pre-Game Line.

The iOS copy runs on the $0 mix, which has no win probability of its own, so it uses this model instead of
ESPN's percentages. It is a Stern-style Brownian-motion model: the home lead drifts toward the Pre-Game Line's
expected margin, and its spread grows with the square root of the time left, so P(home win) is the normal CDF
of mean / spread, with mean = lead + spread_weight * expected_margin * left / 2880 and spread = sigma * sqrt(left).
It takes no possession, because the $0 mix carries no plays. SIGMA and SPREAD_WEIGHT were fitted on game outcomes
by docs/research/fit_winprob.py on the 83 finished 2025-26 Mavericks games, among the constants that make no Stay
away call in a game decided by 5 points or fewer and no more calls than the earlier model; the fit and its check
against the Stay away line are in docs/research/own-win-probability-fit.md.

The Pre-Game Line is in points from the home side, as betting lines are quoted: -4.5 means the home team is
favored by 4.5, and None means no line was captured before tip-off, which counts as an even line.
"""

import math

SIGMA = 0.35  # points of noise per square root of a second left, fitted on game outcomes and checked for Stay away calls
SPREAD_WEIGHT = 1.0  # how far the Pre-Game Line's expected margin carries into the game, fitted on game outcomes
REGULATION = 2880  # seconds in regulation, the scale the Pre-Game Line's drift is measured against


def home_win_chance(lead, seconds_left, pregame_line=None, sigma=SIGMA, spread_weight=SPREAD_WEIGHT):
    """The home team's chance to win, as a fraction from 0 to 1.

    `lead` is the home team's points ahead (negative when behind), and `seconds_left` is the regulation time
    still to play, plus the current overtime period's time left when in overtime. Under one second left counts as
    one second, so the answer stays defined at the final buzzer. `sigma` and `spread_weight` default to the fitted
    constants; the fit passes its own while it searches.
    """
    left = max(seconds_left, 1.0)
    expected_margin = -pregame_line if pregame_line is not None else 0.0
    mean = lead + spread_weight * expected_margin * left / REGULATION
    z = mean / (sigma * math.sqrt(left))
    return 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))
