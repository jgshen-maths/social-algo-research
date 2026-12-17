"""WO-08 仿真测试：只检查形状与前提，不检查由示意参数决定的具体数值。"""
from __future__ import annotations

import random

import pytest

import wo08_breakout as w


def test_graph_structure():
    g = w.make_graph(random.Random(1))
    assert g.n == w.N_COMM * w.COMM_SIZE
    cross = sum(1 for v in range(g.n) for u in g.adj[v] if g.comm[u] != g.comm[v]) / 2
    within = sum(1 for v in range(g.n) for u in g.adj[v] if g.comm[u] == g.comm[v]) / 2
    assert cross < 0.05 * within          # 前提：社群之间连接稀疏
    g0 = w.make_graph(random.Random(1), p_cross=0.0)
    assert all(g0.comm[u] == g0.comm[v] for v in range(g0.n) for u in g0.adj[v])


def test_auc_basic():
    assert w.auc([3, 4], [1, 2]) == 1.0
    assert w.auc([1, 2], [3, 4]) == 0.0
    assert w.auc([1], [1]) == 0.5


def test_complex_contagion_needs_two_sources():
    # 前提：阈值 2、没有推荐曝光、没有跨社群连接时，复杂传染出不了种子社群
    rng = random.Random(5)
    g = w.make_graph(rng, p_cross=0.0)
    c = w.run_cascade(g, rng, "complex", q=0.0, a=1.0, r_explore=0.0, seed_comm=2)
    assert {g.comm[v] for v in c.adopters_in_order} == {2}
    assert c.final_size == w.COMM_SIZE    # 高聚类格子里阈值 2 会饱和本社群


@pytest.fixture(scope="module")
def pred():
    return {r: [w.predictability(s, r_explore=r, n_graphs=2, memes_per_graph=100) for s in (1, 2)]
            for r in (0.0, 0.5)}


def test_community_diversity_predicts_without_exploration(pred):
    # 推演 A：只有网络传播时，前 50 名采纳者的社群数能区分破圈内容（Weng 等的方向）
    for r in pred[0.0]:
        assert r["n_comm"] > 0.75
        assert r["mean_ncomm_viral"] > r["mean_ncomm_other"] + 1.0


def test_exploration_erodes_community_signal(pred):
    # 推演 A：推荐曝光多时，早期社群数的区分力明显下降
    for lo, hi in zip(pred[0.0], pred[0.5]):
        assert hi["n_comm"] < lo["n_comm"] - 0.2
        assert hi["n_comm"] < 0.65


@pytest.fixture(scope="module")
def target():
    return {k: [w.targeting(s, k) for s in (1, 2)]
            for k in ("simple", "complex")}


def test_clustered_exposure_matters_for_complex(target):
    # 推演 A2：参与型（阈值 2）内容只有推荐曝光集中在相邻兴趣圈时才能渗透多个社群
    for r in target["complex"]:
        assert r["clustered_pen"] > r["random_pen"] + 2.0
        assert r["random_pen"] < 2.0


def test_landing_matters_little_for_simple(target):
    # 推演 A2：被动观看式内容两种落点的渗透社群数相差在 2 倍以内（近临界时波动大，只看比值），
    # 远小于参与型内容的差距
    for rs, rc in zip(target["simple"], target["complex"]):
        ratio_s = rs["clustered_pen"] / max(rs["random_pen"], 0.1)
        ratio_c = rc["clustered_pen"] / max(rc["random_pen"], 0.1)
        assert 0.5 <= ratio_s <= 2.0
        assert ratio_c > 2.5 * ratio_s


def test_viral_first_is_high_without_spillover():
    # 推演 B：没有真实溢出时，上榜歌曲中"先在平台 A 爆"的比例仍然很高
    for s in (1, 2):
        r = w.spillover(s, 0.0)
        assert r["viral_first"] > 0.6
        assert r["naive_gap"] > 0.3
        assert abs(r["holdout_gap"]) < 0.015


def test_holdout_detects_true_spillover():
    # 推演 B：有真实溢出时，随机留出组的差异为正，且读法 viral_first 与无溢出时难以区分
    for s in (1, 2):
        r0, r1 = w.spillover(s, 0.0), w.spillover(s, 0.3)
        assert r1["holdout_gap"] > r0["holdout_gap"] + 0.01
        assert abs(r1["viral_first"] - r0["viral_first"]) < 0.1


def test_estimand_premise():
    # 推演 B2：符号相反由设定决定，只做前提检查
    r = w.estimand_example(1)
    assert r["unweighted_log"] > 0 > r["weighted_prop"]
    assert r["head_share"] > 0.5
