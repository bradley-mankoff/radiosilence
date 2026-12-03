# RadioSilence

RadioSilence (called Bad Game Warning until 2026-11-14) tells a fan whether a game is worth watching from behind, without spoiling it. These are the words the project uses for that.

## Watching

**Watching from behind**:
Starting a game after tip-off, often at halftime or later, and catching up by skipping the commercials.
_Avoid_: delayed viewing, DVR viewing

**Spoiler**:
Anything that tells the fan more about how a game is going than the Verdict does, such as the score, clock, quarter, a win-probability percentage, or a highlight title that names the winner.
_Avoid_: leak

**Game day**:
The local calendar day on which a game tips off; its Verdict stays up until midnight.

## Judging a game

**Verdict**:
The one answer the page gives about a game: Watch, Stay away or Too early to call.
_Avoid_: score, rating, recommendation

**Team row**:
The one card the list shows for a team's game. It carries a single Verdict for the team's Presets and
every tracked player on that team together, reads Watch when the team or any tracked player on it earns
it, and never says which of them did.
_Avoid_: player card, team-or-player verdict

**Watch**:
The Verdict for a game that is still worth watching.

**Stay away**:
The Verdict for a game that is out of reach for the fan's team.
_Avoid_: don't watch, skip, bad game, call it off

**Too early to call**:
The Verdict for a game the fan's Presets cannot judge yet: not enough of the game has been played, or
the answer waits for the final.

**Reading**:
One win-probability value for a moment of a game: a value ESPN publishes after a play, or a value our own model works out from the score, the time left and the Pre-Game Line. On the free mix each poll's score and clock becomes a Reading through our own model, so the same Presets judge from the record the server has seen.
_Avoid_: data point, sample, tick

**Stay away line**:
The opponent's win probability above which a game counts as out of reach.
_Avoid_: threshold, cutoff, odds

**Judge from**:
The point in a game from which the Presets that use it start reading: 6:00 left in the 2nd quarter
unless the fan moves it.
_Avoid_: start point, window start

**Freeze at**:
The point in a game after which those Presets keep the answer they had: 5:00 left in the 4th quarter
unless the fan moves it.
_Avoid_: end point, cutoff

**Preset**:
One named kind of game a fan likes to watch, such as wins for my team, close games or high-scoring games. A fan picks any number of Presets and chooses whether a game must fit all of them (AND) or any one (OR) to read Watch.
_Avoid_: filter, mode, profile

The Presets that ship are **Wins for my team**, **No blowout losses**, **Close games** and **High-scoring games**. A fan's edits to a Preset's settings overwrite its shipped definition, and Reset to default restores it.

**Pre-Game Line**:
Who was favored and by how much, as the betting line stood before tip-off, shown on a team's card before and after tip-off as one line under the label, "Pre-Game Line: POR -4.5": the favorite's abbreviation, then its spread as a negative number ("POR -4" for a whole number), or "Pre-Game Line: Even" for a zero line. It comes from The Odds API in every copy, is frozen at tip-off, and also feeds the win probability on the iOS copy. A line that moves during the game is never shown, because it follows the score.
_Avoid_: odds, spread, live line

**Close ending**:
A game that was within 5 points at some moment in the last 5:00 of the 4th quarter. It is enough on its own for Close games.

**Close along the way**:
A game that was within 9 points for more than 66% of its time. Close games falls back to it when there is no Close ending.

**Tracked player**:
A player a fan follows instead of, or as well as, a team, judged on the end-of-game numbers the fan sets, and projected during the game by the share of the player's usual minutes already played. His checks fold into his team's row, so the list still shows one row per team.

**Catch-up view**:
The box score or play-by-play as of the quarter and clock the fan sets, opened by the I'm watching button and rebuilt from the saved play-by-play, never showing anything later.

## When no game is on

**Next-game preview**:
The day, time and opponent of the next game, shown when no game has tipped off on the Game day.

**Opponent**:
The team the followed team plays, shown under the team once its game has tipped off as "vs ORL" at
home or "at POR" away, by the abbreviation the setup chips use, with no day and no tip-off time. It stays
on the card for as long as the game's Verdict does, until midnight, and says nothing about whether the game
is over.
