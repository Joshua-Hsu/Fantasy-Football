"""Tests for the Excel draft-board export."""

from __future__ import annotations

import datetime as dt

import pytest

from fantasy_football.db import create_db_engine, get_sessionmaker, init_db
from fantasy_football.export import build_board, write_cheatsheet
from fantasy_football.models import Game, Player, PlayerGameStats, Season, Team
from fantasy_football.valuation import LeagueConfig


@pytest.fixture()
def session():
    engine = create_db_engine(":memory:")
    init_db(engine)
    with get_sessionmaker(engine)() as s:
        yield s


def _seed(session):
    gb = Team(abbreviation="GB", name="Packers")
    chi = Team(abbreviation="CHI", name="Bears")
    session.add_all([gb, chi, Season(year=2025)])
    session.flush()
    game = Game(season_year=2025, week=1, season_type="regular",
                game_date=dt.date(2025, 9, 7),
                home_team_id=gb.id, away_team_id=chi.id, home_score=20, away_score=10)
    session.add(game)
    session.flush()
    for i, yds in enumerate([150, 120, 90, 60, 40, 20]):
        p = Player(full_name=f"RB{i}", position="RB", slug=f"rb{i}")
        session.add(p)
        session.flush()
        session.add(PlayerGameStats(player_id=p.id, game_id=game.id, team_id=gb.id,
                                    rush_yards=yds, rush_attempts=yds // 10))
    k = Player(full_name="K0", position="K", slug="k0")
    session.add(k)
    session.flush()
    session.add(PlayerGameStats(player_id=k.id, game_id=game.id, team_id=gb.id,
                                fg_made_40_49=3, extra_points_made=2))
    session.commit()


def test_build_board_ranks_within_position_and_tier(session):
    _seed(session)
    board = build_board(session, year=2025, config=LeagueConfig(teams=1))
    rbs = board["RB"]
    assert [r.pos_rank for r in rbs] == list(range(1, len(rbs) + 1))
    # Tier ranks restart at 1 within each tier.
    first_in_tier = [r for r in rbs if r.tier_rank == 1]
    assert {r.tier for r in first_in_tier} == set(r.tier for r in rbs)
    assert rbs[0].name == "RB0"  # best RB on top


def test_write_cheatsheet_has_draft_board_and_live_formulas(session, tmp_path):
    _seed(session)
    out = tmp_path / "board.xlsx"
    write_cheatsheet(session, str(out), year=2025, config=LeagueConfig(teams=1))

    from openpyxl import load_workbook

    wb = load_workbook(out)
    assert wb.sheetnames[0] == "Draft Board"   # live sheet first
    assert "RB" in wb.sheetnames               # static position sheet present

    ws = wb["Draft Board"]
    assert [c.value for c in ws[1][:7]] == ["Pos", "Tier", "Player", "Base$", "Rec$", "Drafted", "Paid"]
    # Rec$ (column E) is a live formula reacting to Drafted/Paid.
    assert str(ws["E2"].value).startswith("=IF(F2")
    # Control block (column S / index 19) carries the remaining-pool math.
    labels = [ws.cell(row=r, column=19).value for r in range(1, 8)]
    assert "Remaining pool" in labels and "Remaining weight" in labels


def test_csv_readers_reject_malicious_input(tmp_path):
    from fantasy_football.cli import _read_fixed_prices, _read_manual_tiers

    p = tmp_path / "evil.csv"
    p.write_text(
        "key,manual_tier,price\n"
        "=cmd|' /C calc'!A1,1,5\n"   # formula key -> rejected
        "p100,99,5\n"               # tier clamped to 30
        "p101,notanint,5\n"         # bad tier -> skipped
        "d ABC,1,5\n"               # space in key -> rejected
        "p102,2,=HYPERLINK(1)\n"    # bad price -> skipped
    )
    tiers = _read_manual_tiers(str(p))
    prices = _read_fixed_prices(str(p))
    assert all(k.startswith(("p", "d")) and "=" not in k and " " not in k for k in tiers)
    assert tiers["p100"] == 30            # clamped
    assert "p101" not in tiers            # bad tier skipped
    assert tiers["p102"] == 2
    assert "p102" not in prices           # bad price skipped


def test_merge_ratings_averages_across_files(tmp_path):
    from fantasy_football.cli import _merge_ratings

    a = tmp_path / "a.csv"
    a.write_text("key,rating\nprb0,100\nprb1,50\n")
    b = tmp_path / "b.csv"
    b.write_text("key,rating\nprb0,200\n")  # prb1 absent here
    merged = _merge_ratings([str(a), str(b)], base={"prb1": 999.0, "prb5": 10.0})
    assert merged["prb0"] == 150.0       # (100 + 200) / 2
    assert merged["prb1"] == 50.0        # only one file had it -> that value (not base)
    assert merged["prb5"] == 10.0        # nobody picked -> base carried forward


def test_merge_ratings_median_resists_outliers(tmp_path):
    """One troll submission barely moves the crowd's median."""
    from fantasy_football.cli import _merge_ratings

    files = []
    for i, val in enumerate([250, 255, 260, 5000]):   # three humans + one troll
        f = tmp_path / f"u{i}.csv"
        f.write_text(f"key,rating\nprb0,{val}\n")
        files.append(str(f))
    merged = _merge_ratings(files, base={})
    assert 250 <= merged["prb0"] <= 260       # median ignores the 5000


def test_master_round_trip_rating_and_derived_tiers(session, tmp_path):
    _seed(session)
    from fantasy_football.cli import _read_ratings
    from fantasy_football.export import write_tiers_csv

    out = tmp_path / "master.csv"
    # Hand the best RB a boosted rating; the writer should derive tiers from it.
    ratings = {"prb0": 500.0, "prb1": 120.0, "prb2": 90.0}
    write_tiers_csv(session, str(out), ratings=ratings, prices={"prb0": 42.0}, year=2025,
                    config=LeagueConfig(teams=1))
    text = out.read_text()
    assert text.splitlines()[0].startswith("key,manual_tier,rating,tier_pin,tier_note,name")
    back = _read_ratings(str(out))
    assert back["prb0"] == 500.0
    # Boosted prb0 lands in the top tier.
    import csv as _csv
    rows = {r["key"]: r for r in _csv.DictReader(out.open())}
    assert int(rows["prb0"]["manual_tier"]) == 1
    assert rows["prb0"]["price"] == "42"    # whole dollars, no cents


def test_packet_position_sheet_layout_and_tabs(session, tmp_path):
    """Position tabs use the packet layout; Team Stats and Top 200 exist."""
    _seed(session)
    out = tmp_path / "packet.xlsx"
    write_cheatsheet(
        session, str(out), year=2025, config=LeagueConfig(teams=1),
        tier_notes={("RB", 1): "Bell cows - pay up"},
        backups={"rb0": ("rb5", "RB5")},          # depth chart: RB5 backs up RB0
        starters={("GB", "RB"): ["RB0"], ("GB", "QB"): ["Some QB"]},
        backup_overrides={"rb1": "Hand Picked"},  # manual fix wins for RB1
        yahoo_values={"rb0": (61, 63, 55)},       # market context columns
    )
    from openpyxl import load_workbook

    wb = load_workbook(out)
    for tab in ("Draft Board", "RB", "Team Stats",
                "2025 Top 200 Stats", "2025 QB Stats"):
        assert tab in wb.sheetnames

    ws = wb["RB"]
    assert [c.value for c in ws[1][:17]] == [
        "Tier", "Team", "PPG", "20+", "Starter", "Tgt%", "Rush%",
        "Rec$", "Yah$", "YahAvg$", "FP$", "Bid",
        "Bkp PPG", "Backup", "Bkp Tgt%", "Bkp Rush%", "Bkp Bid"]
    # Row 2 = best RB: hand-written tier note + depth-chart backup.
    assert ws["A2"].value == "Bell cows - pay up"
    assert ws["E2"].value == "RB0"
    # "20+" = games of 20+ fantasy points last season, an integer per veteran.
    assert isinstance(ws["D2"].value, int) and ws["D2"].value >= 0
    assert float(ws["G2"].value) > 0        # RB0's rush-attempt share populated
    # Market columns sit between Rec$ and Bid on every position tab.
    assert ws["I2"].value == 61 and ws["J2"].value == 63 and ws["K2"].value == 55
    assert ws["N2"].value == "RB5"
    # RB1's backup comes from the manual override.
    rows = {ws.cell(row=r, column=5).value: r for r in range(2, ws.max_row + 1)}
    assert ws.cell(row=rows["RB1"], column=14).value == "Hand Picked"
    # A later RB with no depth entry falls back to next same-team RB.
    assert ws.cell(row=rows["RB2"], column=14).value == "RB3"

    ts = wb["Team Stats"]
    header = [c.value for c in ts[1]]
    assert header[:7] == ["Rk", "Team", "HC", "OC", "PF", "PA", "PA/G"]
    qb_col = header.index("QB") + 1
    rb2_col = header.index("RB2") + 1
    gb_row = next(r for r in range(2, ts.max_row + 1) if ts.cell(row=r, column=2).value == "GB")
    assert ts.cell(row=gb_row, column=5).value == 20            # PF from game score
    assert ts.cell(row=gb_row, column=6).value == 10            # PA from game score
    assert ts.cell(row=gb_row, column=qb_col).value == "Some QB"  # depth-chart starter

    # RB0's depth-chart backup (rb5) gets his usage shares in the Bkp columns.
    assert float(ws.cell(row=2, column=16).value) > 0   # Bkp Rush%

    t2 = wb["2025 Top 200 Stats"]
    assert [c.value for c in t2[1][:7]] == ["Rk", "Player", "Tm", "Pos", "G", "FPTS", "PPG"]
    assert t2.cell(row=1, column=15).value == "20+"   # appended last: heat-map columns keep their indexes
    assert t2["B2"].value == "RB0"        # top scorer first
    names = [t2.cell(row=r, column=2).value for r in range(2, t2.max_row + 1)]
    assert "K0" not in names              # kickers excluded
    qbt = wb["2025 QB Stats"]
    assert [c.value for c in qbt[1][:6]] == ["Rk", "Player", "Tm", "G", "FPTS", "PPG"]

    db = wb["Draft Board"]
    dh = [c.value for c in db[1]]
    assert dh[14] == "MyBid"      # column O: planned bid mirrored from tabs
    # RB0 is the top row; his MyBid pulls the RB tab's Bid cell as planning
    # reference. Paid is typed on the board; Drafted auto-marks from Paid.
    db_rows = {db.cell(row=r, column=3).value: r for r in range(2, db.max_row + 1)}
    r0 = db_rows["RB0"]
    # IF-guarded: a bare ref would render an empty Bid as 0 and mark the
    # whole board drafted at $0.
    assert str(db.cell(row=r0, column=15).value) == "=IF('RB'!L2=\"\",\"\",'RB'!L2)"
    # Paid (G) is a plain typed cell now - planned bids must not auto-mark
    # players as drafted; Drafted (F) still keys off Paid.
    assert db.cell(row=r0, column=7).value in (None, "")
    assert str(db.cell(row=r0, column=6).value) == f'=IF(G{r0}<>"","x","")'
    assert str(db.cell(row=r0, column=6).value) == f'=IF(G{r0}<>"","x","")'


def test_depth_chart_mapping(monkeypatch):
    """Slot-aware backups: LWR2 backs up LWR1, not the other starting WR."""
    import pandas as pd

    from fantasy_football.ingest import nflverse as nv

    df = pd.DataFrame({
        "club_code": ["GNB"] * 4 + ["CHI"] * 2,
        "week": [3, 3, 3, 3, 3, 3],
        "depth_team": [1, 2, 1, 2, 1, 2],
        "position": ["WR", "WR", "WR", "WR", "QB", "QB"],
        "depth_position": ["LWR", "LWR", "RWR", "RWR", "QB", "QB"],
        "gsis_id": ["w1", "w2", "w3", "w4", "q1", "q2"],
        "full_name": ["Lwr One", "Lwr Two", "Rwr One", "Rwr Two", "Qb One", "Qb Two"],
    })
    monkeypatch.setattr(nv, "_fetch_depth_charts", lambda year: df)

    backups = nv.depth_backups(2025)
    assert backups["w1"] == ("w2", "Lwr Two")   # same slot, not the RWR
    assert backups["w3"] == ("w4", "Rwr Two")
    assert backups["q1"] == ("q2", "Qb Two")
    assert "w2" not in backups                   # deepest player has no backup

    starters = nv.depth_starters(2025)
    # Rank-1s first (GNB normalized to GB), then the rank-2s behind them.
    assert starters[("GB", "WR")][:2] == ["Lwr One", "Rwr One"]
    assert starters[("CHI", "QB")][0] == "Qb One"


def test_depth_chart_mapping_2026_schema(monkeypatch):
    """The 2026 nflverse depth files renamed every column; parser still works."""
    import pandas as pd

    from fantasy_football.ingest import nflverse as nv

    df = pd.DataFrame({
        "dt": ["2026-06-20"] * 2 + ["2026-07-01"] * 4,
        "team": ["GB", "GB", "GB", "GB", "CHI", "CHI"],
        "player_name": ["Old One", "Old Two", "Lwr One", "Lwr Two", "Qb One", "Qb Two"],
        "espn_id": [1, 2, 3, 4, 5, 6],
        "gsis_id": ["o1", "o2", "w1", "w2", "q1", "q2"],
        "pos_grp": ["offense"] * 6,
        "pos_abb": ["WR", "WR", "WR", "WR", "QB", "QB"],
        "pos_slot": ["LWR", "LWR", "LWR", "LWR", "QB", "QB"],
        "pos_rank": [1, 2, 1, 2, 1, 2],
    })
    monkeypatch.setattr(nv, "_fetch_depth_charts", lambda year: df)

    backups = nv.depth_backups(2026)
    assert backups["w1"] == ("w2", "Lwr Two")   # newest chart (dt) only
    assert "o1" not in backups                   # stale chart rows dropped
    assert nv.depth_starters(2026)[("CHI", "QB")][0] == "Qb One"


def test_monotonic_prices_follow_manual_tiers(session):
    """A lower manual tier can never carry a higher price than the tier above."""
    from fantasy_football.valuation import compute_values

    _seed(session)
    # Invert the tiers vs production: worst producers get the best tiers.
    manual = {"prb5": 1, "prb4": 1, "prb0": 2, "prb1": 2, "prb2": 3, "prb3": 3}
    values = compute_values(session, year=2025, config=LeagueConfig(teams=1),
                            manual_tiers=manual)
    rbs = values["RB"]
    by_tier: dict = {}
    for r in rbs:
        by_tier.setdefault(r.tier, []).append(r.dollars)
    tiers = sorted(by_tier)
    for hi, lo in zip(tiers, tiers[1:]):
        assert min(by_tier[hi]) >= max(by_tier[lo])  # monotonic down the board


def test_small_gap_between_near_equals_does_not_split_tier():
    """An 8.6-point dip on a 312-point scale (Gibbs vs Bijan) shares a tier."""
    from fantasy_football.valuation import assign_sized_tiers

    # Real shape of the RB master: two near-equals up top, a real cliff, then a
    # long smooth tail whose tiny gaps would otherwise drag the threshold down.
    values = [312.5, 303.9, 283.7, 271.7, 261.5, 261.2, 255.9, 250.3, 247.2]
    values += [float(v) for v in range(228, 80, -4)]  # smooth 4-point-gap tail
    keys = [f"k{i}" for i in range(len(values))]
    tiers = assign_sized_tiers(keys, values, 8)
    assert tiers["k0"] == tiers["k1"]            # Gibbs + Bijan together
    assert tiers["k1"] != tiers["k2"]            # the 20-point cliff still breaks


def test_unified_tiers_unmastered_player_cannot_outrank(session):
    """A player missing from the master slots in by value - his tier can never
    beat a mastered player who out-rates him (the Kyren/Corum inversion)."""
    from fantasy_football.export import build_board

    _seed(session)
    # Master rated only the top three RBs; rb3-rb5 are absent from it.
    overrides = {"prb0": 300.0, "prb1": 280.0, "prb2": 250.0}
    board = build_board(session, year=2025, config=LeagueConfig(teams=1),
                        rating_overrides=overrides)
    rbs = {r.name: r for r in board["RB"]}
    # Unmastered rb3 (lower production) must not out-tier mastered rb2.
    assert rbs["RB3"].tier >= rbs["RB2"].tier
    # And the board order follows production/rating order throughout.
    ordered = [r.name for r in board["RB"]]
    assert ordered == [f"RB{i}" for i in range(6)]


def test_qb_price_cap_and_redistribution(session):
    """Elite QB dollars clamp at the market cap; the excess flows to the field."""
    from fantasy_football.valuation import compute_values

    _seed(session)
    # An elite QB whose production dwarfs the RBs → raw VOR would price him huge.
    game = session.query(Game).first()
    qb = Player(full_name="Elite QB", position="QB", slug="qb0")
    qb2 = Player(full_name="Backup QB", position="QB", slug="qb1")
    session.add_all([qb, qb2])
    session.flush()
    session.add(PlayerGameStats(player_id=qb.id, game_id=game.id, team_id=game.home_team_id,
                                pass_yards=5000, pass_touchdowns=45, rush_yards=500))
    session.add(PlayerGameStats(player_id=qb2.id, game_id=game.id, team_id=game.home_team_id,
                                pass_yards=100))
    session.commit()

    capped = compute_values(session, year=2025, config=LeagueConfig(teams=1))
    uncapped = compute_values(session, year=2025,
                              config=LeagueConfig(teams=1, price_caps={}))
    qb_capped = capped["QB"][0]
    qb_raw = uncapped["QB"][0]
    assert qb_raw.dollars > 30.0            # raw VOR really would overprice him
    assert qb_capped.dollars == 30.0        # default market cap applied
    # The excess went to the uncapped positions (top RB got richer).
    assert capped["RB"][0].dollars > uncapped["RB"][0].dollars

    # POS=0 removes the cap via config.
    assert uncapped["QB"][0].dollars == qb_raw.dollars


def test_price_cap_cli_parsing():
    """--price-cap POS=N merges over the default; POS=0 removes it."""
    import argparse

    from fantasy_football.cli import _league_config

    args = argparse.Namespace(teams=12, budget=200, price_caps=["TE=20", "QB=0"])
    config = _league_config(args)
    assert config.price_caps == {"TE": 20.0}
    default = _league_config(argparse.Namespace(teams=12, budget=200, price_caps=None))
    assert default.price_caps == {"QB": 30.0}


def test_negative_ppg_clamped_to_zero():
    """A negative per-game average (bad DSTs, fumble-only lines) displays as 0."""
    from fantasy_football.valuation import _summarize

    ent = {"seasons": {2025: (10, -42.0)}}
    _summarize(ent, 2025)
    assert ent["ppg"] == 0.0
    assert ent["total"] == -42.0   # the true total is still visible


def test_ladder_ratings_reseed_from_value(session, tmp_path):
    """Synthetic near-zero 'ladder' ratings are treated as unrated on rebuild."""
    import csv as _csv

    from fantasy_football.export import write_tiers_csv

    _seed(session)
    ratings = {"prb0": 300.0, "prb1": 280.0,       # genuinely rated
               "prb2": 0.0, "prb3": -0.1, "prb4": -0.2}  # poisoned ladder
    out = tmp_path / "master.csv"
    write_tiers_csv(session, str(out), ratings=ratings, year=2025,
                    config=LeagueConfig(teams=1))
    rows = {r["key"]: r for r in _csv.DictReader(out.open())}
    # Ladder players got value-scale ratings back, ranked by production.
    assert float(rows["prb2"]["rating"]) > 0.5
    assert float(rows["prb2"]["rating"]) > float(rows["prb3"]["rating"])
    # The genuinely rated pair is untouched.
    assert float(rows["prb0"]["rating"]) == 300.0


def test_tier_notes_round_trip(session, tmp_path):
    """Notes written per tier come back via the CLI reader (carry-forward path)."""
    _seed(session)
    from fantasy_football.cli import _read_tier_notes
    from fantasy_football.export import write_tiers_csv

    out = tmp_path / "master.csv"
    write_tiers_csv(session, str(out), ratings={"prb0": 500.0, "prb1": 120.0},
                    notes={("RB", 1): "Proven elite vets"}, year=2025,
                    config=LeagueConfig(teams=1))
    notes = _read_tier_notes(str(out))
    assert notes[("RB", 1)] == "Proven elite vets"


def test_read_depth_overrides(tmp_path):
    from fantasy_football.cli import _read_depth_overrides

    p = tmp_path / "depth_overrides.csv"
    p.write_text("player,backup\nBijan Robinson,Tyler Allgeier\n,missing\nX,\n")
    over = _read_depth_overrides(str(p))
    assert over == {"bijan robinson": "Tyler Allgeier"}
    assert _read_depth_overrides(str(tmp_path / "nope.csv")) == {}


def test_webapp_payload_carries_packet_data(session, tmp_path):
    """data.js embeds prices, backups, the teams table, and the top-200 table."""
    import json

    from fantasy_football.export import write_webapp_data

    _seed(session)
    out = tmp_path / "data.js"
    write_webapp_data(
        session, str(out), year=2025, config=LeagueConfig(teams=1),
        prices={"prb0": 57.0},
        backups={"rb0": ("rb5", "RB5")},
        starters={("GB", "QB"): ["Some QB"], ("GB", "WR"): ["W One", "W Two"]},
        backup_overrides={"rb1": "Hand Picked"},
    )
    payload = json.loads(out.read_text().split("window.FF_DATA = ", 1)[1].rstrip(";\n"))

    rbs = {e["name"]: e for e in payload["positions"]["RB"]}
    assert rbs["RB0"]["price"] == 57         # whole dollars, no cents
    assert rbs["RB0"]["bkp"] == "RB5"            # depth chart
    assert rbs["RB1"]["bkp"] == "Hand Picked"    # manual override wins
    assert rbs["RB2"]["bkp"] == "RB3"            # heuristic: next same-team RB

    gb = next(t for t in payload["teams"] if t["team"] == "GB")
    assert gb["pf"] == 20 and gb["qb"] == "Some QB" and gb["wr2"] == "W Two"

    assert payload["top200"][0][0] == "RB0"      # best scorer first
    assert len(payload["top200_headers"]) == len(payload["top200"][0])
    assert payload["qbstats"] == []               # no QBs in the seed
    assert payload["year"] == 2025


def test_load_coaching_new_role_flags(session, tmp_path, monkeypatch):
    """Explicit hc_new/oc_new columns are honored; without hc_new, HC newness
    is auto-detected against last season's schedule coaches."""
    from fantasy_football.ingest import nflverse as nv

    _seed(session)

    # Explicit flags win.
    p = tmp_path / "coaching.csv"
    p.write_text("team,head_coach,offensive_coordinator,hc_new,oc_new\n"
                 "GB,Matt LaFleur,Adam Stenavich,,1\n"
                 "CHI,Ben Johnson,Press Taylor,1,\n")
    nv.load_coaching(session, str(p))
    teams = {t.abbreviation: t for t in session.query(Team).all()}
    assert not teams["GB"].hc_new and teams["GB"].oc_new
    assert teams["CHI"].hc_new and not teams["CHI"].oc_new

    # No hc_new column -> compare against last season's coaches (mocked).
    monkeypatch.setattr(nv, "latest_head_coaches",
                        lambda: {"GB": "Matt LaFleur", "CHI": "Matt Eberflus"})
    p2 = tmp_path / "coaching2.csv"
    p2.write_text("team,head_coach,offensive_coordinator\n"
                  "GB,Matt LaFleur,Adam Stenavich\n"
                  "CHI,Ben Johnson,Press Taylor\n")
    nv.load_coaching(session, str(p2))
    teams = {t.abbreviation: t for t in session.query(Team).all()}
    assert not teams["GB"].hc_new       # same coach as last season
    assert teams["CHI"].hc_new          # changed -> flagged


def test_webapp_payload_carries_coach_flags(session, tmp_path):
    import json

    from fantasy_football.export import write_webapp_data

    _seed(session)
    gb = session.query(Team).filter_by(abbreviation="GB").one()
    gb.head_coach, gb.oc_new = "Someone New", True
    gb.offensive_coordinator = "Fresh OC"
    session.commit()
    out = tmp_path / "data.js"
    write_webapp_data(session, str(out), year=2025, config=LeagueConfig(teams=1))
    payload = json.loads(out.read_text().split("window.FF_DATA = ", 1)[1].rstrip(";\n"))
    gbt = next(t for t in payload["teams"] if t["team"] == "GB")
    assert gbt["ocN"] == 1 and gbt["hcN"] == 0


def test_confidence_blend_scales_with_comps(session, tmp_path):
    """Few picks nudge a player off his anchor; many picks dominate."""
    import csv as _csv

    from fantasy_football.export import write_tiers_csv

    _seed(session)
    base = {"prb0": 300.0, "prb1": 200.0, "prb2": 200.0}
    # Users rated rb1 and rb2 identically higher (260), but rb1 was compared
    # 60 times and rb2 only twice.
    write_tiers_csv(session, str(tmp_path / "m.csv"),
                    ratings=base,
                    user_ratings={"prb1": 260.0, "prb2": 260.0},
                    comps={"prb1": 60, "prb2": 2}, confidence=6,
                    year=2025, config=LeagueConfig(teams=1))
    rows = {r["key"]: float(r["rating"]) for r in _csv.DictReader((tmp_path / "m.csv").open())}
    assert rows["prb0"] == 300.0                       # untouched anchor
    assert 250 < rows["prb1"] <= 260                   # 60 comps: ~91% of the way
    assert 210 < rows["prb2"] < 230                    # 2 comps: ~25% of the way
    assert rows["prb1"] > rows["prb2"]

    # Submissions with no comps info (legacy/foreign) count as ONE comparison:
    # low influence, never a full override - the public site accepts anyone.
    write_tiers_csv(session, str(tmp_path / "m2.csv"),
                    ratings=base, user_ratings={"prb1": 260.0}, comps={},
                    year=2025, config=LeagueConfig(teams=1))
    rows2 = {r["key"]: float(r["rating"]) for r in _csv.DictReader((tmp_path / "m2.csv").open())}
    assert 205 < rows2["prb1"] < 215        # ~1/7 of the way from 200 to 260


def test_read_comps_hardened(tmp_path):
    from fantasy_football.cli import _merge_comps, _read_comps

    p = tmp_path / "picks.csv"
    p.write_text("key,rating,comps\nprb0,250,12\nprb1,240,\nbad key,1,5\nprb2,230,-3\nprb3,220,9999\n")
    comps = _read_comps(str(p))
    # blank skipped, bad key skipped, negatives floored, absurd counts clamped
    # to 40 per submission so nobody can buy confidence weight.
    assert comps == {"prb0": 12, "prb2": 0, "prb3": 40}
    q = tmp_path / "picks2.csv"
    q.write_text("key,rating,comps\nprb0,260,8\n")
    assert _merge_comps([str(p), str(q)]) == {"prb0": 20, "prb2": 0, "prb3": 40}
    r = tmp_path / "legacy.csv"
    r.write_text("key,rating\nprb0,260\n")
    assert _read_comps(str(r)) == {}


def test_safe_cell_guards_formulas():
    from fantasy_football.export import _safe_cell

    assert _safe_cell("=1+1") == "'=1+1"
    assert _safe_cell("+danger") == "'+danger"
    assert _safe_cell("@x") == "'@x"
    assert _safe_cell("-2") == "'-2"
    assert _safe_cell("Ja'Marr Chase") == "Ja'Marr Chase"   # normal text untouched
    assert _safe_cell(123) == 123


def test_audit_flags_junk_and_spares_legit(tmp_path):
    """Unknown keys, off-scale ratings, degenerate files, and sybil clones are
    flagged; a normal submission is not."""
    from fantasy_football.audit import audit_pick_files

    master = {f"prb{i}": 300.0 - i * 10 for i in range(20)}

    def mk(name, rows):
        p = tmp_path / name
        p.write_text("key,rating\n" + "\n".join(rows) + "\n")
        return str(p)

    legit = mk("u-legit.csv", [f"prb{i},{295 - i * 10}" for i in range(10)])
    unknown = mk("u-unknown.csv", [f"pfake{i},100" for i in range(10)])
    offscale = mk("u-offscale.csv", [f"prb{i},99999" for i in range(10)])
    flat = mk("u-flat.csv", [f"prb{i},200" for i in range(12)])
    clone_a = mk("u-clonea.csv", [f"prb{i},{290 - i * 10}" for i in range(10)])
    clone_b = mk("u-cloneb.csv", [f"prb{i},{290 - i * 10}" for i in range(10)])

    findings = audit_pick_files(
        [legit, unknown, offscale, flat, clone_a, clone_b], master)
    flagged = {f.path: f.reason for f in findings}
    assert legit not in flagged
    assert clone_a not in flagged                 # first of the pair is kept
    assert "unknown players" in flagged[unknown]
    assert "off the value scale" in flagged[offscale]
    assert "identical rating" in flagged[flat]
    assert "sybil clone" in flagged[clone_b]


def test_audit_volume_tripwire(tmp_path):
    from fantasy_football.audit import audit_pick_files

    files = []
    for i in range(5):
        p = tmp_path / f"u{i}.csv"
        p.write_text(f"key,rating\nprb0,{250 + i}\n")
        files.append(str(p))
    findings = audit_pick_files(files, {"prb0": 300.0}, max_files=3)
    assert any("possible flood" in f.reason for f in findings)
    assert not audit_pick_files(files, {"prb0": 300.0}, max_files=50)


def test_audit_cli_quarantines(tmp_path, capsys):
    """The CLI moves flagged files out of the blend glob and reports FLAG lines."""
    import argparse

    from fantasy_football.cli import _cmd_audit_picks

    master = tmp_path / "master.csv"
    master.write_text("key,manual_tier,rating\n" +
                      "\n".join(f"prb{i},1,{300 - i * 10}" for i in range(10)) + "\n")
    good = tmp_path / "picks" / "u-good.csv"
    good.parent.mkdir()
    good.write_text("key,rating\nprb0,295\nprb1,285\n")
    junk = tmp_path / "picks" / "u-junk.csv"
    junk.write_text("key,rating\n" + "\n".join(f"pzz{i},50" for i in range(8)) + "\n")

    q = tmp_path / "picks" / "quarantine"
    _cmd_audit_picks(argparse.Namespace(
        file=[str(good), str(junk)], master=str(master),
        quarantine=str(q), max_files=300))
    out = capsys.readouterr().out
    assert "FLAG|" in out and "u-junk.csv" in out
    assert (q / "u-junk.csv").exists()      # junk moved out of the inbox
    assert good.exists()                    # legit file untouched


def test_pick_leaderboard_max_across_weeks(tmp_path, monkeypatch):
    """Comps are lifetime counters, so a user's best file wins - never the sum."""
    from fantasy_football.cli import _pick_leaderboard

    monkeypatch.chdir(tmp_path)
    (tmp_path / "picks").mkdir()
    (tmp_path / "archive" / "2026-07-01").mkdir(parents=True)
    # Week 1 archive: user abc at 10 comps -> 5 picks. This week: 30 -> 15.
    (tmp_path / "archive" / "2026-07-01" / "u-abc123.csv").write_text(
        "key,rating,comps\nprb0,250,4\nprb1,240,6\n")
    (tmp_path / "picks" / "u-abc123.csv").write_text(
        "key,rating,comps\nprb0,255,14\nprb1,238,16\n")
    (tmp_path / "picks" / "u-def456.csv").write_text(
        "key,rating,comps\nprb0,260,8\n")
    (tmp_path / "picks" / "not-a-user.csv").write_text("key,rating\nprb0,1\n")

    board = _pick_leaderboard(["picks", "archive"])
    assert board == {"abc123": 15, "def456": 4}   # max per uid, comps//2


def test_webapp_payload_carries_leaders(session, tmp_path):
    import json

    from fantasy_football.export import write_webapp_data

    _seed(session)
    out = tmp_path / "data.js"
    write_webapp_data(session, str(out), year=2025, config=LeagueConfig(teams=1),
                      leaders={"abc123": 1500, "def456": 40})
    payload = json.loads(out.read_text().split("window.FF_DATA = ", 1)[1].rstrip(";\n"))
    assert payload["leaders"] == {"abc123": 1500, "def456": 40}


def test_admin_pins_win_over_crowd_blend(session, tmp_path):
    """Commissioner pins are applied after the confidence blend, full weight."""
    import csv as _csv

    from fantasy_football.export import write_tiers_csv

    _seed(session)
    base = {"prb0": 300.0, "prb1": 200.0}
    write_tiers_csv(session, str(tmp_path / "m.csv"),
                    ratings=base,
                    user_ratings={"prb1": 260.0},        # crowd loves him...
                    comps={"prb1": 60},
                    pinned_ratings={"prb1": 111.0},      # ...commissioner says no
                    year=2025, config=LeagueConfig(teams=1))
    rows = {r["key"]: float(r["rating"]) for r in _csv.DictReader((tmp_path / "m.csv").open())}
    assert rows["prb1"] == 111.0

    # Pins alone (no picks this week) still apply against the carried master.
    write_tiers_csv(session, str(tmp_path / "m2.csv"),
                    ratings=base, pinned_ratings={"prb0": 150.0},
                    year=2025, config=LeagueConfig(teams=1))
    rows2 = {r["key"]: float(r["rating"]) for r in _csv.DictReader((tmp_path / "m2.csv").open())}
    assert rows2["prb0"] == 150.0 and rows2["prb1"] == 200.0


def test_tier_pins_override_derivation(session, tmp_path):
    """Pinned tiers beat the gap derivation outright (full manual override)."""
    import csv as _csv

    from fantasy_football.export import write_tiers_csv

    _seed(session)
    base = {"prb0": 300.0, "prb1": 200.0, "prb2": 150.0,
            "prb3": 100.0, "prb4": 50.0, "prb5": 10.0}

    # Sanity: the 100-point gap splits prb0 and prb1 into different tiers.
    write_tiers_csv(session, str(tmp_path / "plain.csv"), ratings=base,
                    year=2025, config=LeagueConfig(teams=1))
    plain = {r["key"]: r for r in _csv.DictReader((tmp_path / "plain.csv").open())}
    assert plain["prb0"]["manual_tier"] != plain["prb1"]["manual_tier"]
    assert all(r["tier_pin"] == "" for r in plain.values())

    # Pin prb1 into tier 1: he joins prb0 despite the gap, pin is recorded,
    # and the position's tiers stay contiguous 1..K.
    write_tiers_csv(session, str(tmp_path / "pinned.csv"), ratings=base,
                    pinned_tiers={"prb1": 1},
                    year=2025, config=LeagueConfig(teams=1))
    pinned = {r["key"]: r for r in _csv.DictReader((tmp_path / "pinned.csv").open())}
    assert pinned["prb1"]["manual_tier"] == pinned["prb0"]["manual_tier"] == "1"
    # The WHOLE position is recorded as pinned (it stays governed as a unit).
    assert pinned["prb1"]["tier_pin"] == "1"
    assert all(r["tier_pin"] == r["manual_tier"]
               for r in pinned.values() if r["pos"] == "RB")
    tiers = sorted({int(r["manual_tier"]) for r in pinned.values() if r["pos"] == "RB"})
    assert tiers == list(range(1, len(tiers) + 1))


def test_read_tier_pins_master_and_admin_release(session, tmp_path):
    """Pins round-trip via the master's tier_pin column; releases clear them."""
    from fantasy_football.cli import _read_tier_pins
    from fantasy_football.export import write_tiers_csv

    _seed(session)
    base = {"prb0": 300.0, "prb1": 200.0, "prb2": 150.0}
    master = tmp_path / "master.csv"
    write_tiers_csv(session, str(master), ratings=base, pinned_tiers={"prb1": 1},
                    year=2025, config=LeagueConfig(teams=1))
    pins, released = _read_tier_pins(str(master))
    assert pins["prb1"] == 1 and released == set()
    assert len(pins) >= 3          # position-wide: every RB carries his pin

    # Admin overwrite file: position takeover rows carry key,rating,tier.
    admin = tmp_path / "admin_tiers.csv"
    admin.write_text("key,rating,tier\nprb0,300,1\nprb1,200,2\nprb2,150,2\n")
    pins, released = _read_tier_pins(str(admin), column="tier")
    assert pins == {"prb0": 1, "prb1": 2, "prb2": 2} and released == set()

    # Release rows (empty rating AND tier) mark keys for un-pinning.
    release = tmp_path / "release.csv"
    release.write_text("key,rating,tier\nprb0,,\nprb1,,\nprb2,,\n")
    pins, released = _read_tier_pins(str(release), column="tier")
    assert pins == {} and released == {"prb0", "prb1", "prb2"}


def test_webapp_payload_carries_tiers_with_pins(session, tmp_path):
    """Every entity ships its master tier; pins override the derived number."""
    import json

    from fantasy_football.export import write_webapp_data

    _seed(session)
    seeds = {"prb0": 300.0, "prb1": 200.0, "prb2": 150.0,
             "prb3": 100.0, "prb4": 50.0, "prb5": 10.0}
    out = tmp_path / "data.js"
    write_webapp_data(session, str(out), year=2025, config=LeagueConfig(teams=1),
                      seed_overrides=seeds, pinned_tiers={"prb1": 1})
    payload = json.loads(out.read_text().split("window.FF_DATA = ", 1)[1].rstrip(";\n"))
    rbs = {e["key"]: e for e in payload["positions"]["RB"]}
    assert all("tier" in e for e in rbs.values())
    assert rbs["prb1"]["tier"] == 1
    assert rbs["prb0"]["tier"] == 1  # derived top tier unchanged


def test_pinned_ratings_redistribute_to_fit_tiers(session, tmp_path):
    """Pinning tiers re-spaces ratings: tight within a tier, a clear gap at
    each boundary — so seeds/blends/release all match the admin's structure."""
    import csv as _csv

    from fantasy_football.cli import _read_ratings
    from fantasy_football.export import write_tiers_csv

    _seed(session)
    base = {"prb0": 300.0, "prb1": 200.0, "prb2": 150.0,
            "prb3": 100.0, "prb4": 50.0, "prb5": 10.0}
    m1 = tmp_path / "m1.csv"
    # Commissioner yanks the worst RB (rating 10) into tier 1.
    write_tiers_csv(session, str(m1), ratings=base, pinned_tiers={"prb5": 1},
                    year=2025, config=LeagueConfig(teams=1))
    rows = [r for r in _csv.DictReader(m1.open()) if r["pos"] == "RB"]
    assert [r["key"] for r in rows][:2] == ["prb0", "prb5"]  # board order kept
    vals = [float(r["rating"]) for r in rows]
    assert vals == sorted(vals, reverse=True)                # strictly ordered
    assert vals[0] - vals[1] <= 2.0                          # same tier: tight
    tier_of = {r["key"]: r["manual_tier"] for r in rows}
    gaps_at_bounds = [vals[i] - vals[i + 1] for i in range(len(rows) - 1)
                      if tier_of[rows[i]["key"]] != tier_of[rows[i + 1]["key"]]]
    assert gaps_at_bounds and min(gaps_at_bounds) >= 8.0     # boundary: clear gap

    # Release round-trip: rebuilding from the redistributed ratings WITHOUT the
    # pin re-derives exactly the tiers the admin drew.
    m2 = tmp_path / "m2.csv"
    write_tiers_csv(session, str(m2), ratings=_read_ratings(str(m1)),
                    year=2025, config=LeagueConfig(teams=1))
    rederived = {r["key"]: r["manual_tier"] for r in _csv.DictReader(m2.open())
                 if r["pos"] == "RB"}
    assert rederived == tier_of


def test_carried_pins_are_bands_fresh_crowd_can_cross(session, tmp_path):
    """Carried pins re-slot players by blended rating between the anchor
    boundaries: heavy fresh evidence crosses a tier line, light doesn't."""
    import csv as _csv

    from fantasy_football.export import write_tiers_csv

    _seed(session)
    # Previous master's redistributed geometry: tier 1 = {300, 298},
    # tier 2 = {280, 278}, tier 3 = {250, 248}. Boundary 1|2 sits at 289.
    anchors = {"prb0": 300.0, "prb1": 298.0, "prb2": 280.0,
               "prb3": 278.0, "prb4": 250.0, "prb5": 248.0}
    carried = {"prb0": 1, "prb1": 1, "prb2": 2, "prb3": 2, "prb4": 3, "prb5": 3}

    def rebuild(out, user_ratings, comps):
        write_tiers_csv(session, str(tmp_path / out), ratings=anchors,
                        user_ratings=user_ratings, comps=comps,
                        carried_tiers=carried,
                        year=2025, config=LeagueConfig(teams=1))
        return {r["key"]: r for r in _csv.DictReader((tmp_path / out).open())}

    # The crowd LOVES prb3 (anchor 278, tier 2): rated 320 with 60 comps
    # -> blend ~= 278 + 0.909 * 42 = 316 > 289 -> he joins tier 1.
    heavy = rebuild("heavy.csv", {"prb3": 320.0}, {"prb3": 60})
    assert heavy["prb3"]["manual_tier"] == heavy["prb0"]["manual_tier"] == "1"
    assert heavy["prb2"]["manual_tier"] == "2"          # neighbour stays put
    assert heavy["prb3"]["tier_pin"] == "1"             # pins track the move

    # Same opinion with only 2 comps -> blend ~= 288.5 < 289 -> stays tier 2.
    light = rebuild("light.csv", {"prb3": 320.0}, {"prb3": 2})
    assert light["prb3"]["manual_tier"] == "2"

    # No crowd at all: the carried structure reproduces exactly.
    still = rebuild("still.csv", None, None)
    assert {k: still[k]["manual_tier"] for k in carried} == \
           {k: str(t) for k, t in carried.items()}


def test_master_base_stamp_and_gating(session, tmp_path):
    """Commits echo FF_DATA.base; only same-base pick files pass the gate."""
    import json

    from fantasy_football.cli import _master_base, _read_base
    from fantasy_football.export import write_tiers_csv, write_webapp_data

    _seed(session)
    master = tmp_path / "master.csv"
    write_tiers_csv(session, str(master), ratings={"prb0": 300.0, "prb1": 200.0},
                    year=2025, config=LeagueConfig(teams=1))
    base = _master_base(str(master))
    assert base and len(base) == 10

    # data.js carries the stamp the app will echo.
    out = tmp_path / "data.js"
    write_webapp_data(session, str(out), year=2025, config=LeagueConfig(teams=1),
                      base=base)
    payload = json.loads(out.read_text().split("window.FF_DATA = ", 1)[1].rstrip(";\n"))
    assert payload["base"] == base

    # A commit made against this master matches; older/unstamped ones don't.
    fresh = tmp_path / "u-fresh.csv"
    fresh.write_text(f"key,rating,comps,base\nprb0,310,4,{base}\n")
    stale = tmp_path / "u-stale.csv"
    stale.write_text("key,rating,comps,base\nprb0,310,4,0123456789\n")
    legacy = tmp_path / "u-legacy.csv"
    legacy.write_text("key,rating,comps\nprb0,310,4\n")
    assert _read_base(str(fresh)) == base
    assert [f for f in map(str, (fresh, stale, legacy)) if _read_base(f) == base] \
           == [str(fresh)]

    # Any change to the master (here: a price) is a new base.
    master2 = tmp_path / "master2.csv"
    write_tiers_csv(session, str(master2), ratings={"prb0": 300.0, "prb1": 200.0},
                    prices={"prb0": 42.0}, year=2025, config=LeagueConfig(teams=1))
    assert _master_base(str(master2)) != base


def test_prices_are_whole_dollars(session, tmp_path):
    """Auction bids are integer dollars: no cents anywhere prices surface."""
    import json

    from fantasy_football.export import write_webapp_data
    from fantasy_football.valuation import compute_values

    _seed(session)
    values = compute_values(session, year=2025, config=LeagueConfig(teams=1))
    for rows in values.values():
        for r in rows:
            assert r.dollars == int(r.dollars) and r.dollars >= 1

    out = tmp_path / "data.js"
    write_webapp_data(session, str(out), year=2025, config=LeagueConfig(teams=1),
                      prices={"prb0": 42.6})
    payload = json.loads(out.read_text().split("window.FF_DATA = ", 1)[1].rstrip(";\n"))
    for rows in payload["positions"].values():
        for e in rows:
            assert e["price"] == int(e["price"]) and e["price"] >= 1
    rb0 = next(e for e in payload["positions"]["RB"] if e["key"] == "prb0")
    assert rb0["price"] == 43   # master pin 42.6 rounds to a biddable dollar


def test_yahoo_salcap_parser():
    """Offline parse of a Yahoo-shaped salcap table (no network, ever)."""
    from fantasy_football.yahoo import parse_salcap_html

    html = """
    <table><thead><tr><th>Player</th><th>Proj</th><th>Avg</th></tr></thead>
    <tbody>
    <tr><td><a href="https://sports.yahoo.com/nfl/players/40900">Bo Nix</a>
      <span>Den - QB</span></td><td>$21</td><td>$18.5</td><td>93%</td></tr>
    <tr><td><a href="https://sports.yahoo.com/nfl/players/33955">Jahmyr Gibbs</a>
      <span>Det - RB</span></td><td>$61</td><td>$63.2</td><td>100%</td></tr>
    <tr><td><a href="https://sports.yahoo.com/nfl/teams/lar">Los Angeles Rams</a>
      <span>LAR - DEF</span></td><td>$2</td><td>$1</td><td>44%</td></tr>
    <tr><td>No link here</td><td>$9</td></tr>
    <tr><td><a href="https://sports.yahoo.com/nfl/players/1">No Dollars</a></td><td>-</td></tr>
    </tbody></table>
    """
    rows = parse_salcap_html(html)
    assert [r["name"] for r in rows] == ["Bo Nix", "Jahmyr Gibbs", "Los Angeles Rams"]
    nix = rows[0]
    assert nix["proj_value"] == 21 and nix["avg_cost"] == 18.5
    assert nix["team_pos"].upper().startswith("DEN") and nix["pct_drafted"] == 93
    assert rows[2]["team_pos"].upper().endswith("DEF")


def test_pool_extras_band_into_pinned_tiers(session, tmp_path):
    """Players outside the pinned master (deep depth, fullbacks) slot into the
    admin's structure by rating — they can never wedge a phantom tier between
    or above the admin's bottom tiers (the 'tier 7 block' bug)."""
    import json

    from fantasy_football.export import write_webapp_data

    _seed(session)
    # Master = admin pinned RB structure over the top 3 only; prb3-5 are the
    # deep pool the master never saw.
    seeds = {"prb0": 300.0, "prb1": 298.0, "prb2": 280.0}
    pins = {"prb0": 1, "prb1": 1, "prb2": 2}
    out = tmp_path / "data.js"
    write_webapp_data(session, str(out), year=2025, config=LeagueConfig(teams=1),
                      seed_overrides=seeds, pinned_tiers=pins)
    payload = json.loads(out.read_text().split("window.FF_DATA = ", 1)[1].rstrip(";\n"))
    rbs = {e["key"]: e for e in payload["positions"]["RB"]}
    assert rbs["prb0"]["tier"] == 1 and rbs["prb1"]["tier"] == 1
    assert rbs["prb2"]["tier"] == 2
    # The unpinned tail rates far below the tier 1|2 boundary (289): all of it
    # lands IN the bottom pinned tier - no tier 3+ labels exist to wedge in.
    for k in ("prb3", "prb4", "prb5"):
        assert rbs[k]["tier"] == 2, (k, rbs[k]["tier"])
    assert max(e["tier"] for e in rbs.values()) == 2


def test_yahoo_api_parser():
    """Offline parse of the Fantasy API's nested players;draft_analysis JSON."""
    import json

    from fantasy_football.yahoo import parse_players_api_json

    payload = {
        "fantasy_content": {
            "game": [
                {"game_key": "470", "code": "nfl"},
                {"players": {
                    "0": {"player": [
                        [{"player_key": "470.p.40059"},
                         {"name": {"full": "Jahmyr Gibbs", "first": "Jahmyr"}},
                         {"editorial_team_abbr": "Det"},
                         {"display_position": "RB"}],
                        {"draft_analysis": [
                            {"average_pick": "3.1"},
                            {"average_cost": "63.2"},
                            {"percent_drafted": "1.00"},
                            {"preseason_average_cost": "61.0"},
                        ]},
                    ]},
                    "1": {"player": [
                        [{"player_key": "470.p.40900"},
                         {"name": {"full": "Bo Nix"}},
                         {"editorial_team_abbr": "Den"},
                         {"display_position": "QB"}],
                        {"draft_analysis": [
                            {"average_cost": "-1"},        # no live drafts yet
                            {"percent_drafted": "0.93"},
                            {"preseason_average_cost": "21"},
                        ]},
                    ]},
                    "count": 2,
                }},
            ],
        },
    }
    rows = parse_players_api_json(json.dumps(payload))
    assert [r["name"] for r in rows] == ["Jahmyr Gibbs", "Bo Nix"]
    gibbs, nix = rows
    assert gibbs["proj_value"] == 61.0 and gibbs["avg_cost"] == 63.2
    assert gibbs["team_pos"] == "DET - RB" and gibbs["pct_drafted"] == 100
    assert nix["proj_value"] == 21 and nix["avg_cost"] == ""  # -1 = no data
    assert parse_players_api_json("not json") == []


def test_pool_overrides_include_injury_returnee_as_rookie(session, tmp_path):
    """A player outside the stat-based pool selection joins via override,
    seeded by draft capital like a rookie."""
    import json

    from fantasy_football.export import write_webapp_data
    from fantasy_football.models import Player

    _seed(session)
    # TEs use the plain global depth cap (no per-team union), so a tight cap
    # cleanly excludes the tail. TE3: barely played, but a 2nd-round pick.
    game = session.query(Game).first()
    gb = session.query(Team).filter_by(abbreviation="GB").one()
    last = 19
    for i in range(last + 1):
        yds = 10 if i == last else 900 - 44 * i   # returnee barely played
        p = Player(full_name=f"TE{i}", position="TE", slug=f"te{i}",
                   draft_round=2 if i == last else None,
                   draft_pick=46 if i == last else None)
        session.add(p)
        session.flush()
        session.add(PlayerGameStats(player_id=p.id, game_id=game.id, team_id=gb.id,
                                    receiving_yards=yds, receptions=yds // 12,
                                    targets=yds // 9))
    session.commit()

    out = tmp_path / "data.js"
    write_webapp_data(session, str(out), year=2025, config=LeagueConfig(teams=1),
                      depth={"TE": 2})
    payload = json.loads(out.read_text().split("window.FF_DATA = ", 1)[1].rstrip(";\n"))
    assert "TE19" not in {e["name"] for e in payload["positions"]["TE"]}

    write_webapp_data(session, str(out), year=2025, config=LeagueConfig(teams=1),
                      depth={"TE": 2}, extra_rookies={"te19"})
    payload = json.loads(out.read_text().split("window.FF_DATA = ", 1)[1].rstrip(";\n"))
    tes = {e["name"]: e for e in payload["positions"]["TE"]}
    assert "TE19" in tes
    # Seeded like a rookie: 2nd-round draft capital slots him near TE18-level
    # value on the seed scale, far above his own production (10 yards).
    assert tes["TE19"]["seed"] > 3 * tes["TE19"]["w3yr"]


def test_elite_receiving_rbs_highlighted(session, tmp_path):
    """WR-caliber receiving RBs get cyan receiving cells in the packet and an
    rcv flag in the app payload; ordinary RBs don't."""
    import json

    from fantasy_football.export import write_cheatsheet, write_webapp_data

    _seed(session)
    # RB0: 80 targets (WR-caliber). RB1: 12 (ordinary). Others: none.
    stats = {p.player.slug: p for p in
             session.query(PlayerGameStats).join(Player).filter(Player.position == "RB")}
    stats["rb0"].targets, stats["rb0"].receptions, stats["rb0"].receiving_yards = 80, 64, 520
    stats["rb1"].targets, stats["rb1"].receptions = 12, 9
    session.commit()

    out = tmp_path / "packet.xlsx"
    write_cheatsheet(session, str(out), year=2025, config=LeagueConfig(teams=1))
    from openpyxl import load_workbook

    wb = load_workbook(out)
    def color(cell):
        rgb = cell.fill.fgColor.rgb if cell.fill.patternType else ""
        return str(rgb)[-6:]

    t2 = wb["2025 Top 200 Stats"]
    marks = {}
    for r in range(2, t2.max_row + 1):
        cell = t2.cell(row=r, column=11)   # Tgt
        marks[t2.cell(row=r, column=2).value] = (cell.font.b, bool(cell.font.underline))
    # Font mark (bold+underline), NOT a fill - heat colors stay visible.
    assert marks["RB0"] == (True, True)
    assert marks["RB1"] != (True, True)

    rb = wb["RB"]
    tgt_col = [c.value for c in rb[1]].index("Tgt%") + 1
    name_col = [c.value for c in rb[1]].index("Starter") + 1
    rb_marks = {}
    for r in range(2, rb.max_row + 1):
        name = rb.cell(row=r, column=name_col).value
        if name:
            cell = rb.cell(row=r, column=tgt_col)
            rb_marks[name] = (cell.font.b, bool(cell.font.underline))
    assert rb_marks["RB0"] == (True, True)
    assert rb_marks["RB1"] != (True, True)

    outjs = tmp_path / "data.js"
    write_webapp_data(session, str(outjs), year=2025, config=LeagueConfig(teams=1))
    payload = json.loads(outjs.read_text().split("window.FF_DATA = ", 1)[1].rstrip(";\n"))
    rbs = {e["name"]: e for e in payload["positions"]["RB"]}
    assert rbs["RB0"].get("rcv") == 1
    assert "rcv" not in rbs["RB1"]


def test_stats_tabs_five_band_heat_map(session, tmp_path):
    """Stats tabs ship pre-painted: quintile bands within the grading group,
    receiving pooled, INT inverted, zeros unpainted."""
    from fantasy_football.export import write_cheatsheet

    _seed(session)
    game = session.query(Game).first()
    gb = session.query(Team).filter_by(abbreviation="GB").one()
    qb_lines = [(4400, 35, 4), (4000, 30, 7), (3600, 24, 9),
                (3200, 20, 12), (2800, 15, 16)]
    for i, (yds, td, ints) in enumerate(qb_lines):
        p = Player(full_name=f"QB{i}", position="QB", slug=f"qb{i}")
        session.add(p)
        session.flush()
        session.add(PlayerGameStats(player_id=p.id, game_id=game.id, team_id=gb.id,
                                    pass_yards=yds, pass_touchdowns=td,
                                    interceptions_thrown=ints, pass_attempts=500))
    session.commit()

    out = tmp_path / "packet.xlsx"
    write_cheatsheet(session, str(out), year=2025, config=LeagueConfig(teams=1))
    from openpyxl import load_workbook

    wb = load_workbook(out)
    GRN, RED = "D9EAD3", "F4CCCC"

    def color(cell):
        return str(cell.fill.fgColor.rgb)[-6:] if cell.fill.patternType else ""

    t2 = wb["2025 Top 200 Stats"]
    rows = {t2.cell(row=r, column=2).value: r for r in range(2, t2.max_row + 1)}
    # RuYds (col 9) graded within RB: best RB green, worst RB red.
    assert color(t2.cell(row=rows["RB0"], column=9)) == GRN
    assert color(t2.cell(row=rows["RB5"], column=9)) == RED
    # Zero receiving cells stay unpainted (RBs have no targets in fixture).
    assert color(t2.cell(row=rows["RB2"], column=11)) not in (GRN, RED) or \
           t2.cell(row=rows["RB2"], column=11).value != 0

    qb = wb["2025 QB Stats"]
    qrows = {qb.cell(row=r, column=2).value: r for r in range(2, qb.max_row + 1)}
    # PaYds (col 7): best green, worst red.
    assert color(qb.cell(row=qrows["QB0"], column=7)) == GRN
    assert color(qb.cell(row=qrows["QB4"], column=7)) == RED
    # INT (col 9) INVERTED: fewest picks green, most red.
    assert color(qb.cell(row=qrows["QB0"], column=9)) == GRN
    assert color(qb.cell(row=qrows["QB4"], column=9)) == RED
    # Stats tabs carry NO legend; the one color key lives on the Draft Board.
    assert t2.cell(row=1, column=18).value is None
    board = wb["Draft Board"]
    assert board.cell(row=9, column=19).value == "Color key"
    assert color(board.cell(row=10, column=19)) == GRN



def test_draft_board_yahoo_columns(session, tmp_path):
    """Weekly Yahoo snapshot values land on the board, joined by name."""
    from fantasy_football.export import _norm_name, write_cheatsheet

    assert _norm_name("A.J. Brown Jr.") == _norm_name("AJ Brown")
    assert _norm_name("Kenneth Walker III") == "kenneth walker"

    _seed(session)
    out = tmp_path / "packet.xlsx"
    write_cheatsheet(session, str(out), year=2025, config=LeagueConfig(teams=1),
                     yahoo_values={"rb0": (61, 63, 55), "rb1": (24, "", "")})
    from openpyxl import load_workbook

    ws = load_workbook(out)["Draft Board"]
    heads = [c.value for c in ws[1][:18]]
    assert heads[15] == "Yah$" and heads[16] == "YahAvg$" and heads[17] == "FP$"
    rows = {ws.cell(row=r, column=3).value: r for r in range(2, ws.max_row + 1)}
    assert ws.cell(row=rows["RB0"], column=16).value == 61
    assert ws.cell(row=rows["RB0"], column=17).value == 63
    assert ws.cell(row=rows["RB1"], column=16).value == 24
    assert ws.cell(row=rows["RB1"], column=17).value in ("", None)
    assert ws.cell(row=rows["RB0"], column=18).value == 55  # FantasyPros
    assert ws.cell(row=rows["RB2"], column=16).value in ("", None)
    # Rec$ formula follows the relocated control block.
    assert "$T$7" in str(ws["E2"].value)


def test_read_yahoo_values_and_latest_file(tmp_path):
    from fantasy_football.cli import _latest_yahoo_file, _read_yahoo_values

    d = tmp_path / "yahoo"
    d.mkdir()
    (d / "values.2026-07-10.csv").write_text("date,name,proj_value,avg_cost\n")  # empty
    (d / "values.2026-07-28.csv").write_text(
        "date,name,team_pos,proj_value,avg_cost,fp_value\n"
        "2026-07-28,Jahmyr Gibbs,DET - RB,61,63.2,61\n"
        "2026-07-28,Bo Nix,DEN - QB,21,,5\n")
    latest = _latest_yahoo_file(str(d))
    assert latest.endswith("values.2026-07-28.csv")
    vals = _read_yahoo_values(latest)
    assert vals["jahmyr gibbs"] == (61, 63, 61)
    assert vals["bo nix"] == (21, "", 5)
