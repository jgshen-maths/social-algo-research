"""WO-09 仿真测试：只检查形状与前提，不检查由示意参数决定的具体数值。"""
from __future__ import annotations

import random

import pytest

import wo09_arousal as w


def test_break_even_premise():
    # 前提：hostile 在本圈层占比高时期望打分更高、圈外占比高时更低（由参数决定）
    p = w.break_even_in_share()
    assert 0.0 < p < 1.0
    assert w.expected_score(w.HOSTILE, 0.9) > w.expected_score(w.NEUTRAL, 0.9)
    assert w.expected_score(w.HOSTILE, 0.2) < w.expected_score(w.NEUTRAL, 0.2)
    # 批次本圈层占比递减，且跨过盈亏平衡点
    assert list(w.IN_SHARE) == sorted(w.IN_SHARE, reverse=True)
    assert w.IN_SHARE[0] > p > w.IN_SHARE[-1]


def test_binom_bounds():
    rng = random.Random(0)
    for n, p in ((10, 0.5), (100000, 0.3), (0, 0.4)):
        x = w._binom(rng, n, p)
        assert 0 <= x <= n


@pytest.mark.parametrize("seed", [1, 2])
def test_hostile_early_gain_late_loss(seed):
    neu = w.pass_rates(seed, w.NEUTRAL, n_items=600)
    hos = w.pass_rates(seed, w.HOSTILE, n_items=600)
    # 中性措辞在每一批都约一半通过（截停线就是它的期望打分）
    assert all(0.35 < x < 0.65 for x in neu)
    # 形状：本圈层占比高的第 1 批 hostile 更容易通过，圈外占比高的第 3、4 批几乎都被截停
    assert hos[0] > neu[0] + 0.1
    assert hos[2] < 0.1 and hos[3] < 0.1
    prof_n = w.reach_profile(seed, w.NEUTRAL, n_items=600)
    prof_h = w.reach_profile(seed, w.HOSTILE, n_items=600)
    assert prof_h[1] > prof_n[1]          # 早期更常进入第 2 批
    assert prof_h[3] < prof_n[3]          # 但更少到达最远的第 4 批


def test_ols_recovers_known_slope():
    rng = random.Random(3)
    X, y = [], []
    for _ in range(500):
        a, b = rng.gauss(0, 1), rng.gauss(0, 1)
        X.append([a, b])
        y.append(1.0 + 2.0 * a - 0.5 * b + rng.gauss(0, 0.1))
    coef = w.ols(X, y)
    assert abs(coef[0] - 1.0) < 0.05 and abs(coef[1] - 2.0) < 0.05 and abs(coef[2] + 0.5) < 0.05


@pytest.mark.parametrize("seed", [1, 2])
def test_estimator_ordering(seed):
    e = w.estimates(seed, n=1500, ab_pairs=200)
    # 形状：不控制话题的估计远大于真实作用；控制话题后仍含平台放大；控制观看数或随机 A/B 才接近每次观看的作用
    assert e["naive"] > 5 * e["topic"]
    assert e["topic"] > 1.8 * w.BETA
    assert abs(e["per_view"] - w.BETA) < 0.02
    assert abs(e["ab"] - w.BETA) < 0.02


@pytest.mark.parametrize("seed", [1, 2])
def test_chasing_noise_vs_rule(seed):
    chase0 = w.summarize(w.chase_noise(seed, 0.0, n_creators=200))
    rule0 = w.summarize(w.decision_rule(seed, 0.0, n_creators=200))
    # 形状：没有真实优势时，追逐噪声的创作者四散漂移；决策规则基本不误调
    assert chase0["sd"] > 0.15
    assert chase0["share_above_half"] > 0.2
    assert rule0["share_above_half"] < 0.08
    # 有真实优势时，追逐噪声的创作者平均向激愤措辞漂移
    chase_pos = w.summarize(w.chase_noise(seed, 0.2, n_creators=200))
    assert chase_pos["mean"] > chase0["mean"]
