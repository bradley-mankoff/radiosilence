# RadioSilence

Tells a fan, without spoilers, whether each followed NBA team's game or tracked player's night is worth watching from behind.

Open the page and pick any number of the 30 NBA teams and, if you like, players by typing part of a name. The phone remembers the picks, and the main screen shows one card per team with only a coloured dot for the Verdict:

- **Watch** (green): your Presets fit the game, or a tracked player on that team is on track for his
  checks. The card never says which.
- **Stay away** (red): none of them fit. No blowout losses reads Stay away while the opponent's chance
  is 98% or more, and freezes the answer at 5:00 left in the 4th.
- **Too early to call** (yellow): not enough of the game has been played to judge yet; Wins for my team
  waits for the final.

The Presets that ship are **Wins for my team**, **No blowout losses**, **Close games** and
**High-scoring games**. Setup offers them as chips: pick any number, choose whether a game must fit all of
them (AND) or any one (OR), and move each one's sliders, which show their values as they move (98%, 5
points, 6:00 left in the 2nd). Your edits overwrite the shipped values on the phone, and Reset to default
puts them back.

Tracking a player folds his checks into his team's card, with his own settings: set numbers to reach for
points, rebounds, assists, threes made, steals and blocks, tick double-double or triple-double, and choose
Any one fits or All must fit from a small toggle beside his name. Each tracked player keeps his own
targets, ticks and AND or OR, so two players can aim at different nights. During the game a player is
Watch when on track by the share of his usual minutes already played; after the final only the numbers
actually reached count. The team's card reads Watch when the team or any tracked player on it earns it,
and never says which, so a player who did not play stays silent.

A team with no started game shows its next game's day, time and opponent instead. Tap a card to open the
one rules panel applied to it: your Presets with their values and the AND or OR, and each tracked player
on that team with his own numbers, ticks and AND or OR. It never says which rule fitted. The page
refreshes itself every minute, and says plainly when ESPN cannot be reached. A finished game keeps its
Verdict until midnight.

The Mac computes the Verdicts and the page contains only them: no score, clock, quarter or win-probability percentage. Each card whose game has tipped off also carries a highlights button: it reads **No highlights yet** and is disabled until 3 hours 30 minutes after the scheduled tip-off and until a reel is found, then **End Highlights** opens YouTube at the NBA's ending video, or at the last two minutes of its full-game reel. The page never carries a video's title, thumbnail or length. The catch-up view opens from a card's **I'm watching** button.

## Running

A launchd agent (`com.bradley.radiosilence.plist`, copied to `~/Library/LaunchAgents/`) starts the server at login on port 8765.
Open `http://Bradleys-MacBook-Pro-2.local:8765/` on the home network, or the Tailscale Serve address from the phone. In Safari, Share, Add to Home Screen adds it as RadioSilence.

Restart after editing: `launchctl kickstart -k gui/$UID/com.bradley.radiosilence`.
Tests: `python3 -m unittest`.

## Data source and license

The code is licensed under the [Apache License 2.0](LICENSE), copyright 2026 Bradley Mankoff, so anyone may
run and change their own copy.

**ESPN use is personal only.** ESPN's terms allow personal, noncommercial use and forbid automated
extraction, so a copy that reads ESPN is for your own personal use. A public or hosted copy needs a licensed
data source.

The server reads the `RADIOSILENCE_DATA_SOURCE` environment variable, which defaults to `espn`. Set it to
`free-mix` to name the $0 mix (balldontlie's free tier for live score and clock plus The Odds API's free
tier for the pre-game line). On the free mix the server polls balldontlie once per cycle for tonight's
games, keeps a record of each game's score and clock as it goes, and judges each followed team with the
same Presets; a record starts when the server first sees a game, so a server started mid-game judges from
what it has. The free tier allows 5 requests a minute, so the league answer is cached and the server backs
off when refused.

Set `RADIOSILENCE_BALLDONTLIE_API_KEY` to your own free balldontlie key. A copy without a key asks
balldontlie for nothing and shows no Verdicts on the free mix.

Every copy reads each team's Pre-Game Line from The Odds API, so set `RADIOSILENCE_ODDS_API_KEY` to your own
free key. A copy without a key shows no line and asks The Odds API for nothing; the rest of the card still
shows its Verdict.
