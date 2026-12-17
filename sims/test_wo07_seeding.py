"""WO-07 仿真测试：只检查形状与前提，不检查由示意参数决定的具体数值。"""
from __future__ import annotations

import random

import pytest

import wo07_seeding as w


@pytest.fixture(scope="module")
def simple_res():
    return w.compare_layouts(11, "simple", n_graphs=3, runs_per_graph=12)


@pytest.fixture(scope="module")
def complex_res():
    return w.compare_layouts(11, "complex", n_graphs=3, runs_per_graph=12)


@pytest.fixture(scope="module")
def complex_t2_res():
    return w.compare_layouts(11, "complex", theta=2, n_graphs=3, runs_per_graph=12)


def test_graph_structure():
    g = w.make_graph(random.Random(1))
    assert g.n == w.N_COMM * w.COMM_SIZE
    degs = sorted((g.degree(v) for v in range(g.n)), reverse=True)
    # 前提：存在明显的高连接节点，且多数人只有格子连接（约 6 条）
    assert degs[0] >= 3 * degs[g.n // 2]
    cross = sum(1 for v in range(g.n) for u in g.adj[v] if g.comm[u] != g.comm[v]) / 2
    within = sum(1 for v in range(g.n) for u in g.adj[v] if g.comm[u] == g.comm[v]) / 2
    assert cross < 0.25 * within


def test_seed_layouts_have_k_seeds():
    rng = random.Random(3)
    g = w.make_graph(rng)
    for s in w.STRATEGIES:
        seeds = w.choose_seeds(g, s, 8, rng)
        assert len(set(seeds)) == (16 if s == "random_2k" else 8)
    cl = w.cluster_seeds(g, 8, rng)
    assert len({g.comm[v] for v in cl}) == 1
    sp = w.choose_seeds(g, "spread", 8, rng)
    assert len({g.comm[v] for v in sp}) == 8


def test_simple_contagion_prefers_dispersed_reach(simple_res):
    m = simple_res.mean_share
    # 集中撒种在简单传染下最差（种子互相重复覆盖）
    assert m["cluster"] < m["random"]
    assert m["cluster"] < m["spread"]
    # 高连接、跨圈层与"多撒一倍随机种子"都明显好于随机 k 人
    for s in ("hub", "hub_spread", "bridge", "random_2k"):
        assert m[s] > 1.25 * m["random"], s


def test_few_more_random_seeds_match_hubs_in_simple(simple_res):
    m = simple_res.mean_share
    assert m["random_2k"] >= 0.8 * m["hub"]


def test_complex_contagion_punishes_dispersed_seeds(complex_res):
    m, c = complex_res.mean_share, complex_res.communities_reached
    assert m["spread"] < 0.05 and m["random"] < 0.05
    # 集中在一个社群里撒种能稳定饱和本社群
    assert c["cluster"] >= 0.9
    assert m["cluster"] > 5 * m["spread"]


def test_low_threshold_erases_layout_differences(complex_t2_res):
    m = complex_t2_res.mean_share
    for s in ("random_2k", "hub", "bridge", "cluster"):
        assert m[s] > 0.95, s


def test_bridge_width_enables_percolation():
    sweep = w.bridge_width_sweep(11, p_values=(0.1, 0.6), n_graphs=3, runs_per_graph=10)
    assert sweep[0.6] > sweep[0.1] + 0.5


def test_expected_rate_premise():
    # 前提检查（由设定直接决定）：匹配度相同时期望互动率不变
    assert w.expected_rate(0.3, 0.5) == pytest.approx(w.expected_rate(0.0, 0.5))
    assert w.expected_rate(0.3, 0.2) < w.expected_rate(0.3, 0.5) < w.expected_rate(0.3, 0.8)


def test_seed_audience_fit_pooled_vs_separated():
    none = w.batch_pass_prob(5, f=0.0, s_seed=0.5, reps=1500)
    lo = w.batch_pass_prob(5, f=0.3, s_seed=0.2, reps=1500)
    hi = w.batch_pass_prob(5, f=0.3, s_seed=0.8, reps=1500)
    assert lo < none - 0.1
    assert hi > none + 0.1
    sep_lo = w.batch_pass_prob(5, f=0.3, s_seed=0.2, mode="separated", reps=1500)
    sep_hi = w.batch_pass_prob(5, f=0.3, s_seed=0.8, mode="separated", reps=1500)
    assert sep_lo == pytest.approx(sep_hi, abs=1e-12)


def test_invalid_inputs():
    with pytest.raises(ValueError):
        w.compare_layouts(1, "other", n_graphs=1, runs_per_graph=1)
    with pytest.raises(ValueError):
        w.batch_pass_prob(1, f=0.3, s_seed=0.5, mode="other", reps=10)
