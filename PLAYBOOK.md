# In-season decision playbook

Read this before recommending ANY roster move (add, drop, start, sit,
trade target, FAAB bid). It exists because of graded misses, listed at the
bottom. The rules are mechanical on purpose: the failures were not bad
luck, they were skipped steps.

## The pre-recommendation checklist (all five, every time)

0. **Read `PREFERENCES.md`.** The owner's standing calls (holds, waiver
   rules, lineup rules, rejections) come before the checklist. A
   recommendation against one of them is labeled **OVERRIDE**, like a call
   against the board. When the owner states a new standing rule, add it there.
1. **Current-season usage for every candidate, from the database.**
   `python -m fantasy_football.cli usage --player "<name>"` prints the
   week-by-week targets/carries/yards/points for this season next to last
   season's averages. Last-season PPG is NOT a role. A player with 2
   targets in a game is not a "starter with upside" until the usage says so.
   *(Loveland: 2 targets, 0 catches, 0.0 in wk1 - in the DB when he was
   recommended. Ferguson: 2 targets in wk1 - in the DB when he was bid on.)*
2. **The matchup board's grade for every candidate.** `#/dvp` My Team
   Proj, or the defense's rank/badges/notes for the opponent. Quote it.
   If the recommendation disagrees with the board, write **OVERRIDE** and
   exactly one structural reason (injury, depth chart, scheme note). No
   structural reason = the board wins.
   For start/sit, the board grade comes from `python -m fantasy_football.cli lineup`
   (same model as `#/dvp` Proj, plus last-3 form and the injury report) - quote its rows.
2a. **Grade the defense from its profile, not the week's note.** `#/defenses`
   (`FF_DVP.profiles`) carries the measured read: season rank, last-3-games
   rank, the trend between them, points allowed by week, and the snap-count
   package identity. Quote those. The weekly scouting note describes ONE
   game in prose that is only box-score-checked - its percentages (nickel
   rate, pressure rate) swing from week to week because they are one
   game's numbers, or invented. A note is color, never the grade. *(User
   call, wk7 2026: "the analysis seems to differ week to week for every
   defense.")* The defensive-profile drop-down's **measured block**
   (`FF_DVP.scheme[TEAM].m`: base/2nd formation, 5+ DB, blitz, rushers,
   7+ box, key defenders) is what a matchup recommendation quotes; when it
   disagrees with the profile's seed text, the measured block wins.
2b. **An average is not a ceiling.** Quote the weekly distribution
   (`cli usage` prints the best games), never describe a player's mean as
   his cap. *(Schultz: called a "hard ~8-point ceiling"; 8.0 was his
   average - he had four 12+ games in 2025 and scored 20 the next week.)*
2c. **The agreement rule applies to prose, not just row colors.** When
   this season's rank and last season's disagree hard, say "no verdict",
   do not pick the side that makes the better story. *(CIN 5th vs TE in
   wk1, 32nd in 2025 - "trust the week-1 number" was a coin flip dressed
   up as analysis.)* **From week 6 this rule retires**: six games is a
   sample, so the current-season rank decides and last season is quoted
   only as a tiebreaker (the app colors rows on the current rank alone
   from week 6 and weights it 90% in the model). Quote the current rank
   first in every grade. *(User call, wk7 2026.)*
2d. **A flag on the row is a reason, not decoration.** When `cli lineup`
   prints opposing core defenders out (▼) on a player's row, or his
   backfield mate is Out/Doubtful on the official report, that is the
   structural reason - the command now folds both into the projection
   and prints the raw number beside it, so quote the adjusted one. A
   questionable starter whose only backfield mate is ruled out is a
   VOLUME play if he is active, not a committee. And a 1-3 matchup grade
   for the alternative is a reason not to start that alternative. The
   mate bump reads the official report first and `injuries.csv` second, so
   the injury sweep files a row for the MATE (`status` starting "out"),
   not a mention inside the starter's row. *(Wk12
   2026: Rhamondre's row carried three Chargers starters out and
   Henderson out; projected 8.3 raw, benched for Evans at SEA 1/3;
   Rhamondre 40.0, Evans 4.9.)*
3. **One game is not a role.** A usage claim needs two games or a
   structural cause. This applies symmetrically: one bad game does not kill
   a role either. *(Gesicki's 7 targets were one game, in a defined funnel;
   the note said so; the recommendation ignored the note.)*
4. **League format.** 12 teams, 15-man rosters, $100 FAAB. Replacement
   level is high and bench spots are scarce: for streaming positions (TE,
   K, DST) either pay for a clear starter or stream purely by the matchup
   board at $0-1. Never bid $3+ on a narrative.
4b. **FAAB is for scarcity, and QB is not scarce.** In a 12-team 1-QB
   league the wire has 15-point QBs every week (wk3 2026: eight of them);
   the draft's whole QB arbitrage rested on that. Stream the board's green
   QB for $0-1; never bid double digits on a QB or K or DST. Save the budget
   for the one thing that is genuinely scarce and injury-driven: a starting
   RB. *(A $22 bid on Bryce Young off two games was drafted and withdrawn
   after the user called it - correctly - poor process.)*
