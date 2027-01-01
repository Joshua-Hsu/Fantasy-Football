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
4. **The sheet was right and unused in the playoffs.** Pat Bryant was the
   sheet's first claim three weeks running (17.9, 22.1, then week 17) and
   was never claimed; the week-16 TE and DST first choices also out-scored
   what started. Roughly 30 points in the semifinal. In July, decide
   whether sheets go out earlier (Tuesday morning local) or with a one-line
   "do this now" summary.
5. **The owner's instincts beat the model on his own players.** Evans in
   week 5, Rhamondre in week 12, the Giants DST, holding Corum all year.
   When the owner states a preference as a question, run his case first
   (already in PREFERENCES).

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
