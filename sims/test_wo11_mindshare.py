"""WO-11 仿真测试：只检查形状与前提，不检查由示意参数决定的具体数值。"""
from __future__ import annotations

import pytest

import wo11_mindshare as w


def test_premises():
    assert 0 <= w.RHO < 1 and 0 < w.FOLLOW_RATE < 1
    assert 0 < w.FOLLOWER_DELIVERY <= 1 and 0 < w.NEW_FOLLOWER_AFFINITY <= 1
    assert w.WINDOW < w.FAR_START < w.FAR_END
    assert w.MASSED[-1] < w.SPACED[-1] and len(w.MASSED) == len(w.SPACED)
    assert 0 < w.HOLDOUT < 1 and w.TAU > 0


@pytest.mark.parametrize("seed", [1, 2])
def test_long_baseline_overstates_hit_effect(seed):
    # 形状：潜在状态有延续性时，与远期基线比会把"本来就在高位"误当作爆款抬升了基线
    est = w.hit_estimates(seed, rho=w.RHO, follow_effect=False, n_accounts=15)
    assert est["long_baseline"] > 0.15
    # 对称窗口在没有任何因果作用时接近 0
    assert abs(est["symmetric"]) < 0.06
    # 潜在状态没有延续性时，远期基线差也接近 0
    est0 = w.hit_estimates(seed, rho=0.0, follow_effect=False, n_accounts=15)
    assert abs(est0["long_baseline"]) < 0.06


def test_follower_channel_is_small_and_scales_with_delivery():
    est = w.hit_estimates(3, follow_effect=True, n_accounts=5)
    # 粉丝通道是设定的算术结果：远小于远期基线差带来的假象
    assert 0 < est["channel"] < 0.05
    old = w.FOLLOWER_DELIVERY
    try:
        w.FOLLOWER_DELIVERY = old * 3
        bigger = w.hit_estimates(3, follow_effect=True, n_accounts=5)["channel"]
    finally:
        w.FOLLOWER_DELIVERY = old
    assert bigger > est["channel"] * 2


def test_spacing_needs_gain():
    tab = w.spacing_table(w.GAIN)
    for lag, (massed, spaced) in tab.items():
        assert spaced > massed
    # 间隔越长差别越大（按比值）
    assert tab[28.0][1] / max(tab[28.0][0], 1e-12) > tab[1.0][1] / tab[1.0][0]
    flat = w.spacing_table(0.0)
    for massed, spaced in flat.values():
        assert abs(spaced - massed) < 1e-9


@pytest.mark.parametrize("seed", [1, 2])
def test_naive_exposed_comparison_overstates(seed):
    est = w.measurement_estimates(seed, beta=w.BETA, n=60000)
    assert est["naive"] > 3 * est["truth_delivered"]
    # 随机留出除以送达率后接近对被送达者的真实作用（容差取抽样误差的数倍）
    assert abs(est["holdout_per_delivered"] - est["truth_delivered"]) < 3.0
    # 不按亲近度送达时，naive 与真实作用一致
    flat = w.measurement_estimates(seed, beta=0.0, n=60000)
    assert abs(flat["naive"] - flat["truth"]) < 1.5
