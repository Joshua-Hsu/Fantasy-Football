# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project vision

This is a **fantasy football auction-draft toolkit**, built bottom-up on top of
a general football stats database. The end goal is to produce, for a given
scoring system and league size, **per-player auction values** (dollar values
for a budget auction draft) and **positional tiers** (groupings of players of
comparable value, for tier-based drafting).

The work is layered, and the lower layers exist before the upper ones:

1. **Stats database** (done) — normalized schema of teams/seasons/players/games
   and per-player + per-team box-score lines.
2. **Ingestion** (done) — loads real NFL data from nflverse.
3. **Fantasy scoring** (done) — `scoring.py`; Half-PPR default; offense + K + DST.
4. **Auction values from tiers** (done) — `valuation.py`. Note: the projection
   model was intentionally skipped; historical production is the value signal and
   feeds tiers → dollar values directly.

Negative plays use **Yahoo defaults**: INT thrown −1, fumble lost −2 (no QB sack
penalty; defensive sack is +1).

League settings: **Half-PPR**, roster 1 QB / 2 RB / 2 WR / 1 TE / 1 FLEX
(RB/WR/TE) / 1 K / 1 DEF / 6 bench — relevant for replacement levels when
computing auction values.

When adding features, respect this layering: scoring reads stat lines,
projections read scoring, auction values read projections.

## Commands

