# 2026 season review

Written 2027-01-01, after the week-16 semifinal loss. Read this first when
the project restarts in July 2027, before `PREFERENCES.md` and
`PLAYBOOK.md`.

## Result

- Regular season: 7-6 through week 13, sixth seed of six playoff teams
  (12-team league).
- Quarterfinal (week 15): won, 134.5 points, over the three seed.
- Semifinal (week 16): lost to the one seed, 69.3 to about 87. Six of nine
  starters finished under projection; no combination of the roster would
  have won (owner's read, and the bench confirms it: the best swap was
  worth 5 points).
- Finish: top four.

## The decision log, graded

198 rows in `decisions.csv` from 2026-08-24 to 2026-12-29. Every row is
graded; none are pending.

| Who | Hits | Misses | Neutral | Hit rate |
|---|---|---|---|---|
| Claude | 32 | 28 | 47 | 53% |
| Owner | 13 | 5 | 73 | 72% |

| Slice of Claude's calls | Hits | Misses | Hit rate |
|---|---|---|---|
| Weeks 0-9 (one long chat session, no harness) | 18 | 23 | 44% |
| Weeks 10-16 (`cli lineup`, skills, PREFERENCES) | 14 | 5 | 74% |
| Calls that followed the board | 23 | 16 | 59% |
| Calls labeled OVERRIDE | 9 | 12 | 43% |
| Waiver calls (both authors) | 23 | 9 | 72% |
| Lineup calls (both authors) | 16 | 19 | 46% |

## What the numbers say

1. **The harness worked.** The hit rate went from 44% to 74% once the
   lineup command, the three skills and `PREFERENCES.md` existed (week 10).
   Keep that structure; do not go back to answering from chat memory.
2. **Overrides lost money.** The board beat Claude's overrides 59% to 43%.
   The override rule (one structural reason) was right; too many overrides
   were matchup stories. Next season an override needs a health, depth-chart
   or measured-scheme fact, and "softer matchup" alone is not one.
3. **Waivers were the strength, lineups the weakness.** Waiver sheets hit
   72%. Lineup calls were a coin flip. The lineup misses cluster in three
   patterns, below.
4. **The playoff sheets named the right players, but they were not
   gettable.** Pat Bryant was the sheet's first claim three weeks running
   (17.9, 22.1) and was never available: another manager spent his
   remaining budget on him to stay out of the losers' bracket (owner,
   2027-01-01). The sheets were written without the owner's wire and said
   'if available'; a sheet is only worth grading against players who were
   actually on the wire. Ask for the wire screenshot before writing one.
5. **The owner's instincts beat the model on his own players.** Evans in
   week 5, Rhamondre in week 12, the Giants DST, holding Corum all year.
   When the owner states a preference as a question, run his case first
   (already in PREFERENCES).

## Draft lessons (from `league/draft_results.2026.csv` joined to 2026 production)

The owner's read: depth made the season easy (few forced pickups) but
capped the ceiling - no Gibbs or Smith-Njigba who wins a week by himself.
The numbers agree.

| Team | Top pick | Top-2 spend | $1-3 players | 20+ point games from drafted players |
|---|---|---|---|---|
| Ja'mon Ra (one seed, beat us) | Gibbs $74 | $137 | 8 | 36 |
| Lord Pretty Flacco Jodye (two seed) | Jeanty $60 | $118 | 9 | 34 |
| **Us (POST2B)** | Hampton $48 | **$74, lowest in the league** | **2, fewest** | 20 |

Returns by price for drafted RB/WR, weeks 1-16:

| Price | Players | Avg points | Avg 20+ games | Points per $ |
|---|---|---|---|---|
| $40+ | 20 | 203 | 4.0 | 3.5 |
| $25-39 | 17 | 148 | 1.9 | 5.0 |
| $15-24 | 11 | 146 | 1.6 | 7.8 |
| $8-14 | 13 | 126 | 1.2 | 11.9 |
| $4-7 | 12 | 125 | 1.2 | 23.0 |
| $1-3 | 47 | 80 | 0.4 | 62.7 |

1. **The middle is the dead zone.** A $25-39 player scored what a $15-24
   player scored, and only about 20 points more than a $4-14 player, at
   three to five times the price. Week-winning games (20+) live almost
   only in the $40+ tier: 4.0 a season against under 2 everywhere else.
   We put $61 into that middle (Rice $26, Jacobs $22, Adams $13) and got
   two 20-point games from it.
2. **Buy two stars, fill with $1-7.** Both top seeds spent $118-137 on two
   players and carried eight or nine $1-3 players. Gibbs (11 games of 20+)
   and Smith-Njigba (10) were on the same roster. The wire replaces depth:
   the best undrafted backs and receivers (Braelon Allen 162, Coleman 150,
   E. Johnson 137, Bryant 133) matched the $4-14 tier. It does not replace
   stars.
3. **Our one expensive pick missed.** Hampton at $48 finished RB23 with no
   20-point game. Structure matters less than hitting the top pick: spend
   the big money on players with a proven ceiling, not a projected role.
4. **Our cheap picks were the good ones.** Corum $7 (RB14), Jameson $11
   (WR11), Rhamondre $11 (RB17), Higgins $19 (WR10), Maye $6. The tier
   process finds value at $5-20; keep it for that part of the draft.
