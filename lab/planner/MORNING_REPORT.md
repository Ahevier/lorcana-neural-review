# Overnight report: a stronger Lorcana bot, and a first look at judging decks

Monday, November 16, 2026, written about 7:35 AM. Everything is in
`~/Downloads/brain/lorcana-lab/planner/`. No existing project file was changed; every
file I wrote is inside `planner/`.

## The short version

- **The bot works, and tuning made it better on decks it never saw.** On 8 held-out
  decks and fresh deals, the final bot beats the bot I started the night with 58.9% of
  the time, and your heuristic 72.9% (the original managed 64.3%). It beats the trained
  legacy net 81% of the time and the quest-first script 89%. All 8,736 games finished,
  with no errors.
- **Tuning taught it to play board first instead of racing for lore.** The winning
  weights were an early/late fit to who won the recorded games. Random tweaks alone
  added less.
- **The nine-number board score is now used up.** 258 more tweaks found nothing
  better, and fitting 15 times more positions gave the same accuracy. The next gain
  needs a richer board score, which is a good job for a neural network.
- **Deck verdicts depend on the bot.** Under your heuristic, the legacy-net track's best
  deck wins the round robin; under the final bot it comes last. The two planner
  versions mostly agree with each other (rank correlation +0.75), but the top deck
  still moved. Trust a deck ranking only when a stronger bot reproduces it.
- **This isn't meta discovery.** These are 8 fixed decks with no tournament decks, and
  the project's gated meta benchmark is still NOT_READY.
- **Two things wait on you:** approving the bot's use of the true game state (it needs
  an AGENTS.md change), and choosing the next step. I recommend strengthening the
  board score before any deck search.

## What the bot is

It plays one turn at a time. On its own turn it tries out sequences of actions on a
copy of the game, using your project's real rules engine, and keeps the sequence whose
end-of-turn board scores best. Lorcana makes this practical: under rule 4.1.2 only the
player whose turn it is takes actions, so the bot's own turn is almost fully under its
control. The unknowns are the cards it will draw and the opponent's hand. It deals
those at random from the cards it can't see, so it never peeks.

The board score is a weighted sum of nine generic numbers, for example the lore lead,
the lore the bot could quest for next turn, ink, cards in hand, and how many of its
exerted characters the opponent could banish. Nothing in it is specific to any card;
cards matter through what they do to those numbers. Tuning, overnight, meant finding
better weights.

## What happened overnight

| Time | What | Result |
|---|---|---|
| 01:55 | Stopped Codex's fixed-deck training run, as you allowed | It had run about 12 minutes; its curves are in `output/experiments/fixed-deck-20261116/curves.html` |
| 02:04–02:30 | Tuning run 1: random weight tweaks, each tested against the current best in paired games | 52 tweaks tried, 6 adopted; 6,408 games |
| 02:30–04:04 | Tuning run 2: tweaks plus, every few candidates, a weight set fitted to who won the recorded positions | 144 tried, 16 adopted (14 tweaks and 2 early/late fits; none of the 12 single fits); 20,664 games |
| 04:00 | Found a flaw in how runs 1 and 2 compared two weight sets (below), fixed it, added a test | |
| 04:05–06:30 | Tuning run 3, with the fix, from run 2's best weights | 258 tried, none adopted; 32,472 games |
| 06:32–07:21 | Fitted weights to every recorded position, then the final test on held-out decks and seeds, then deck round robins under three different bots | Below |

In total the machine played 75,576 games overnight, all on this Mac's 10 cores:
59,544 for tuning, 576 in development checks, 8,736 in the held-out benchmark and
6,720 in the round robins. Nothing used a GPU, a paid service or the internet.

### The flaw I found at 4 AM

The tuner decides whether new weights beat the current best by playing both sets
against each other on randomly paired decks. Each pairing was meant to be played
twice: once with the new weights on deck A, then with them on deck B, so that a
lucky deck draw cancels out. My code swapped the seats but also swapped the decks
back, so the new weights kept the same deck all four times. Deck luck leaked into
every comparison.

