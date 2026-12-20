"""WO-14 仿真测试：只检查形状与前提，不检查由示意参数决定的具体数值。"""
from __future__ import annotations

import math
import random

import pytest

import wo14_memes as w


def test_premises():
    assert 0 < w.RECOG < 1 and w.CAP_PER_BUCKET >= 1 and w.SLOTS >= 1
    assert 0 < w.P_ZERO < 1 and w.SD_LOG > 0 and w.N_PER_GROUP == 30
    assert w.FOLLOW < w.N_USERS and w.MEMORY >= 3


def test_spearman_basic():
    assert w.spearman([1, 2, 3, 4], [10, 20, 30, 40]) == pytest.approx(1.0)
    assert w.spearman([1, 2, 3, 4], [4, 3, 2, 1]) == pytest.approx(-1.0)


@pytest.mark.parametrize("seed", [1, 2])
def test_equal_quality_still_heavy_tailed(seed):
    r = w.meme_competition(seed, mu=0.1, equal_quality=True, steps=12000, n_users=200)
    mean_pop = 12000 / r["n_memes"]
    # 质量完全相同，最流行的模因仍远高于平均，前 1% 拿走远超 1% 的份额
    assert r["max_pop"] > 20 * mean_pop
    assert r["top_share"] > 0.1


def test_load_and_short_memory_weaken_quality_popularity_link():
    lo = [w.meme_competition(s, mu=0.1, memory=10, steps=15000, n_users=200)["spearman_q"]
          for s in (3, 4, 5)]
    hi = [w.meme_competition(s, mu=0.4, memory=3, steps=15000, n_users=200)["spearman_q"]
          for s in (3, 4, 5)]
    assert sum(hi) / 3 < sum(lo) / 3
    assert all(0 < x < 0.8 for x in lo + hi)


def test_entrant_exposure_bounds():
    for n in (0, 1, 5, 50):
        for others in (0, 2, 10):
            p = w.entrant_exposure(n, n_other_buckets=others)
            assert 0 < p <= 1


def test_copy_exposure_falls_with_crowding_and_breakeven_rises_with_lower_recognition():
    vals = [w.copy_vs_twist(n, 2)["copy"] for n in (2, 5, 20, 100)]
    assert all(a > b for a, b in zip(vals, vals[1:]))
    twists = {round(w.copy_vs_twist(n, 2)["twist"], 9) for n in (2, 5, 20, 100)}
    assert len(twists) == 1  # 变化版不受复刻条数影响
    b = [w.breakeven_copies(2, rec) for rec in (0.9, 0.7, 0.5, 0.3)]
    assert all(x is not None for x in b)
    assert b == sorted(b) and b[-1] > b[0]
    # 相似度上限越宽松，盈亏平衡越晚
    assert w.breakeven_copies(2, 0.5, cap=3) > w.breakeven_copies(2, 0.5, cap=1)


def test_adoption_count_zero_inflated():
    rng = random.Random(7)
    xs = [w.adoption_count(rng) for _ in range(4000)]
    share_zero = sum(1 for x in xs if x == 0) / len(xs)
    assert share_zero > w.P_ZERO
    assert max(xs) > 20 * (sum(xs) / len(xs))


def test_null_rejection_near_nominal_and_log_beats_mean():
    null = w.adoption_power(21, effect=1.0, reps=800)
    for k in ("mean_t", "log_t", "binary"):
        assert null[k] < 0.09
    real = [w.adoption_power(s, effect=10.0, reps=600) for s in (22, 23)]
    for r in real:
        assert r["log_t"] > r["mean_t"]
        assert r["log_t"] > r["binary"]
    # 每组 30 次发布时，即使作用是 3 倍，log 口径的功效仍不到一半
    mid = w.adoption_power(24, effect=3.0, reps=800)
    assert mid["log_t"] < 0.5
    assert not math.isnan(mid["ctrl_share_any"])