Setup (the ingestion layer needs the `ingest` extra — pandas + pyarrow):

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev,ingest]"
```

Database lifecycle (CLI lives in `src/fantasy_football/cli.py`):

```bash
python -m fantasy_football.cli init-db                 # create tables
python -m fantasy_football.cli load-seasons --start 2020   # load 2020..latest played
python -m fantasy_football.cli load-season --year 2024     # one season
python -m fantasy_football.cli load-teams                  # franchises only
python -m fantasy_football.cli info                        # DB path + tables
```

A full 2020-present load takes ~50s and writes ~112k stat lines. The DB defaults
to `data/fantasy_football.db` (gitignored); override with `--db PATH` or
`$FANTASY_FOOTBALL_DB`. `:memory:` is supported for ephemeral use.

Tests (pytest, configured in `pyproject.toml` with `pythonpath = ["src"]`):

```bash
pytest                                  # whole suite
pytest tests/test_ingest.py             # one file
pytest tests/test_ingest.py::test_reload_is_idempotent   # one test
```

Tests are **fully offline** — `test_ingest.py` monkeypatches the four nflverse
fetchers with small in-memory DataFrames. Never add a test that hits the
network.

## Architecture

**Schema (`models.py`).** SQLAlchemy 2.0 typed models. The grain that matters is
`PlayerGameStats` — one box-score line per (player, game) — because fantasy
scoring is computed from it. Two deliberate conventions:

- **Counting stats default to `0`, not NULL** (see the `_count()` helper), so
  aggregation and scoring never special-case missing values. Rate/bio fields
  stay nullable.
- **External identifiers are the join keys**: `players.slug` holds the nflverse
  player id (GSIS id), `teams.abbreviation` holds the nflverse team code. These
  are how ingestion de-duplicates on re-runs.

**Ingestion (`ingest/nflverse.py`).** Loaders are **idempotent**: every row is
matched to an existing record by natural key and updated in place, so
re-running a season refreshes scores/stats rather than duplicating. Key points
a future instance must know:

- **Do not use `nfl_data_py`'s functions for schedules or weekly stats.** Its
  schedule URL (`habitatring.com`) is blocked by the web sandbox's network
  policy, and its weekly-stats URL points at a stale release missing recent
  seasons. This module instead reads nflverse's GitHub files directly via pandas
  (URLs are constants at the top of the file). Only GitHub-hosted nflverse URLs
  are reachable here.
- **Weekly stats carry no game id.** Each stat row is matched to a `Game` by
  `(week, frozenset({team_id, opponent_team_id}))`. This relies on schedule and
  stats sources agreeing on team codes and postseason week numbers (19-22) —
  they do, verified across all rows.
- **`season_has_data(year)`** drives "most recent season": future/unplayed years
  exist in the schedule but 404 on the stats file, so `load_seasons` skips them
  and the range resolves to the latest *played* season automatically.
- **NaN hygiene**: source DataFrames use NaN/NaT for missing values; the
  `_count` / `_opt_*` helpers convert these before values reach the ORM.

**Coverage gap to be aware of:** weekly stats include passing, rushing,
receiving, fumbles, kicking (FG/PAT) and return *yardage*, but **not** return
touchdowns (not split by type in the source) or passer rating. Those columns sit
at their defaults pending a future play-by-play enrichment pass. Don't assume
they're populated.

**Scoring (`scoring.py`).** Offense + kicker scoring is a **linear** combination
of stat columns, so a single `_terms()` map builds both `score_stats` (Python,
one object) and `score_expression` (a SQL expression for fast `func.sum`
leaderboards) — they cannot drift. Field goals are **distance-based**, scored
from per-bucket made-FG columns (`fg_made_0_19 … fg_made_60_plus`), which keeps
kicker scoring linear/SQL-friendly. **Team DST** scoring is **non-linear**
(tiered points-allowed and yards-allowed), so it's computed per-game in Python
(`score_team_defense`, `team_defense_season_leaders`), not via SQL. The default
rules are `HALF_PPR`; presets are `standard`/`half_ppr`/`ppr`. INT/fumble
penalties are placeholders (-2) pending final league values.

**Valuation (`valuation.py`).** Builds auction dollar values from history, no
projection model. `compute_values()` returns per-position `ValueRow`s with all
three value bases (total / ppg / w3yr), a k-means `kmeans_tier`, an effective
`tier` (manual override if supplied), `vor`, and `dollars`. Pricing is VOR with
replacement levels from `LeagueConfig` (a real RB/WR/TE **flex pool** in
`_replacement_values`), scaled to the budget pool and **smoothed within tier**.
Two invariants: displayed `ppg` is clamped at 0 (negatives read as noise), and
when manual tiers reorder players away from raw production, the computed dollar
*distribution* is **reassigned along (tier, value) order** per position so a
lower tier can never out-price a higher one. Tier breaks require a gap >=
max(top-quartile of gaps, 5% of the position's spread) so near-equals never
split into singleton tiers. The packet/webapp use `effective_pool_ratings`
(export.py) to put the WHOLE pool on one tier numbering — master rating where
present, production value otherwise — so a backup missing from the master can
never out-tier his starter. `LeagueConfig.price_caps`
(default `{"QB": 30}`) encodes market behavior raw VOR misses: in a 1-QB
league nobody pays RB1 money for a QB, so prices clamp at the cap and the
excess redistributes to uncapped positions (CLI: `--price-cap POS=N`,
repeatable; `POS=0` removes). Related repair: early masters left
a synthetic near-zero rating "ladder" on unrated players; `write_tiers_csv`
treats any rating <= 0.5 (for a player with real production) as unrated and
reseeds it from value, and `build_webapp_data` ignores such seeds — without
this the tier derivation sees phantom gaps and emits singleton tiers.
**Ceiling** (added 2027-01 from the 2026 draft review): `boom_games` counts
each player's games of `BOOM_POINTS` (20)+ last season; `ValueRow.boom`
carries it, the packet, master CSV, app cards and personal packet show it as
the **`20+`** column, and `BOOM_STAR` (4)+ is bolded - among 2026-drafted
RB/WRs, 4+ such games in 2025 repeated (5-6 in 2026) while 0-3 averaged 1.1.
`LeagueConfig.star_premium` (default `STAR_PREMIUM` 0.25; CLI
`--star-premium N`, 0 = off) multiplies an RB/WR/TE's priced value by
`1 + N x boom rate`, inside `_assign_prices` after tier smoothing; the pool
is conserved and QBs are untouched (the cap handles them). It is a deliberate
tilt, not a market fit: the linear curve already priced 2026's stars at or
above what the league paid, so keep it small.
k-means is pure-Python (`kmeans_1d`) so this module needs no extra dependency.
Manual tiers (the league's real tiers, from Yahoo prices + H2H) come in via the
CLI `values --export`/`--tiers-file` CSV round-trip, keyed by entity `key`
(`p<player_id>` / `d<team_abbr>`).

**User ratings / H2H game (`ratings.py` + `web.py`).** The league's real tiers
are produced by a head-to-head comparison game: a human picks Player A vs B and
each pick updates an Elo-style **user rating** (`ratings.py`), seeded from the
computed value so picks only *refine* the order. `record_pick` logs to the
`comparisons` table and updates `user_ratings`; `next_matchup` favours
similarly-rated same-position players; `user_rating_tiers` runs k-means on the
ratings to produce `{key: tier}` that flows into `compute_values(manual_tiers=)`
(also via `values --use-user-ratings`). `web.py` is a self-contained Flask app
(optional `web` extra) launched with `python -m fantasy_football.cli serve`;
both new tables are created by `create_all`, so no DB rebuild is needed.

**Draft packet (`export.py`).** `cheatsheet` CLI writes the packet .xlsx
(optional `export` extra, openpyxl): per-position tabs in tier sections — tier
note (hand-written, from the master CSV's `tier_note` column; auto "$ range"
label otherwise) | Team | last-yr fantasy PPG | Starter | Tgt%/Rush% (RB/WR;
TE gets Tgt%) | Rec$ | Bid | backup PPG | most-likely backup | Bid (with a
**20+** column after PPG on QB/RB/WR/TE tabs) — plus a
**Team Stats** tab (HC/OC, PF, PA + PA/G, yards + yards/G, plays, Y/P,
pass/rush yards + attempts + ranks, TD split, **vacated Tgt%/Rush%** = last-yr
volume of players who left, and the QB/RB1/RB2/WR1-3/TE depth chart), a
**Top 200** box-stats tab (kickers excluded), and the live **Draft Board**
sheet whose recommended prices are Excel formulas — marking a player drafted +
the price they went for re-prices the rest for auction inflation. The board's
**PosBid** column mirrors each player's Bid cell on his position tab, and
Paid/Drafted default from it (overridable), so writing a bid on a position tab
drives the inflation math automatically. Backups come from nflverse's ESPN **depth charts**
(`depth_backups`/`depth_starters` in the ingest module; slot-aware, so LWR2
backs up LWR1), overridable via a committed `depth_overrides.csv`
(player,backup), with a same-team next-in-board heuristic as final fallback.
A committed `pool_overrides.csv` (player[,treat]) forces named players into
the app pool seeded like rookies by draft capital — for injury returnees
(e.g. Jonathan Brooks) whose missing production would otherwise exclude them;
unmatched names print a warning at build time.
Depth release files are blocked from the web sandbox (fetch fails → heuristic);
they work in GitHub Actions.

**Personal packet (in-app).** The Tier Builder also renders a printable
**personal** draft packet at `#/packet` (print → PDF), built entirely from the
browser's own ratings + tier notes — no server. The rank view (`#/rank/<pos>`)
has an editable note input per tier (stored in localStorage `S.notes`, exported/
imported via the CSV's `tier_note` column). To power it, `build-webapp` embeds
in `data.js`: per-entity `price` (master Rec$), `bkp`/`bkp_ppg` (most-likely
backup, same resolution as the packet), plus payload-level `teams` (coaching,
PF, offense totals, depth starters) and `top200` box-stats tables. The app
degrades gracefully when `data.js` predates these fields.

**Master tiers + weekly loop.** `master_tiers.<date>.csv` is the base used
everywhere. It carries a continuous **`rating`** column (the user rating from the
pick game) alongside the integer `manual_tier` (derived from the rating via
`assign_sized_tiers`) and prices. The flow is a cycle: `build-webapp
--tiers-file <master>` seeds the app's Elo from each player's `rating`
(`seed_overrides`), so play *refines the master* rather than starting from raw
value; the app's **Commit to GitHub** button POSTs each user's `rating` rows to
a serverless proxy (`infra/commit-worker/`, a Cloudflare Worker holding the
write token) that writes `picks/u-<id>.csv` — one stable file per browser, so
re-submits overwrite (one vote each) and `picks/` accumulates as a persistent
user-rankings database. (The app's **Export** button is now just a personal CSV
download, not part of the pipeline.) Two GitHub Actions close the loop:
**Rebuild Master Tiers** (`master-tiers.yml`, run manually) runs `import-tiers
--file picks/*.csv --prices-from <prev master>` which **averages the `rating`
across all pick files** (one vote each via `_merge_ratings`) and
**confidence-blends** the result onto each player's anchor (prev-master rating,
else production value): weight = `comps / (comps + 6)`, where `comps` is the
total head-to-head comparisons of that player across all pick files (the app
ships a `comps` column in commits/exports; legacy files without it get full
weight). A couple of picks nudge a player; many picks dominate
(`--confidence N` tunes it). Un-picked players carry forward, tiers re-derive,
and `docs/data.js` regenerates; it does **not** clear `picks/`, so it's
idempotent and can run repeatedly as users submit. **Archive Week** (`archive-week.yml`)
runs **weekly** (cron, Tuesdays) — it snapshots the current master + `picks/*`
into `archive/<date>/` and then **removes the pick files from `picks/`**, so each
week's rebuilds drop last week's rankings and fresh submissions accumulate from
empty (quarantined files sweep into the archive too). **Junk flagging**
(`audit.py` + `audit-picks` CLI): submissions are audited against the newest
master — unknown player keys, off-scale ratings, degenerate all-identical
files, sybil clones (same content under several ids), and an inbox volume
tripwire. The rebuild quarantines flagged files into `picks/quarantine/`
(excluded from the blend, nothing deleted) and opens a GitHub issue; the
**Picks Watchdog** workflow re-audits on every push to `picks/` and
opens/comments a `picks-audit` issue, so junk pages the maintainer instead of
waiting to be noticed. `import-tiers` falls
back to a file's integer `manual_tier` only for legacy exports with no `rating`.
**Commissioner tier pins**: the `#/admin` editor holds *literal* tiers (explicit
per-player assignments; pointer-drag via grip handle + tap-tap, split/merge
controls — no live re-derivation, so any player can go in any tier). Overwrite
ships the whole edited position as `key,rating,tier`; the rebuild applies a
FRESH overwrite literally (after the gap derivation), redistributes ratings to
fit (tight in-tier, big boundary gaps), and writes pins to the master's
`tier_pin` column. On LATER rebuilds those carried pins act as **bands** on the
previous geometry: every player re-slots by where his blended rating falls
between the anchor boundaries, so the crowd CAN move players across admin
tiers — but only with fresh picks, because of the **base gate**: `build-webapp`
stamps data.js with `FF_DATA.base` (a content hash of the master via
`_master_base`), commits echo it as a `base` column, and `import-tiers` blends
ONLY pick files whose base matches the master being rebuilt. Stale/unstamped
files are skipped (their signal already lives in the carried ratings). Pins
persist until the admin "Release to crowd" button sends empty `key,,` rows for
the position. `build-webapp` embeds each entity's final tier (pins applied) so
the admin board reopens exactly as the master stands.

