"""WO-10 仿真测试：只检查形状与前提，不检查由示意参数决定的具体数值。"""
from __future__ import annotations

import random

import pytest

import wo10_comments as w


def test_premises():
    assert 0 < w.BASE < 1 and 0 < w.PIN_FACTOR < 1 and 0 < w.HIDE_P <= 1
    assert w.EARLY_WINDOW < w.N_COMMENTS and w.K_VISIBLE <= w.EARLY_WINDOW
    assert w.ELASTICITY_IG < w.ELASTICITY_TT < 1.0


def test_section_bounds():
    rng = random.Random(0)
    for mode in ("none", "pin", "early"):
        x = w.simulate_section(rng, mode)
        assert 0.0 <= x <= 1.0


@pytest.mark.parametrize("seed", [1, 2])
def test_early_handling_needs_contagion(seed):
    # 形状：有感染时，只处理最早一段评论也降低之后未处理评论的不友善占比
    none_c = w.later_toxic_mean(seed, "none", gamma=w.GAMMA, n_videos=1500)
    early_c = w.later_toxic_mean(seed, "early", gamma=w.GAMMA, n_videos=1500)
    assert early_c < none_c - 0.004
    # 没有感染时，这一作用消失（差别在噪声范围内）
    none_0 = w.later_toxic_mean(seed, "none", gamma=0.0, n_videos=1500)
    early_0 = w.later_toxic_mean(seed, "early", gamma=0.0, n_videos=1500)
    assert abs(early_0 - none_0) < 0.003
    # 置顶规则在两种情形下都降低（由 PIN_FACTOR 直接决定，只作前提检查）
    assert w.later_toxic_mean(seed, "pin", gamma=0.0, n_videos=1500) < none_0


@pytest.mark.parametrize("seed", [1, 2])
def test_reply_counts_inflate(seed):
    est = w.reply_estimates(seed, n_videos=300)
    # 形状：总评论数 > 去掉创作者回复 > 去重人数；去重人数接近真实作用
    assert est["total"] > est["non_creator"] > est["unique"]
    assert est["total"] > 3 * w.TAU_UNIQUE
    assert abs(est["unique"] - w.TAU_UNIQUE) < 0.06


@pytest.mark.parametrize("seed", [1, 2])
def test_ratio_confounded_by_reach(seed):
    ig = w.ratio_estimates(seed, w.ELASTICITY_IG, n_videos=1600)
    tt = w.ratio_estimates(seed, w.ELASTICITY_TT, n_videos=1600)
    for est in (ig, tt):
        # 控制点赞后的系数接近直接作用；总作用大于直接作用
        assert abs(est["residual"] - w.TAU_COMMENT) < 0.08
        assert est["total"] > est["residual"]
        # 评论 / 点赞比的组间差小于直接作用
        assert est["ratio"] < est["residual"]
    # 弹性较低（Instagram 设定）时评论 / 点赞比的组间差与直接作用方向相反
    assert ig["ratio"] < 0 < w.TAU_COMMENT
    # 同一处理在两种弹性下给出不同的比值差，比值不能跨平台直接比较
    assert tt["ratio"] > ig["ratio"]


def test_ratio_unbiased_without_reach_effect():
    # 处理不改变点赞时，比值差与直接作用一致（前提检查）
    est = w.ratio_estimates(3, w.ELASTICITY_IG, tau_like=0.0, n_videos=2000)
    assert abs(est["ratio"] - w.TAU_COMMENT) < 0.08