5. **No paying for QB is confirmed.** Burrow $6, Purdy $1, Young $1, Goff
   $3, Prescott $6 each had six to eight 20-point games. One QB at $1-6.
6. **Draft a $1-3 tight end.** We drafted none and streamed the slot all
   year at under 5 points a game. Likely $2, Kittle $3, Kelce $1 and
   Fannin $3 all returned 150-190 points.
7. **$1 each on kicker and defense, and spend the whole budget.** We paid
   $11 for the Rams DST and Aubrey and left $7 unspent. That $16 is the
   difference between a $48 top pick and a $64 one.

**Plan for the 2027 draft:** two players at $55-75 with a history of
20-point games (at least one RB), nothing between $20 and $40 unless it is
a clear tier discount, five or six targets at $5-15 from the tier sheet,
then $1-3 fills including a TE, one QB, K and DST at $1, $0 left over.

## The three lineup failure patterns

- **QB streaming over the incumbent** (weeks 3-4): Lock, Brissett, Stroud
  and Nix were each recommended over Maye and each lost. A streamer needs
  to beat the starter on season production, not on one matchup.
- **Reading a teammate's absence backwards** (week 12, Rhamondre 40.0 on
  the bench, 29 points): fixed in code (personnel adjustments) and in
  PLAYBOOK 2d.
- **Stale role in the model** (weeks 13-14 Emmett Johnson after Walker
  returned; week 17 Evans after an inactive week): the last-3 blend does
  not know a role ended. Still open, see below.

## Open engineering items for July

1. **Starter alert.** A step in the Saturday/Sunday `dvp.yml` runs that
   joins the official report to `roster.csv` starters and opens a GitHub
   issue. Proposed 2026-11-30 after the Higgins inactive, never built.
2. **"Mate back" and "inactive last week" adjustments** in `lineup.py`:
   the mirror of the mate-out bump, and a flag when a player has no stat
   line in the most recent week.
3. **Limited practices are invisible.** `official_injuries` keeps only
   Out / Doubtful / Questionable / DNP. Carry LP so a limited starter shows
   on the lineup row.
4. **Roster drift.** The file lagged Yahoo several times. Ask for a roster
   screenshot at the start of every lineup or waiver answer.
5. **Participation file.** The 2026 file never published, so every defense
   profile stayed `ftn-only`. Check whether it exists before the 2027
   season and backfill if so.
6. **TE and DST.** Both slots were streamed by the week and both were
   below replacement in the playoffs. Worth a draft-day rule for 2027.
7. **Ceiling in the valuation - built 2027-01-01.** The packet, master CSV
   and app now carry a `20+` column (games of 20+ points last season, 4+
   bolded) and prices take a small star premium (`--star-premium`, default
   0.25). Correction to the draft lessons above: the back-test showed the
   linear prices did NOT under-rate stars. The pre-draft board had Gibbs at
   $94 (paid $74), McCaffrey $80 (paid $66) and Hampton at $28 (we paid
   $48), Rice $14 (we paid $26). The packet said to buy the stars and not
   the middle; the draft went the other way. The 2027 rule is to bid to
   Rec$ on the top tier and stop at Rec$ in the middle.

## Off-season state (what is switched off)

Turned off 2027-01-01 at the owner's request:

- Tuesday sweep Routine `trig_0134KxzzBqQ2q45Sc3dff7U2`: disabled (not
  deleted; run history kept).
- GitHub Actions disabled through the API (state `disabled_manually`):
  `dvp.yml` (Defense vs Position), `season-tiers.yml`, `archive-week.yml`,
  `yahoo-values.yml`.
- Left on, because they only run by hand or on a push: `master-tiers.yml`,
  `picks-watchdog.yml`, `draft-board.yml`, `scout.yml`.

## Restart checklist for July 2027

1. Re-enable the pre-season pieces first: `archive-week.yml` and
   `yahoo-values.yml` (Yahoo draft values start moving in July).
   ```bash
   gh api -X PUT repos/Joshua-Hsu/Fantasy-Football/actions/workflows/archive-week.yml/enable
   gh api -X PUT repos/Joshua-Hsu/Fantasy-Football/actions/workflows/yahoo-values.yml/enable
   ```
2. Rebuild the database with 2026 as the baseline year, then a new master
   tiers file from 2026 production (`values --year 2026 --basis ppg
   --export`) and `build-webapp` to re-seed the pick game.
3. Update league settings in `CLAUDE.md` if the league changed (roster
   slots, scoring, FAAB, playoff size: six teams, top two get a bye,
   fixed bracket).
4. Clear the in-season state for the new year: archive `roster.csv`,
   `decisions.csv`, `injuries.csv`, `defense_notes.csv` under
   `archive/2026/` and start fresh files with the headers from `STATE.md`.
   `defense_profiles.csv` needs new seed rows dated at the start of the
   season.
5. Review `PREFERENCES.md` with the owner: player-specific holds (Corum,
   Hampton, Okonkwo) expire with the season; the rules (no paying for QB,
   season-long first, seeding does not matter, one week at a time in the
   playoffs) carry over.
6. Before week 1: re-enable `dvp.yml` and `season-tiers.yml`, re-enable the
   Tuesday Routine, and build items 1-3 from the engineering list.