**Schema-change note:** `init-db` uses `create_all`, which does **not** alter
existing tables. When you add columns (as the scoring work did to
`PlayerGameStats` FG buckets and `TeamGameStats` defensive fields), an existing
`data/*.db` must be deleted and reloaded — fine, since the DB is gitignored and
fully reproducible via the loaders in ~50s.

**`db.py`** centralizes engine/session creation and enables SQLite foreign-key
enforcement (`PRAGMA foreign_keys = ON`) per connection — FKs are off by default
in SQLite, so anything bypassing this helper loses referential integrity.

## In-season decision discipline

**Off-season (since 2027-01-01):** the 2026 season is closed. The Tuesday
Routine and the scheduled Actions (`dvp.yml`, `season-tiers.yml`,
`archive-week.yml`, `yahoo-values.yml`) are disabled. Read
**`SEASON_REVIEW_2026.md`** first: it has the graded results, the open
engineering items and the July restart checklist.

**Read `PREFERENCES.md` first** - before `PLAYBOOK.md`, for any roster
recommendation. It holds the owner's standing calls (roster holds, waiver
rules, lineup rules, reporting preferences, things rejected), one bullet each
with the date stated and the `decisions.csv` row it came from. Update it
whenever the owner states a standing rule; a reversal is appended with its
date and the earlier bullet marked `superseded <date>`, never deleted. A
recommendation that goes against a bullet is labeled OVERRIDE.

