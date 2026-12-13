import math
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pytest

from wo02_diffusion import (
    StagedConfig,
    branching_ratio,
    compare_networks,
    first_stage_cut_rate,
    pass_probability,
    recurrence_curve,
    recurrence_expectation,
    ring_lattice,
    rewire_degree_preserving,
    run_staged,
    sir_final_fraction,
    staged_algo_views_per_engagement,
    threshold_spread,
)

CFG = StagedConfig()


# ---------- A. 分批试投 ----------

def test_staged_config_validation():
    with pytest.raises(ValueError):
        StagedConfig(threshold=0).validate()
    with pytest.raises(ValueError):
        StagedConfig(growth=0.5).validate()
    with pytest.raises(ValueError):
        run_staged(1.5, CFG, random.Random(0))


def test_zero_and_full_engagement_are_deterministic():
    rng = random.Random(0)
    assert run_staged(0.0, CFG, rng) == (CFG.first_batch, 0)
    views, stages = run_staged(1.0, CFG, rng)
    assert stages == CFG.n_stages
    expected = sum(round(CFG.first_batch * CFG.growth ** k) for k in range(CFG.n_stages))
    assert views == expected


def test_pass_probability_is_monotone_in_quality():
    ps = [pass_probability(q, CFG, trials=600, seed=11) for q in (0.03, 0.05, 0.07, 0.09)]
    assert all(a <= b + 0.02 for a, b in zip(ps, ps[1:]))
    assert ps[0] < 0.01 and ps[-1] > 0.95


def test_tipping_is_steep_around_threshold():
    # 真实互动率从阈值下 20% 到阈值上 40%，引爆概率从近 0 跳到大多数
    low = pass_probability(0.04, CFG, trials=600, seed=5)
    high = pass_probability(0.07, CFG, trials=600, seed=5)
    assert low < 0.02 and high > 0.8


def test_larger_first_batch_reduces_false_cuts():
    rates = [first_stage_cut_rate(0.06, StagedConfig(first_batch=fb), trials=1500, seed=3)
             for fb in (50, 200, 800)]
    assert rates[0] > rates[1] > rates[2]
    assert rates[0] > 0.3 and rates[2] < 0.15


# ---------- B. 分支比 ----------

def test_branching_ratio_decomposition():
    b = branching_ratio(0.06, 0.5, 0.0)
    assert b["n_social"] == pytest.approx(0.03)
    assert b["expected_total_per_seed"] == pytest.approx(1 / 0.97)
    with pytest.raises(ValueError):
        branching_ratio(-0.1, 0.5, 0.0)


def test_algo_reinjection_is_a_step_in_quality():
    # 低于阈值时推荐追加为 0，高于阈值时折算的分支比等于扩大倍数，与 q 无关
    below = staged_algo_views_per_engagement(0.04, CFG)
    above = staged_algo_views_per_engagement(0.06, CFG)
    assert below == 0.0
    assert branching_ratio(0.06, 0.5, above)["n_algo"] == pytest.approx(CFG.growth)
    assert math.isinf(branching_ratio(0.06, 0.5, above)["expected_total_per_seed"])


# ---------- C. 复杂传染 ----------

def test_ring_lattice_degrees():
    g = ring_lattice(50, 6)
    assert all(len(s) == 6 for s in g)
    with pytest.raises(ValueError):
        ring_lattice(10, 3)


def test_rewiring_preserves_degree_and_has_no_self_loops():
    g = ring_lattice(100, 6)
    r = rewire_degree_preserving(g, swaps=600, rng=random.Random(1))
    assert [len(s) for s in r] == [len(s) for s in g]
    assert all(i not in r[i] for i in range(len(r)))
    assert all(i in r[j] for i in range(len(r)) for j in r[i])  # 无向
    assert r != g


def test_simple_contagion_faster_on_random_network():
    out = compare_networks(n=300, k=6, theta=1, trials=5, seed=2)
    assert out["lattice_reach"] == pytest.approx(1.0)
    assert out["random_reach"] > 0.99
    assert out["random_steps"] < out["lattice_steps"] / 5


def test_complex_contagion_spreads_farther_on_clustered_network():
    out = compare_networks(n=300, k=6, theta=2, trials=5, seed=2)
    assert out["lattice_reach"] == pytest.approx(1.0)
    assert out["random_reach"] < 0.2


def test_threshold_spread_respects_theta():
    g = ring_lattice(30, 2)  # 一条环，每个节点 2 个邻居
    reach, _ = threshold_spread(g, {0}, theta=2)
    assert reach == pytest.approx(1 / 30)


# ---------- D. 回捞 ----------

def test_sir_final_fraction_known_values():
    assert sir_final_fraction(0.9) == 0.0
    z = sir_final_fraction(2.0)
    assert z == pytest.approx(1 - math.exp(-2 * z), abs=1e-9)
    assert z == pytest.approx(0.7968, abs=1e-3)


def test_recurrence_is_inverted_u():
    rs = [0.8, 0.95, 1.05, 1.2, 1.5, 2.0, 3.0, 5.0]
    curve = recurrence_curve(rs)
    b1 = [c[1] for c in curve]
    er = [c[2] for c in curve]
    assert all(a <= b for a, b in zip(b1, b1[1:]))          # 首轮规模单调上升
    peak = max(range(len(er)), key=er.__getitem__)
    assert 0 < peak < len(er) - 1                             # 峰值在内部
    assert er[peak] > 3 * er[0] and er[peak] > 3 * er[-1]


def test_exhausted_pool_kills_second_burst():
    e = recurrence_expectation(5.0)
    assert e["r2"] < 1
    assert e["p_copy"] > 0.99
