"""Tests for auction valuation: k-means tiers, flex replacement, pricing."""

from __future__ import annotations

import datetime as dt

import pytest

from fantasy_football.db import create_db_engine, get_sessionmaker, init_db
from fantasy_football.models import Game, Player, PlayerGameStats, Season, Team, TeamGameStats
from fantasy_football.valuation import (
    LeagueConfig,
    ValueRow,
    _assign_prices,
    _replacement_values,
    boom_games,
    boom_rate,
    compute_values,
    kmeans_1d,
)


def test_kmeans_orders_tiers_high_to_low():
    values = [100, 98, 60, 58, 10, 8]
    tiers = kmeans_1d(values, 3)
    assert tiers[0] == 1 and tiers[1] == 1     # top cluster
    assert tiers[4] == 3 and tiers[5] == 3     # bottom cluster
    assert set(tiers) == {1, 2, 3}


def test_kmeans_clamps_k_to_distinct_values():
    assert kmeans_1d([5, 5, 5], 4) == [1, 1, 1]
    assert kmeans_1d([], 3) == []


def test_replacement_levels_account_for_flex():
    config = LeagueConfig(
        teams=1, budget=20,
        starters={"QB": 1, "RB": 2, "WR": 2, "TE": 1, "K": 1, "DST": 1},
        flex=1, bench=0,
    )
    by_position = {
        "RB": [{"basis_value": v, "position": "RB"} for v in [100, 90, 80, 70, 60]],
        "WR": [{"basis_value": v, "position": "WR"} for v in [50, 40, 30]],
        "TE": [{"basis_value": v, "position": "TE"} for v in [20, 10]],
    }
    repl = _replacement_values(by_position, config)
    # Best flex candidate is RB#3 (80), so RB replacement moves to rank 3 -> 70.
    assert repl["RB"] == 70
    assert repl["WR"] == 30
    assert repl["TE"] == 10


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

    # A spread of RBs so tiering and replacement have something to work with.
    for i, yds in enumerate([150, 120, 90, 60, 40, 20]):
        p = Player(full_name=f"RB{i}", position="RB", slug=f"rb{i}")
        session.add(p)
        session.flush()
        session.add(PlayerGameStats(player_id=p.id, game_id=game.id, team_id=gb.id,
                                    rush_yards=yds, rush_touchdowns=1 if i < 3 else 0))
    qb = Player(full_name="QB0", position="QB", slug="qb0")
    session.add(qb)
    session.flush()
    session.add(PlayerGameStats(player_id=qb.id, game_id=game.id, team_id=gb.id,
                                pass_yards=300, pass_touchdowns=3))
    session.add_all([
        TeamGameStats(team_id=gb.id, game_id=game.id, is_home=True,
                      points_allowed=10, yards_allowed=250, sacks=4, interceptions=2),
        TeamGameStats(team_id=chi.id, game_id=game.id, is_home=False,
                      points_allowed=20, yards_allowed=380, sacks=1),
    ])
    session.commit()


def test_compute_values_smoke(session):
    _seed(session)
    config = LeagueConfig(teams=1, budget=50)
    values = compute_values(session, year=2025, config=config)

    rbs = values["RB"]
    assert rbs, "expected RB rows"
    assert all(isinstance(r, ValueRow) for r in rbs)
    # Sorted by dollars descending, and every value is at least $1.
    assert rbs == sorted(rbs, key=lambda r: r.dollars, reverse=True)
    assert all(r.dollars >= 1 for r in rbs)
    # The best RB should be the most expensive and in tier 1.
    assert rbs[0].name == "RB0"
    assert rbs[0].tier == 1
    # With a single loaded season, the weighted 3yr average equals the total.
    assert rbs[0].w3yr == pytest.approx(rbs[0].total)
    # DST got valued too.
    assert values["DST"], "expected DST rows"


def test_active_filter_and_rookie_placeholder(session):
    _seed(session)
    # Mark only RB0/RB1 active, plus a rookie with no stats; RB2.. stay inactive.
    from fantasy_football.models import Player

    players = {p.slug: p for p in session.query(Player)}
    players["rb0"].active = True
    players["rb0"].current_team = "GB"
    players["rb1"].active = True
    players["rb1"].current_team = "CHI"
    rookie = Player(full_name="Rook Wide", position="WR", slug="rookie1",
                    active=True, current_team="GB", rookie_year=2025)
    session.add(rookie)
    session.commit()

    values = compute_values(session, year=2025, config=LeagueConfig(teams=1))  # active auto-on
    rb_names = {r.name for r in values["RB"]}
    assert rb_names == {"RB0", "RB1"}              # inactive RBs excluded
    wrs = values["WR"]
    rook = next(r for r in wrs if r.name == "Rook Wide")
    assert rook.is_rookie is True
    assert rook.dollars >= 1                        # placeholder priced at the floor
    assert rook.team == "GB"