**Read `PLAYBOOK.md` before any roster recommendation** - it is the
checklist (usage from the DB via `cli usage`, board grade, one-game rule,
league format, log it) plus the graded misses that produced it.

**State files** (`roster.csv`, `decisions.csv`, `injuries.csv`,
`defense_profiles.csv`): schemas, rules and examples live in **`STATE.md`**;
`cli check-state` validates them (also a test, and a step in `dvp.yml`
before the build). Change the roster ONLY with `cli roster add|drop|move`
(resolves names against the DB, logs a `who=user` row); write log rows with
`cli log add` / `cli log grade` instead of hand-editing CSV.

`decisions.csv` is the pre-registered decision log, rendered at `#/log` by the
`dvp` build. Rules that came out of a graded miss (wk2 2026: dropping the
board's best TE matchup for a one-game "role"): (1) every add/drop/start/sit
recommendation quotes the matchup board's grade for EVERY candidate first;
a recommendation that disagrees with the board is labeled OVERRIDE with one
structural reason, else the board wins; (2) one game is not a role - usage
claims need two games or a structural cause; (3) when new evidence lands
after a recommendation, restate the decision from zero and say if it
reverses the earlier call; (4) log the call before the games, grade it
after. `#/dvp` (matchups, My Team sheet, model Proj), `#/vegas` (implied
totals graded vs actuals) and `#/log` all read the `docs/dvp.js` sidecar,
refreshed by the `dvp.yml` Action (Tue 12:00 UTC for box scores, Wed 06:00
UTC for the lagging snap counts, before Wednesday waivers).

**Lineup command** (`cli lineup [--roster roster.csv] [--dvp docs/dvp.js]
[--json] [--week N]`, logic in `lineup.py`): the weekly start/sit answer
from `roster.csv` + the committed `docs/dvp.js` + the DB, no network. It is
a Python port of the app's `modelProj` (keep the two in lockstep; a test
pins a hand-computed case), with `ppg` = season PPG blended 50/50 with
last-3 PPG (`RECENT_FORM_WEIGHT`) from 3 games; usage counts only games
before the sidecar's week. **Personnel adjustments** (wk12 2026 Rhamondre
miss): opposing core defenders flagged out/back move the projection
(`DEF_FLAG_STEP`, capped; also in the app's `modelProj`), and an RB whose
backfield mate (`MATE_MIN_OPP`+ opp/g) is Out/Doubtful on the official
report gets a volume bump (`MATE_OUT_PER_OPP`, capped; Python only). The
raw number and each adjustment print beside the projection (`proj_raw`,
`adj` in `--json`). Prints a table per slot (top-3 alternatives),
the unavailable list (OUT/DOUBTFUL/IR/bye) and questionable starters with
the next man up; unmatched roster names fail loudly. Start every lineup
answer from it.

**Weekly skills** (`.claude/skills/<name>/SKILL.md`; any fresh session can
run them end to end): **`/lineup`** (run `cli lineup`, sweep the roster's
injuries, state the lineup slot by slot with PREFERENCES applied, log the
`FINAL week-N lineup` row), **`/waivers`** (the owner's wire -> usage, this
week's spot and the rest-of-season schedule per player, season-long
ranking, field-priced bids, a named drop per claim; log the sheet and the
owner's queue) and **`/sweep`** (the Tuesday procedure: grade pending
decisions, injury sweep, profile-shift rows, waiver sheet + tentative
lineup). All three share one setup block (fresh branch from main, DB check
and rebuild, read `PREFERENCES.md` -> `PLAYBOOK.md` -> `roster.csv` and
read the roster back, rebuild `docs/dvp.js`) and one ship block (append-only
CSV rows via `csv.writer(..., lineterminator="\n")`, cache-buster bump,
`pytest`, PR, squash-merge, verify on main), plus a Known-traps list. The
Tuesday Routine below is a **backstop that runs `/sweep`**; change the
procedure in the skill, not in the Routine prompt.

**Injury sweep** (`injuries.csv`, rendered on its own page `#/injuries`
(the official report joined to the sheet; `buildInjuries` in app.js) and as
an OUT/EXEMPT chip on My Team rows; read by `read_injuries`, `dvp
--injuries`; rows older than `INJURY_MAX_AGE_DAYS` (21) age off the page
unless the status is IR/exempt/season/PUP, so the sheet can only grow while
the page stays current). Columns per `STATE.md`: the timeline, who absorbs
the work (one beneficiary vs a split) and the scheme read (what the offense's philosophy
does with the absence). Newest row per player wins, so append rather than
edit. Two layers: the **official report** is tokenless - nflverse
republishes the league's practice reports and Friday designations as
`injuries_{year}.csv` (`INJURIES_URL`, GitHub-hosted, reachable everywhere);
`fetch_injuries` + `official_injuries` put the coming week's Out / Doubtful /
Questionable / DNP rows in the payload (`FF_DVP.official`), the page joins
them to the analysis sheet by name, the My Team chip prefers the official
designation, and `official_flags` raises a pre-game "▼ X out (report)"
flag for a core defender (>=60% snaps) listed Out/Doubtful - so Bosa ruled
out on Friday shows on Arizona's row before kickoff instead of after the
snap file lands. `dvp.yml` runs it Tue/Wed/Sat/Sun. The **analysis layer**
(timeline, who absorbs the work, scheme) needs judgment: a Tuesday
14:00 UTC Routine fires into the MAIN session (`roster.csv` holds the
user's current roster + slots - keep it current after every waiver move
with `cli roster`),
grades last week's decisions, sweeps with WebSearch (WebFetch to news
sites is egress-blocked), appends rows, ships via PR, and writes the
waiver sheet; that path costs tokens, the official layer does not. A
fresh-session variant was tried (2026-09-29) and retired: it ran, cost
about the same, and could not push - fresh Routine sessions carry no
GitHub credentials or connectors. The Friday designations run was retired
once the official layer covered it. Defensive players matter too: a
star edge/safety out or back is what moves the flags and the scheme notes.

