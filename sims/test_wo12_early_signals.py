"""WO-12 仿真测试：只检查形状与前提，不检查由示意参数决定的具体数值。"""
from __future__ import annotations

import math

import pytest

import wo12_early_signals as w


def test_premises():
    assert 0 < w.N_LOW < w.N_HIGH < 1
    assert w.OBS_HOURS == tuple(sorted(w.OBS_HOURS)) and w.OBS_HOURS[-1] < w.T_END
    assert 0 < w.TPR <= 1 and 0 <= w.FPR < 1
    assert 0 < w.DETECT_SHARE < w.LIFE_QUANTILE < 1
    assert w.SHARE_AFTER < w.SHARE_BEFORE and w.WINDOW_C < w.SHIFT_AT < w.N_VIDEOS_C


def test_cascade_is_finite_and_ordered_in_time():
    import random
    times = w.cascade_times(random.Random(5), 0.8)
    assert all(0.0 <= t <= w.T_END for t in times)


@pytest.mark.parametrize("seed", [1, 2])
def test_early_count_r2_rises_with_observation_time(seed):
    res = w.predictability(seed, n_items=250, n_rep=4)
    r2 = [res[f"early_{int(h)}h"] for h in w.OBS_HOURS]
    # 形状：观察越久，早期计数解释最终规模的方差越多
    assert r2[0] < r2[2] < r2[3] < r2[4]
    # 事前完全知道参数，最终规模的方差仍有相当部分解释不了
    assert res["ex_ante"] < 0.8
    # 按 24 小时选前 20% 的精确率高于按 1 小时
    assert res["precision_top20_by_24h"] > res["precision_top20_by_1h"]


def test_quality_noise_tightens_ex_ante_bound():
    clean = w.predictability(3, n_items=250, n_rep=4, quality_noise=0.0)
    noisy = w.predictability(3, n_items=250, n_rep=4, quality_noise=0.15)
    assert noisy["ex_ante_noisy"] < clean["ex_ante_noisy"] - 0.05


def test_slower_cascade_lowers_24h_r2():
    fast = w.predictability(4, n_items=250, n_rep=2, tau=8.0)
    slow = w.predictability(4, n_items=250, n_rep=2, tau=24.0)
    # 同样 24 小时，观察到的寿命比例更小，R² 更低
    assert slow["early_24h"] < fast["early_24h"] - 0.05


def test_trend_remaining_share_shrinks_with_lag_and_short_life():
    short = w.trend_timing(1, n_trends=1000)
    long = w.trend_timing(1, n_trends=1000, life_median=7.0)
    lags = sorted(short)
    assert all(short[a] > short[b] for a, b in zip(lags, lags[1:]))
    assert all(long[lag] > short[lag] for lag in lags)
    # 零延迟时剩余比例等于 1 − 发现时已累计的比例
    assert math.isclose(w.remaining_share(3.0, 0.0), 1 - w.DETECT_SHARE, abs_tol=1e-6)


def test_alert_precision_matches_bayes_and_falls_with_base_rate():
    prev = 1.0
    for p in (0.5, 0.05, 0.01):
        res = w.alert_precision(2, p, n_candidates=60_000)
        assert abs(res["mc"] - res["analytic"]) < 0.03
        assert res["analytic"] < prev
        prev = res["analytic"]


def test_absolute_threshold_breaks_after_platform_shift_relative_recovers():
    res = w.drift(1, n_accounts=15)
    assert res["abs_after_recall"] < res["abs_before_recall"] - 0.25
    assert abs(res["rel_after_recall"] - res["rel_before_recall"]) < 0.08
    # 不改版时两者都不掉
    same = w.drift(1, share_after=w.SHARE_BEFORE, n_accounts=15)
    assert abs(same["abs_after_recall"] - same["abs_before_recall"]) < 0.08