I measured how much that matters from earlier games. A typical deck pairing on the
tuning decks is about a 60–40 matchup, so the leak made each comparison noisier,
but not useless. I stopped run 2, saved the exact code each run used next to its
results (`source-at-run/`), fixed the pairing, and added a test that fails on the
old code. Run 3 used the fixed comparison. The held-out benchmark below never had
this problem.

I also simulated the adoption test to see what the flaw did. A tweak exactly as
strong as the current best gets adopted 6.1% of the time with correct pairing and
7.8% with the flaw. So the flaw let a few extra lucky tweaks through, but it doesn't
explain why run 2 adopted 16 sets and run 3 none. The likelier reason is that run 2
had climbed about as far as these nine numbers allow (see "What the tuning learned").
The test is lenient by design (an equal tweak still passes about 6% of the time), which
is why only the held-out test below counts.

## Final test on decks and seeds tuning never saw

Eight decks the tuner never saw: four random legal decks and the best deck from each
of the project's four training tracks (PPO, legacy net, PPS, Voyager). Every one of
the 28 deck pairings, both ways round, both starting players, 6 shuffle seeds each:
672 games per match, from a seed range tuning never touched. The intervals come from
resampling whole deck pairings, so they include deck-to-deck variation, not just
coin-flip noise. All 8,736 games finished, with no errors and no unfinished games.

| Match (first bot's win rate) | Wins / games | Win rate | 95% interval |
|---|---|---|---|
| **Final bot vs original bot** | 396 / 672 | **58.9%** | 54.6–63.0% |
| Bot after run 1 vs original bot | 364 / 672 | 54.2% | 50.0–58.6% |
| Final bot vs bot after run 1 | 366 / 672 | 54.5% | 50.0–58.6% |
| Weights fitted to all 1.29M positions vs original bot | 378 / 672 | 56.2% | 53.0–59.7% |
| Weights fitted at 2:22 AM (85k positions) vs original bot | 383 / 672 | 57.0% | 52.2–61.3% |
| Final bot vs weights fitted to all positions | 350 / 672 | 52.1% | 47.8–56.3% |
| Final bot vs early/late weights fitted to all positions | 335 / 672 | 49.9% | 45.2–54.6% |
| Original bot vs your heuristic | 432 / 672 | 64.3% | 60.1–68.3% |
| **Final bot vs your heuristic** | 490 / 672 | **72.9%** | 69.6–76.3% |
| Final bot vs the quest-first script | 595 / 672 | 88.5% | 85.1–91.7% |
| Final bot vs the trained legacy net | 546 / 672 | 81.2% | 77.5–85.1% |
| Your heuristic vs the trained legacy net | 363 / 672 | 54.0% | 49.9–58.6% |
| Final bot plus a look at the opponent's reply vs final bot | 348 / 672 | 51.8% | 47.5–56.0% |

"Final bot" is run 2's best weights; run 3 found nothing better. "Original bot" is the
same search with the hand-written weights it started the night with.

What it shows:

1. **Tuning worked, and it carried over to decks it never saw.** The final bot beats the
   original 58.9% of the time. Against your heuristic it went from 64.3% to 72.9%.
   Because every match used the same deals, I could compare the two bots game by game
   against the heuristic. The final bot won 93 deals that the original lost, and lost
   35 that the original won: a gain of 8.6 points (95% interval 5.5 to 12.1).
2. **Most of the gain came from fitting weights to outcomes.** Run 1's random tweaks
   alone gave 54.2%. A single set of weights fitted to who won gets 56–57%, and the
   early/late fit to all positions plays exactly as well as the final bot (49.9% head
   to head). That makes sense: run 2's winning weights were themselves an early/late fit.
3. **More data didn't help.** Weights fitted to 1.29 million positions played no better
   than weights fitted to 85,000 (0.7 points worse on the same deals, interval −3.7 to
   +2.7).
4. **Looking one opponent turn ahead didn't help** at this point: 51.8% (interval
   47.5–56.0%) for 1.8 times the time per game.
5. **Against the trained bots, the gap is large.** The final bot beats the legacy net
   81% of the time and the quest-first script 89%. Your heuristic beats the legacy net
   only 54% of the time.