**Defense profiles** (`defense_profiles` in `matchups.py`, page
`#/defenses`, payload `FF_DVP.profiles`): the measured, week-over-week
read of every defense from the box scores - points allowed to each
position by week, season rank, last-3-games rank and the trend between
them, plus the per-game defensive line (pts/yds/sacks/INT). It exists
because the weekly scouting notes describe one game each and their
scheme percentages swing (or are invented) week to week; the profile is
what a recommendation quotes, the note is color (PLAYBOOK 2a).

**Measured defense layer** (`defense_measured.py`, spec
`specs/defense-profiles.md`; replaced the Gemini scouting loop, retired
2026-10-26 for inventing package percentages and misplacing players -
code frozen on the `gemini-scout` branch, `scout.yml` manual-only, notes
archived at `archive/defense_notes_auto_2026_wk3-6.csv`). No model: every
number comes from nflverse release files - formation per play from the
**participation** file (`defense_personnel` -> `4-2-5 nickel`; 5+ DB =
coverage defense), blitz (5+ rushers on dropbacks) / avg rushers / box
count from **FTN charting** joined to pbp on game+play id, key defenders
from **snap counts** (>= 50%) with **contracts** (`$` = apy >= $15M,
`R1` = first-rounder within 4 seasons or a top-10 pick) as the star
tie-break, `OUT` from the official report. Two outputs: (1)
`cli dvp` puts `FF_DVP.scheme[TEAM] = {d, t, m, shift}` in dvp.js - `t`
is the newest `defense_profiles.csv` row (schema in `STATE.md`; appended,
newest wins), `m` the season block with `last3` and `key`; (2)
`cli defense-notes-measured` (dvp.yml's Wednesday 06:00 run, `--force`,
before the build) appends one `WkN measured:` row per defense to
`defense_notes.csv` for the latest fully charted week (idempotent;
`--force` replaces that week's row). **`src` fallback:** the season's
participation file publishes late (2026 is 404 as of 2026-10-26) - until
it lands every block is `src: "ftn-only"`, formation/5+ DB fields are
`n/a`, and the note writes the FTN 7+ box / light-box split instead,
still with blitz, rushers and key players; it switches to
`participation` by itself once the file appears. **Shift flag:** measured
against the CURRENT PROFILE - the baseline is the block over the games
played before the team's newest `defense_profiles.csv` row's date; a
run of 2+ consecutive games since then (ending with the latest) all 15+
points off it the same way (5+ DB or blitz; 7+ box when ftn-only) or on
a different base formation -> a `▲ profile shift` chip on the page and a
line in the Actions job summary. Nothing rewrites the profile text: the
Tuesday Routine appends a `defense_profiles.csv` row for flagged teams,
which moves the baseline forward and clears the flag. (Seeds are dated
2026-10-26, so the first flags can appear after wk8-9.) `scout.py` and its CLI
commands still exist (frozen); the hand-paste path in the
`defense-notes` skill is a manual override (newest wins).

**App pages.** Home = the pick game + in-season buttons (Matchups,
Injuries, Vegas, Log, Roster cost); `#/defenses` cards stack three
drop-downs: **defensive profile** (measured block + key defenders +
profile text, shift chip), **by week**, **weekly observation**; and a
**Pre-season tools** page
(`#/preseason`: draft packet, tiers CSV export/import, build stamp). Page
leads are one or two sentences; legends live in a `.foot` paragraph at the
bottom of the page - keep new pages to that shape.

**Season tiers refresh** (`season-tiers.yml`, Tuesday 15:00 UTC, guarded
by `cli season-tiers-due --every 3`): every three completed weeks the
master is rebuilt from THIS season's production (`values --year <yr>
--basis ppg --export`, k-means per position) and `build-webapp` re-seeds
the pick game from it, so the tier game sorts and clusters by season
performance. It replaces the crowd's carried ratings; `force=true` on the
manual trigger skips the 3-week guard.

## Data sources

All from nflverse's GitHub-published files (no scraping): teams from
`nflfastR-data`, schedules/results from `nfldata`, weekly stats from the
`stats_player` release, rosters from the `rosters` release. See the URL
constants in `ingest/nflverse.py`.

**Yahoo market values** (`yahoo.py` + `pull-yahoo` CLI + `yahoo-values.yml`
weekly Action): snapshots Yahoo's salary-cap draft values (projected auction
value + current average cost) into `yahoo/values.<date>.csv` for trend
analysis, ALWAYS saving raw payloads under `yahoo/raw/<date>/` so a schema
change never loses a week (re-parse later). Primary source is the **Fantasy
Sports API** (OAuth; repo secrets `YAHOO_CLIENT_ID`/`_SECRET`/`_REFRESH_TOKEN`;
the public web page locks the value columns behind Fantasy Plus — verified via
lock-icon upsells in the 2026-07-14 snapshots). Fallback: headless-Chromium
render of the public page (free columns only). Runs only in Actions — the web
sandbox's network policy blocks yahoo.com (`pull-yahoo` degrades to a clean
error there). Rows join to master keys by player name. All auction
dollars in the toolkit are **whole dollars** (bids can't include cents):
`compute_values` rounds at the end, and every surface (master `price` column,
data.js `price`, packet, board) shows integers.