4b2. **A bid is a price for beating the field, not a grade of the player.**
   Low rostered %, nobody naming him on the waiver columns, no team in
   the league with a need at his spot = $1. Go higher only for a second
   bidder you can point to; then price the job, not the hope. *(wk9 2026:
   Emmett Johnson at $3 with no other bid - $2 wasted; Washington lost by $1.)*
4c. **Check the injury sheet for every candidate and his backup.**
   The Injuries table on `#/dvp` is the league's official report (status,
   injury, practice participation - tokenless, refreshed Tue/Wed/Sat/Sun by
   the Action) joined to `injuries.csv`, the analysis sheet the scheduled
   sweep fills (Tuesday waiver prep, Friday designations); My Team rows carry
   the official designation as a chip, and a core defender ruled Out shows
   as "▼ out (report)" on his defense's row before the game. A candidate's value is his
   role *given* who is hurt around him: who absorbs the work, whether it
   is one beneficiary or a split, and what the offense's scheme does with
   it. Quote the sheet's timeline; if the sheet is silent, run the sweep
   (WebSearch - WebFetch is egress-blocked here) before recommending.
   Never treat "no timeline" as "back next week".
4d. **Waivers are season-long first, this week second.** For RB/WR adds,
   rank candidates by role durability (who has to get hurt or return for
   the role to change) and the rest-of-season schedule (opponent rank vs
   position for every remaining week, playoffs wk15-16 included, byes
   counted), THEN by this Sunday's spot. A red spot this week is a reason
   to bench a claim, not to skip it. Only TE/K/DST are streamed by the
   week. *(wk7 2026: Keenan Allen was passed on for a red week-7 spot
   while carrying the softest ROS WR schedule on the wire; the user
   called it.)*
5. **Log it before the games.** Add the row to `decisions.csv` with the
   board grade and rationale, then grade it after. Unlogged calls don't
   count; overrides are tracked separately on `#/log`.

## What counts as a gradable call

A logged decision is only eligible for **hit/miss** if it was complete
enough to be wrong: the player to add, the player to drop, the bid amount,
or the lineup slot. "Don't chase him" with no drop named is not a call - it
is logged as **neutral** and never counts toward the hit rate. *(The
Mahomes "pass" was first graded a hit; it was regraded neutral because no
drop or bid was ever specified, so it could never have missed.)*

## When new evidence arrives after a recommendation

Restate the decision from zero. Say plainly if it reverses the earlier
call. There is no consistency premium - defending a Tuesday call against a
Wednesday board is how the Ferguson TD was given away.

## Things that were assumed and were wrong

- Player teams change. Read `team` from `data.js` / the DB, never memory
  (Mike Evans is SF; Etienne is NO; DJ Moore is BUF).
- Roster status codes: commissioner-exempt is `EXE` and stays active.
- **No stat line is not DNP.** nflverse omits players with all-zero lines;
  a TE with 0 targets who played every snap has no row. Check snap counts
  or the roster status before calling anyone inactive (Gesicki, wk2).
- The snap-count file lags box scores by ~a day; a team missing from the
  latest week is "not reported", never "everyone out" (Rams, wk2).
- The web IS reachable from the harness (WebSearch/WebFetch run outside the
  container's network policy). Test a tool before declaring it unavailable.
- In-season, "latest season" is a one-week sample; builds pin to the last
  completed season (`_latest_completed_year`).

## Graded misses this list is built from

| Date | Call | What was skipped | Cost |
|---|---|---|---|
| 2026-08-26 | Claim Ferguson $2 | Step 1 (usage): wk10+ fade was in the data; user flagged it | $2, a roster churn |
| 2026-09-16 | Drop Ferguson for Gesicki $4 | Steps 2+3: board had Ferguson vWAS as the best TE matchup; 7 targets was one game in a funnel | $4 and a TD in a must-win week |
| 2026-09-15 | Loveland named a trade target | Step 1 (usage): 2 tgt / 0 rec / 0.0 in wk1, in the DB | credibility; 0-point weeks 1-2 |
| 2026-09-16 | Talked out of queuing Schultz vCIN ("floor only", "bad spot") | Steps 2b+2c: average called a ceiling; sided with a 1-week rank against a 32nd '25 rank | Schultz 20, Gesicki 0 |
| 2026-10-10 | Evans @SEA "not a play" over Higgins @MIA at FLEX (user wanted Evans) | Step 1 context: Higgins' 16 targets came with Chase out, Chase was back; step 4c: Friday report had Evans with no designation, prose still said "limited Wed" | Higgins 3.2, Evans 20+; ~17 points |
| 2026-11-25 | Benched Rhamondre (user had him at FLEX) for Evans vSEA | Step 2d: three LAC core defenders out + Henderson out were on his row; read "Henderson out" as a committee instead of volume; started the board's 1/3 WR spot anyway | Rhamondre 40.0, Evans 4.9; 35 points |
