"""WO-13 仿真测试：只检查形状与前提，不检查由示意参数决定的具体数值。"""
from __future__ import annotations

import pytest

import wo13_folk_theories as w


def test_premises():
    assert w.WINDOW == 60 and w.FLOP_PCT == 20.0
    assert 0 < w.RHO_A < 1 and w.SIGMA_A > 0
    assert 0 < w.RESTRICT_FACTOR < w.DECLINE_FACTOR < 1
    assert w.SD_NONFOLLOWER > w.SD_FOLLOWER
    assert w.RECENT + w.BASELINE < w.RESTRICT_AT < w.N_VIDEOS_B - 10
    assert w.SD_SNAPSHOT < w.SD_VIDEO and w.SNAPSHOTS > 1
    assert w.N_PER_GROUP % w.PEEK_EVERY == 0


def test_percentile_in_window():
    vals = list(range(60))
    assert w.percentile_in_window(vals, 59) == 100.0
    vals = list(range(59, -1, -1))
    assert w.percentile_in_window(vals, 59) == 0.0


@pytest.mark.parametrize("seed", [1, 2])
def test_null_rescue_looks_effective_but_randomized_diff_is_small(seed):
    r = w.flop_rescue(seed, true_effect=0.0, n_accounts=15)
    # 补救毫无作用，下一条仍大多比扑街那条好，平均百分位回到中间附近
    assert r["naive_share_next_better"] > 0.75
    assert r["naive_mean_next_pct"] > 35.0 > r["naive_mean_flop_pct"]
    # 随机对照下两组差接近 0
    assert abs(r["rand_diff_pct"]) < 6.0


def test_real_rescue_effect_shows_up_in_randomized_diff():
    null = w.flop_rescue(3, true_effect=0.0, n_accounts=20)
    real = w.flop_rescue(3, true_effect=0.5, n_accounts=20)
    assert real["rand_diff_pct"] > null["rand_diff_pct"] + 5.0


@pytest.mark.parametrize("seed", [1, 2])
def test_shadowban_alarm_rules(seed):
    r = w.shadowban_alarms(seed, n_accounts=40)
    # 什么都没发生时，只看总观看的规则也会报警
    assert r["false_alarms_per100_raw"] > 1.0
    # 安慰剂校准后的拆分规则误报明显更少
    assert r["false_alarms_per100_split_calibrated"] < 0.5 * r["false_alarms_per100_raw"]
    # 只看总观看的规则把受众整体下降大多当作限流；拆分规则大多不会
    assert r["decline_detect10_raw"] > 0.6
    assert r["decline_detect10_split"] < 0.5 * r["decline_detect10_raw"]
    assert r["decline_detect10_split_calibrated"] < 0.2
    # 真实的推荐侧受限，拆分规则仍能在 10 条内大多发现
    assert r["restriction_detect10_split"] > 0.8
    assert r["restriction_detect10_split_calibrated"] > 0.5


@pytest.mark.parametrize("seed", [1, 2])
def test_pseudoreplication_inflates_false_positives(seed):
    r = w.pseudoreplication(seed, n_reps=80)
    assert r["reject_pooled"] > 0.5
    assert r["reject_account"] < 0.12


def test_account_level_test_has_power_for_large_effect():
    r = w.pseudoreplication(5, n_reps=80, side_effect=1.5)
    assert r["reject_account"] > 0.7


@pytest.mark.parametrize("seed", [1, 2])
def test_multiple_testing_and_peeking(seed):
    r = w.multiple_testing(seed, n_reps=600)
    assert abs(r["fpr_single"] - 0.05) < 0.02
    assert r["fpr_peeking"] > r["fpr_single"] + 0.05
    # 与 1 − 0.95^5 ≈ 0.226 的算术一致
    assert abs(r["any_single"] - (1 - 0.95 ** w.N_TACTICS)) < 0.05
    assert r["any_peeking"] > r["any_single"]
    assert r["any_holm"] < 0.08
