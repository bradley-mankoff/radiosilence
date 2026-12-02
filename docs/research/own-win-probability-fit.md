# Fitting the iOS copy's win probability on game outcomes

Date: 2026-12-01. Beads: radiosilence-0kr.2 (the fit) and radiosilence-0kr.6 (the Stay away safety check). Code: `winprob.py` (the model) and `docs/research/fit_winprob.py` (the fit and the check; run `python3 docs/research/fit_winprob.py <folder of ESPN summaries>`).

This note replaces the earlier model's constants for the iOS copy. `own-win-probability-model.md` fitted its constants to ESPN's win-probability percentages, which ESPN's terms bar from being collected. This fit reads only each game's score, clock, Pre-Game Line and final result, never ESPN's win-probability array (a test checks that wrong percentages do not move the fit).

## Answer

The shipped constants are sigma 0.35 and spread weight 1.0. The fit picks them as the lowest-loss pair that passes a safety check: it makes no Stay away call in a game Dallas won or lost by 5 points or fewer, and it makes no more Stay away calls than the earlier model makes on the same games.

Against the shipped No blowout losses line of 98%, the new model calls Stay away in the same 24 of the 83 games as the earlier model, and in no other game. All 24 are losses by 6 points or more. The earlier draft of this fit, at sigma 0.28, called 36 games, two of them losses by 4 and 5 points, so the safety check is what keeps those calls out.

## The data

- ESPN's summary for each finished Dallas regular-season game, 83 games with 26 wins. The earlier note counted 82 games; this run found one more finished game in the schedule.
- The summaries were re-fetched on 2026-12-01 because the earlier cache in `/tmp` was gone. `docs/research/backtest.py` cannot run at HEAD because `app.py` no longer exports `TEAM`, so the fetch used a scratch script that saved the same endpoint's JSON.
- The Pre-Game Line is ESPN's `pickcenter` spread, which is a closing line, not the line at tip-off. 18 of 83 games have none and count as an even line, as the iOS copy will when no line was captured.
- Sign check: home favorites (36 games) won 75% of the time, and home underdogs (29 games) won 41%. The line is quoted from the home side, so negative means the home team is favored.

## The fit and its safety check

A grid search covers sigma from 0.20 to 0.50 and spread weight from 0.0 to 1.5. Each grid point gets a mean log-loss over every scored play, scoring each play by the chance the model gave the team that won. The fit then keeps the lowest-loss grid point that passes the safety check:

- No game decided by 5 points or fewer gets a Stay away call. This is a stricter reading than the Bead's "lost by 5 or fewer": a win by 5 or fewer also counts. No call in the chosen constants falls in a win, so this changes no number here.
- Its Stay away calls are no more numerous than the earlier model's on the same games.

The log-loss alone would pick sigma 0.28, which makes the two close-loss calls. The table shows the trade-off across the sigma values that matter, at spread weight 1.0 unless noted. Calls are on the full season, at the shipped 98% line, in the Judging window.

