# Fitting the iOS copy's win probability on game outcomes

Date: 2026-12-01. Bead: radiosilence-0kr.2. Code: `winprob.py` (the model) and `docs/research/fit_winprob.py` (the fit and the check; run `python3 docs/research/fit_winprob.py <folder of ESPN summaries>`).

This note replaces the earlier model's constants for the iOS copy. `own-win-probability-model.md` fitted its constants to ESPN's win-probability percentages, which ESPN's terms bar from being collected. This fit reads only each game's score, clock, Pre-Game Line and final result, never ESPN's win-probability array (a test checks that wrong percentages do not move the fit).

## Answer

The shipped constants are sigma 0.28 and spread weight 1.0, fitted on 40,834 scored plays from 83 finished 2025-26 Mavericks games. Against the shipped No blowout losses line of 98%, the new model calls Stay away in 36 of the 83 games and the earlier model in 24. Every call the earlier model makes, the new model makes too, and the new model adds 12 more. Dallas won none of the 36 games the new model called, and lost two of them by 5 points or fewer.

## The data

- ESPN's summary for each finished Dallas regular-season game, 83 games with 26 wins. The earlier note counted 82 games; this run found one more finished game in the schedule.
- The summaries were re-fetched on 2026-12-01 because the earlier cache in `/tmp` was gone. `docs/research/backtest.py` cannot run at HEAD because `app.py` no longer exports `TEAM`, so the fetch used a scratch script that saved the same endpoint's JSON.
- The Pre-Game Line is ESPN's `pickcenter` spread, which is a closing line, not the line at tip-off. 18 of 83 games have none and count as an even line, as the iOS copy will when no line was captured.
- Sign check: home favorites (36 games) won 75% of the time, and home underdogs (29 games) won 41%. The line is quoted from the home side, so negative means the home team is favored.

## The fit

A grid search over sigma from 0.20 to 0.50 and spread weight from 0.0 to 1.5 keeps the pair with the lowest mean log-loss over every scored play, each scored by the chance the model gave the team that won.

| Constants | Mean log-loss over 40,834 plays |
|---|---|
| Fitted: sigma 0.28, spread weight 1.0 | 0.4114 |
| The earlier model's constants: sigma 0.33, spread weight 1.0 | 0.4148 |
| No Pre-Game Line: sigma 0.28, spread weight 0.0 | 0.4351 |

The refit is a small gain over the earlier constants on outcomes. The Pre-Game Line does most of the work, as the earlier note also found.

## Stay away check against the shipped line

The check replays No blowout losses as shipped: the opponent's chance at or above 98%, at any play from 6:00 left in the 2nd quarter to 5:00 left in the 4th. The earlier model runs with its own deployment parameters and inferred possession. Its calls at 95% in the earlier note are not comparable, so both models are measured here at 98%.

| Games (83) | Count |
|---|---|
| New model calls Stay away | 36 |
| Earlier model calls Stay away | 24 |
| Both call it | 24 |
| New model only | 12 |
| Earlier model only | 0 |
| Neither | 47 |

- First-call lag, new minus earlier, in minutes, for the 24 games both call: median minus 1.6, mean minus 2.5, worst minus 11.5. The new model calls earlier.
- Of the 36 new calls, Dallas won 0 games, lost 2 by 5 or fewer points (2026-02-01 against Houston, lost by 4, called with 8.2 minutes left; 2026-04-09 against Phoenix, lost by 5, called with 22.1 minutes left), and lost 34 by 6 or more.
- The earlier model's 24 calls include no win and no loss by 5 points or fewer.

## Split-half check

Fitting on the first 41 games by date gives sigma 0.36 and spread weight 0.0. The check on the last 42 games: the new model calls 18, the earlier model 17, both 17, new only 1, earlier only 0, neither 24. The new model's first call is a median 1.9 minutes later than the earlier model's on this half.

## Limits

- The spread weight is not stable. The first half's fit picks 0.0, and the full season picks 1.0. Forty-one games cannot pin the spread weight, so the shipped 1.0 rests on the full season alone.
- ESPN's closing lines stand in for the Pre-Game Line that The Odds API will supply. They are not the lines at tip-off.
- The fit reads ESPN's score and clock for each game. That is a fact the Bead allows, but it is still ESPN data, and the Boss may want to decide whether the iOS copy keeps training on it.
- One season of one team, with 26 wins, tests the model mostly on blowouts. The two close losses above show the rule can still fire on a game that Dallas lost by 5.