def test_manual_tiers_reorder():
    from fantasy_football.valuation import assign_sized_tiers

    order = [f"k{i}" for i in range(20)]
    vals = [float(20 - i) for i in range(20)]  # smoothly descending, no big gaps
    base = assign_sized_tiers(order, vals, k=4)
    promoted = ["k19"] + [k for k in order if k != "k19"]
    pvals = [vals[19]] + [vals[i] for i in range(20) if i != 19]
    moved = assign_sized_tiers(promoted, pvals, k=4)
    assert moved["k19"] < base["k19"]  # promoting in the ranking improves the tier


def test_tiers_capped_at_max_size():
    import collections

    from fantasy_football.valuation import MAX_TIER_SIZE, assign_sized_tiers

    keys = [f"k{i}" for i in range(40)]
    vals = [float(40 - i) for i in range(40)]  # smoothly descending
    sizes = collections.Counter(assign_sized_tiers(keys, vals, k=8).values())
    top_tiers = sorted(sizes)[:-2]  # all but the bottom two
    assert all(sizes[t] <= MAX_TIER_SIZE for t in top_tiers)


def test_min_games_drops_one_game_spikes(session):
    _seed(session)
    # Every seeded player has exactly one 2025 game, so min_games=2 empties the
    # pool while min_games=1 keeps it - the in-season refresh uses 2.
    assert compute_values(session, year=2025, config=LeagueConfig(teams=1), min_games=1)["RB"]
    assert not compute_values(session, year=2025, config=LeagueConfig(teams=1), min_games=2)["RB"]


def test_min_games_keeps_named_roster_players(session):
    _seed(session)
    rows = compute_values(session, year=2025, config=LeagueConfig(teams=1), min_games=1)["RB"]
    name = rows[0].name
    # With min_games=2 the pool empties - unless the player is on the keep list
    # (the committed roster), which is how a rostered player with no games yet
    # stays visible in the app.
    kept = compute_values(session, year=2025, config=LeagueConfig(teams=1), min_games=2,
                          keep_names={name.lower()})["RB"]
    assert [r.name for r in kept] == [name]
    assert kept[0].team == rows[0].team


def test_boom_games_counts_twenty_point_games(session):
    _seed(session)
    booms = boom_games(session, 2025)
    # RB0: 150 yds + TD = 21.0 -> one boom game; RB1: 120 + TD = 18.0 -> none.
    assert booms["prb0"] == 1
    assert booms["prb1"] == 0          # played, never got there (present, not missing)
    values = compute_values(session, year=2025, config=LeagueConfig(teams=1, budget=50))
    by_name = {r.name: r for r in values["RB"]}
    assert by_name["RB0"].boom == 1 and by_name["RB1"].boom == 0
    assert all(r.boom == 0 for r in values["DST"])
    # Rate has a games floor so a short season is not an every-week ceiling.
    assert boom_rate(4, 4) == pytest.approx(0.5)
    assert boom_rate(8, 16) == pytest.approx(0.5)
    assert boom_rate(0, 16) == 0.0


def _priced(premium):
    ents = [
        {"key": "a", "position": "RB", "tier": 1, "vor": 100.0, "boom": 8, "games": 16},
        {"key": "b", "position": "RB", "tier": 2, "vor": 100.0, "boom": 0, "games": 16},
        {"key": "q", "position": "QB", "tier": 1, "vor": 100.0, "boom": 8, "games": 16},
    ]
    _assign_prices(ents, LeagueConfig(teams=1, budget=100, star_premium=premium),
                   tier_smoothing=0.5)
    return {e["key"]: e["dollars"] for e in ents}


def test_star_premium_tilts_the_curve_and_conserves_the_pool():
    flat = _priced(0.0)
    assert flat["a"] == pytest.approx(flat["b"]) == pytest.approx(flat["q"])
    tilted = _priced(1.0)
    # Same points over replacement; the back with 8 boom games in 16 is worth
    # 1 + 1.0 x 0.5 = 1.5x the share of the one with none.
    assert (tilted["a"] - 1) / (tilted["b"] - 1) == pytest.approx(1.5, abs=0.02)
    # QBs are left alone (the market cap handles them), so QB == the flat RB.
    assert tilted["q"] == pytest.approx(tilted["b"])
    # The premium redistributes dollars; it does not create them.
    assert sum(tilted.values()) == pytest.approx(sum(flat.values()), abs=0.3)