| Constants | Mean log-loss, 40,834 plays | Stay away calls | Calls in games decided by 5 or fewer | Calls in losses by 6 or more |
|---|---|---|---|---|
| Sigma 0.28 (lowest log-loss, rejected) | 0.4114 | 36 | 2 | 34 |
| Sigma 0.31 | 0.4128 | 33 | 1 | 32 |
| Sigma 0.32 | 0.4137 | 30 | 0 | 30 |
| Sigma 0.33 (the earlier model's constants) | 0.4148 | 27 | 0 | 27 |
| Sigma 0.34 | 0.4160 | 26 | 0 | 26 |
| **Sigma 0.35 (shipped)** | **0.4174** | **24** | **0** | **24** |
| Sigma 0.36 | 0.4188 | 24 | 0 | 24 |
| Sigma 0.36, spread weight 0.0 (the first-half fit) | 0.4454 | 25 | 0 | 25 |

Why 0.35 and not 0.33: sigma 0.33 keeps the earlier model's log-loss, but it makes three more calls than the earlier model, all in losses by 6 or more. The safety check as coded allows no call beyond the earlier model's count, so sigma 0.33 fails it. The Bead (radiosilence-0kr.6) would also allow such extra calls with a stated reason; the code does not, and sigma 0.35 needs no such allowance. The reason for preferring the earlier count is that a fan can only trust a call that the earlier model already makes, and sigma 0.35 makes exactly those 24 calls. The price is 0.0026 of mean log-loss against sigma 0.33.

Why 0.35 and not a higher sigma: from 0.35 to 0.40 at spread weight 1.0 every point makes the same 24 calls with none in a game decided by 5 points or fewer, and mean log-loss rises as sigma grows. 0.35 is the lowest-loss point on that plateau.

The sigma edge: sigma 0.31 is the nearest value that makes a call in a game decided by 5 points or fewer, and 0.32 to 0.34 make no such call but more calls than the earlier model. The choice is therefore sensitive to where the plateau starts, which the limits below return to.

## Stay away check against the shipped line

The check replays No blowout losses as shipped: the opponent's chance at or above 98%, at any play from 6:00 left in the 2nd quarter to 5:00 left in the 4th. The earlier model runs with its own deployment parameters and inferred possession.

| Games (83) | Count |
|---|---|
| New model calls Stay away | 24 |
| Earlier model calls Stay away | 24 |
| Both call it | 24 |
| New model only | 0 |
| Earlier model only | 0 |
| Neither | 59 |

- First-call lag, new minus earlier, in minutes, for the 24 games both call: median +0.3, mean +1.3, worst +9.8. The new model now calls slightly later than the earlier model did at sigma 0.28, where the lag was negative.
- All 24 calls are losses by 6 points or more. Dallas won none of the games it called, and no call falls in a game decided by 5 points or fewer.

## Split-half check

The fit on the first 41 games by date picks sigma 0.36 and spread weight 0.0, the lowest-loss grid point on those games, and that point passes the safety check on them. Applied to the last 42 games, those first-half constants make 18 Stay away calls to the earlier model's 17, with 17 in both and 1 new only. That extra call is at 2026-02-27, a home loss to Sacramento by 9 points. It is a loss by 6 or more, so it makes no call in a game decided by 5 points or fewer, but it is one call more than the earlier model's count on that half, which the safety check would not allow.

The shipped constants, sigma 0.35 and spread weight 1.0, do better on each half:

| Half | Games | New model calls | Earlier model calls | Both | New only | Earlier only | First-call lag, median |
|---|---|---|---|---|---|---|---|
| First | 41 | 7 | 7 | 7 | 0 | 0 | +0.9 minutes |
| Second | 42 | 17 | 17 | 17 | 0 | 0 | +0.3 minutes |

The spread weight is the unstable constant. The first half picks 0.0 and the full season picks 1.0, and 41 games cannot pin it. The shipped 1.0 rests on the full season, and the shipped constants make the same calls as the earlier model on both halves.

## Limits

- The safety check and the fit read the same 83 games, so a clean result here cannot show the constants will hold on another season. The split-half check is the only out-of-sample evidence, and it does not settle the spread weight.
- The earlier constants made two calls in games decided by 5 points or fewer in this same season. A different season can still produce such a call with these constants, and the replay script will show it when run on that season.
- Sigma is near an edge. Sigma 0.31 makes a call in a game decided by 5 points or fewer, and 0.32 to 0.34 make more calls than the earlier model. Sigma 0.35 is the lowest-loss point with no extra call on this season, not a point with a wide margin on both sides.
- ESPN's closing lines stand in for the Pre-Game Line that The Odds API will supply. They are not the lines at tip-off.
- The fit reads ESPN's score and clock for each game. That is a fact the Bead allows, but it is still ESPN data, and the Boss may want to decide whether the iOS copy keeps training on it.
- One season of one team, with 26 wins, tests the model mostly on blowouts.