Fitting one rating to all 13 matches (a Bradley-Terry model, shown as Elo-style points
with your heuristic at 0) puts them in this order: quest-first script −174, legacy net
−46, heuristic 0, original bot +114, after run 1 +146, single fitted weights +162,
final bot +181, final bot with the reply check +193. A 100-point gap means the
stronger bot wins about 64% of the time. The ratings summarise the table; they aren't
a separate measurement.

Costs, on one core: 2.2–2.4 seconds for a game between two bots, 1.5–1.7 seconds
against a script, and 4.1 seconds with the reply check. The whole benchmark took 29.5
minutes on 10 cores. The starting player won 57–60% of most matches, close to the
58.8% seen in the heuristic's own round robin.

## What the tuning learned

Raw weights are hard to compare because the nine numbers come in different units: a
lore lead of 3 is a lot, a strength-plus-willpower lead of 3 is not. So the table shows
each number's share of the bot's attention: its weight times how much that number
typically varies between positions in real games, as a share of the total. A negative
share is a penalty.

| Board number | Original bot | After run 1 | Final bot, early game | Final bot, late game | One set fitted to all positions |
|---|---|---|---|---|---|
| Lore lead | 36% | 41% | 4% | 23% | 23% |
| Lore it can quest for next turn | 28% | 27% | −9% | 8% | 11% |
| Board: strength plus remaining willpower | 11% | 12% | **42%** | **38%** | **36%** |
| Cards in hand | 7% | 6% | 20% | 14% | 14% |
| Ink, up to 7 | 6% | 9% | 18% | 6% | 8% |
| Ink beyond 7 | 0% | 0% | 0% | 1% | 0% |
| Lore on its exerted characters that can be banished | −8% | −3% | −1% | −3% | −5% |
| Stats of those characters | −3% | −1% | −4% | −1% | −2% |
| Race: turns the opponent needs to reach 20, minus its own | 0% | 1% | 4% | 8% | 1% |

The final bot uses its early weights through turn 4 and its late weights from turn 12,
blending in between. Turns count both players, and a game lasts about 18.

The hand-written weights made the original bot a lore racer: almost two thirds of its
attention went to lore it had or could quest for. Run 1's tweaks kept that style. The
weights that won play board first: board strength is the biggest single factor, the
early game nearly ignores lore in favour of building board, cards and ink, and lore
only takes a real share later. A plain fit to who won, with no tuning at all, lands
on almost the same proportions, so the self-play results and the outcome data agree.

Two caveats. Fitted weights describe what predicts winning, not necessarily what
causes it: a big hand may signal being ahead rather than be a reason to hold cards.
That's why the benchmark, not the fit, is the evidence. And this is the best style
for these decks, in this engine, with this search. It's a finding about the bot, not
yet a claim about Lorcana.

**The nine-number board score is used up.** Two separate signs:

- Run 3 tried 258 variations of the final weights over 32,472 games and adopted none.
  In simulation, if even one in ten of them had been 2 points better, the test would
  have adopted about five. Tweaking these nine weights has stopped paying.
- Fitting 15 times more positions (1.29 million instead of 85,000) gave the same
  prediction quality: either fit calls the eventual winner from an end-of-turn
  position 72% of the time (AUC 0.816 vs 0.817), and the two weight sets play
  equally well.

In machine-learning terms this is underfitting, also called high bias: the model is
too simple for more data to help. The way forward is a richer board score, and that's
the natural place for a neural network (see the last section).

## Can it judge decks? A first look

To see whether the bot can judge decks, I ran a round robin of the 8 evaluation decks
under three different bots: your heuristic, the original bot and the final bot. In
each, the same bot plays both sides, so only the decks differ. Every pairing, both
ways round, both starting players, 20 shuffle seeds: 80 games per matchup and 2,240
games per bot, on identical deals for all three. All 6,720 games finished.

Win rate against the other seven decks, with rank:

| Deck | Colours | Under your heuristic | Under the original bot | Under the final bot |
|---|---|---|---|---|
| Legacy-net track best | Sapphire | **68% (#1)** | 50% (#5) | 35% (#8) |
| Voyager elite | Ruby/Amber | 56% (#2) | 44% (#6) | 47% (#5) |
| PPO track best | Emerald/Ruby | 55% (#3) | 53% (#2) | **65% (#1)** |
| Random deck 2 | Sapphire/Emerald | 54% (#4) | 42% (#7) | 40% (#7) |
| Random deck 4 | Emerald | 51% (#5) | **64% (#1)** | 57% (#3) |
| Random deck 3 | Amber/Steel | 48% (#6) | 42% (#8) | 44% (#6) |
| Random deck 1 | Amethyst/Amber | 43% (#7) | 53% (#2) | 59% (#2) |
| PPS elite | Steel | 25% (#8) | 52% (#4) | 53% (#4) |

Each figure is good to about ±4 points (95%). The full matchup tables are in
`runs/rr-*.json` and `runs/rr-*.log`.

What it shows:

1. **The bot decides the verdict.** Your heuristic and the planners rank the decks in
   nearly opposite orders (rank correlation −0.17 with the original bot and −0.38 with
   the final bot). Between the heuristic and the final bot, 17 of the 28 matchups
   change favourite, and a typical matchup moves 24 points beyond what noise explains.
   A paired test on the identical deals rules out chance (p < 0.0001 for every pair of
   bots). The legacy-net deck wins under the heuristic and comes last under the final
   bot. PPS elite loses nearly everything under the heuristic and is mid-table under
   both planners.
2. **Decks found with weak bots look tuned to weak play.** The legacy-net deck gets
   worse the stronger the bot: 68%, then 50%, then 35%. The likely reason is that it
   came out of a training track whose bot plays only a little better than a script, so
   that track's deck search rewarded decks that beat weak play. This is the trap you
   were worried about: a deck search with a weak bot finds decks that beat that weak
   bot.
3. **The two planners mostly agree, but not completely.** Rank correlation +0.75, and
   their matchup patterns agree about as well as the noise allows (correlation 0.62,
   against a ceiling of 0.65 for two noisy measurements of identical matchups). Still,
   the final bot moves a typical matchup by about 10 points beyond noise, flips 8 of
   the 28 favourites (PPO track best against the legacy-net deck goes from 45% to 74%),
   and picks a different top deck.
4. **The field ranking is stable; the equilibrium isn't yet.** Under the final bot,
   splitting the 20 seeds into two halves gives exactly the same order of the 8 decks.
   The equilibrium (the deck mix no single deck can beat) is all PPO track best on the
   full data, but each half gives a different mix of random deck 4, PPO track best and
   random deck 1. An equilibrium hinges on a few close matchups, and measuring single
   matchups reliably needs about 270 games each under the final bot, by the split-half
   estimate, against 80 here.

Games also got longer as the bot got stronger: 15.2 turns under the heuristic, 18.3
under the original bot and 20.7 under the final bot. The starting player won 56–59%
under all three.

## What this means for finding the best deck

**Use this bot as the project's yardstick.** It's the strongest player in the project
by a wide margin, it needs no training, and its strength is measured against fixed
references on decks and deals it never saw. Every deck verdict depends on the pilot,
so the pilot has to be the best one available.

**For a stronger bot, improve the board score first.** Tuning has stalled, 15 times
more data fit no better, and looking at the opponent's reply turn gained nothing
measurable. A bigger search helps somewhat but costs time on every game: 16 lines of
up to 14 actions, instead of 8 lines of up to 10, gained about 4 points against your
heuristic in the scratch benchmark before tonight (68.8% vs 64.3%). The main limit is
what the board score can't see. Two routes, in order:

1. *Add the board facts the score is blind to.* For example: cards in hand it could
   actually play next turn, inkable cards left, characters that could challenge and
   survive, keywords on the board (Evasive, Bodyguard, Ward, Rush, Challenger),
   location lore, and songs it could sing. Each is a few lines in `evaluation.py`, and
   the same benchmark says within half an hour whether it helps.
2. *Train a small neural network as the board score* (a "value network"). It reads a
   richer description of the position (what's on each board, hand sizes, ink, lore,
   turn) and outputs the chance of winning. You train it on positions from the bot's
   own games, plug it into the same search, and repeat: play, record, retrain. That's
   the AlphaZero recipe without the move-suggesting half. It's also a good way to learn
   neural-network training, because progress is measured in games won rather than in
   loss curves. The overnight runs recorded 2.6 million positions, but only as the
   nine numbers, so the recorder would need to save richer positions first.

**For deck verdicts, wait until bots of different strength agree.** A verdict from a
weak bot is worthless here, and the two planner versions mostly agree but still
disagree on the top deck. The practical rule: trust a deck ranking only when a clearly
stronger bot reproduces it. After each improvement to the board score, rerun the same
round robin (about 10 minutes) and compare. If the stronger bot keeps PPO track best,
random deck 1 and random deck 4 on top, the ranking is settling. If it moves again, the
bot still isn't good enough to judge.

**What deck search would cost with this bot.** A game between two copies takes about
2.4 seconds of one core, so this Mac plays about 14,000 bot-against-bot games an hour.
Testing one candidate deck against an 8-deck field with 40 games per opponent (320
games) takes about 80 seconds: roughly 40 decks an hour, or 400 overnight. That's
enough for a population search where candidates must beat the current equilibrium mix
(the PSRO-style loop from yesterday's plan). It isn't enough for brute force over all
legal decks, so the candidates should come from the interaction finder and from
mutating good decks.

**What this is not.** It isn't meta discovery. These are 8 fixed decks, no tournament
decks are involved, and the project's gated meta benchmark is still NOT_READY.
Tournament decks should enter only later, in a separately labelled confirmation
phase.

## Things you need to decide

1. **The bot reads the true game state.** Project bots normally get only what a
   player can see (AGENTS.md). This bot reads the full state for one purpose: it
   copies it and re-deals every card it can't see from a fixed order with its own
   random numbers. A test checks that moving hidden cards around never changes
   what it does, and that test fails if the re-deal is broken on purpose. Using
   the bot in the project means approving that change in AGENTS.md. I didn't
   edit AGENTS.md.
2. **The bot assumes it knows the opponent's 60-card list,** as with an open
   decklist. That's fine for a matchup lab but differs from blind ladder play.
3. **What to do next.** Either (a) strengthen the board score first (hand-written board
   facts, then a small neural network trained on the bot's own games), rerunning the
   round robin after each step until the deck ranking stops moving; or (b) start blind
   deck search now with the final bot. I'd do (a): the ranking still moved between the
   two planner versions, and a search with today's bot would find decks that beat
   today's bot. The board-facts step is a few hours of work and can be measured the
   same day.

One piece of housekeeping: `output/experiments/active-training.json` still describes
Codex's fixed-deck run, which was stopped at 01:55 (its supervisor, process 84940, isn't
running). I left the file alone because it's a project file. Delete it when convenient,
so the next session doesn't think a training campaign is live.

## Reproducing

```sh
cd ~/Downloads/brain/lorcana-lab
python3 -m unittest planner.test_planner -v          # 5 tests, about 5 s
python3 -B -m planner.summarize_tuning planner/runs/tune-20261116 planner/runs/tune-20261116-b planner/runs/tune-20261116-c
zsh planner/runs/final-steps-20261116.sh             # learned fit, benchmark, round robins (about 50 min)
python3 -B -m planner.report_numbers                 # every number in this report, from the run files
```

Results: `runs/final-bench.json` (benchmark, every game), `runs/rr-*.json` (round
robins, every game), `runs/learned-weights-final.json` (the fit to all positions),
`runs/report-numbers.json` (everything above, computed), and each tuning run's folder
(`state.json`, `champion.json`, `positions.jsonl`, `source-at-run/`).

Seed ranges never overlap. Tuning used seeds from 10,000,000, 15,000,000 and
16,000,000 on the 32 tuning decks. The held-out benchmark used 90,000,000 and up,
and the round robins 92,000,000 and up, both on the 8 evaluation decks.

Three changes to the final step were made at 06:31–06:35, after run 3 ended and
before any held-out game: run 3 adopted nothing, so run 2's best weights are the
final bot and the planned "final vs run 2" match would have been the bot against
itself (it became "final vs run 1"); an early/late fit to all positions was added;
and the round robins went from 10 to 20 seeds per deck pairing.
