import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pytest

from wo03_signal_leverage import (
    SIGNALS,
    DurationConfig,
    StagedConfig,
    ValueModelConfig,
    binom_sf,
    breakeven_neg_ratio,
    confounding_report,
    duration_bias_report,
    expected_reach,
    induced_reach_change,
    interventional_leverage,
    linear_slope_over_range,
    marginal_leverage_curve,
    net_score_change,
    ols,
    pearson,
    ranks,
    simulate_catalog,
    spearman,
    within_bucket_percentile,
)

CFG = StagedConfig()
QS = [round(0.02 + 0.0025 * i, 4) for i in range(33)]


# ---------- 工具函数 ----------

def test_ols_recovers_exact_linear_relation():
    X = [[x, x * x] for x in range(10)]
    y = [3.0 + 2.0 * x - 0.5 * x * x for x in range(10)]
    b = ols(X, y)
    assert b == pytest.approx([3.0, 2.0, -0.5], abs=1e-8)


def test_ols_rejects_singular_design():
    with pytest.raises(ValueError):
        ols([[1.0, 2.0], [2.0, 4.0], [3.0, 6.0]], [1.0, 2.0, 3.0])


def test_ranks_handle_ties_and_spearman_monotone():
    assert ranks([3.0, 1.0, 1.0]) == [3.0, 1.5, 1.5]
    assert spearman([1, 2, 3, 4], [10, 20, 25, 100]) == pytest.approx(1.0)
    assert pearson([1, 2, 3], [3, 2, 1]) == pytest.approx(-1.0)


def test_binom_sf_matches_exact_small_case_and_edges():
    # P(X >= 2), X ~ Bin(3, 0.5) = 4/8
    assert binom_sf(3, 0.5, 2) == pytest.approx(0.5)
    assert binom_sf(10, 0.3, 0) == 1.0
    assert binom_sf(10, 0.3, 11) == 0.0
    assert binom_sf(10, 0.0, 1) == 0.0


def test_binom_sf_normal_branch_close_to_mean():
    # 大 n 时 P(X >= 均值) 约 0.5
    assert binom_sf(100_000, 0.05, 5000) == pytest.approx(0.5, abs=0.01)


# ---------- A. 混杂 ----------

def test_value_config_validation():
    with pytest.raises(ValueError):
        ValueModelConfig(weights={"like": 1.0}).validate()


def test_catalog_shape_and_reproducible():
    cfg = ValueModelConfig()
    r1 = simulate_catalog(20, cfg, seed=1)
    r2 = simulate_catalog(20, cfg, seed=1)
    assert r1 == r2
    assert set(r1[0]["obs"]) == set(SIGNALS)
    assert all(0 <= r["obs"][k] <= 1 for r in r1 for k in SIGNALS)


def test_zero_weight_signal_has_no_interventional_leverage():
    cfg = ValueModelConfig()
    assert cfg.weights["comment"] == 0.0
    assert interventional_leverage("comment", cfg) == 0.0
    assert interventional_leverage("share", cfg) > interventional_leverage("like", cfg) > 0
    with pytest.raises(ValueError):
        interventional_leverage("save", cfg)


def test_zero_weight_signal_still_looks_strong_in_cross_section():
    rep = confounding_report(n_videos=1500, seed=3)
    uni = rep["univariate_corr"]
    # 零权重的 comment，横截面单变量相关仍很强，并且与真正有权重的信号相差不大
    assert uni["comment"] > 0.6
    assert uni["comment"] > min(uni[k] for k in SIGNALS if k != "comment") - 0.1


def test_multivariate_shrinks_but_does_not_order_by_weight():
    rep = confounding_report(n_videos=1500, seed=3)
    multi = rep["multivariate_std_coef"]
    uni = rep["univariate_corr"]
    # 控制其他观测信号后，零权重信号的系数明显缩小
    assert abs(multi["comment"]) < 0.5 * uni["comment"]
    # 但多元系数的顺序不等于权重顺序：like 权重是 complete 的 4 倍，标准化系数却更小
    cfg = ValueModelConfig()
    assert cfg.weights["like"] > cfg.weights["complete"]
    assert multi["like"] < multi["complete"]


def test_small_account_sample_cannot_separate_zero_weight_signal():
    # 60 条视频的账号：零权重信号多元系数的抽样波动很大，单次结果不足以判断"该信号没有杠杆"
    coefs = sorted(confounding_report(n_videos=60, seed=s)["multivariate_std_coef"]["comment"] for s in range(60))
    lo, hi = coefs[2], coefs[-3]
    assert hi - lo > 0.2


# ---------- B. 阈值局部杠杆 ----------

def test_expected_reach_monotone_and_bounded():
    vals = [expected_reach(q, CFG) for q in (0.0, 0.03, 0.05, 0.08, 1.0)]
    assert vals == sorted(vals)
    full = sum(CFG.first_batch * CFG.growth ** k for k in range(CFG.n_stages))
    assert vals[0] == pytest.approx(CFG.first_batch)
    assert vals[-1] == pytest.approx(full)


def test_marginal_leverage_peaks_near_threshold():
    curve = marginal_leverage_curve(QS, 0.0025, CFG)
    q_peak, peak = max(curve, key=lambda t: t[1])
    assert abs(q_peak - CFG.threshold) <= 0.005
    far_below = dict(curve)[0.03]
    far_above = dict(curve)[0.09]
    assert peak > 20 * far_below
    assert peak > 20 * far_above


def test_linear_average_slope_misstates_local_leverage():
    curve = dict(marginal_leverage_curve(QS, 0.0025, CFG))
    slope = linear_slope_over_range(QS, CFG)
    assert max(curve.values()) > 2 * slope        # 阈值附近被低估
    assert curve[0.03] < 0.1 * slope              # 远低于阈值处被高估


def test_staged_config_validation():
    with pytest.raises(ValueError):
        expected_reach(0.05, StagedConfig(threshold=0.0))
    with pytest.raises(ValueError):
        expected_reach(1.5, CFG)
    with pytest.raises(ValueError):
        marginal_leverage_curve([0.05], 0.0, CFG)


# ---------- C. 时长偏差 ----------

def test_duration_bias_raw_metrics_are_distorted():
    rep = duration_bias_report(n_videos=800, seed=5)
    # 完播率随时长下降，平均观看秒数随时长上升
    assert rep["spearman_duration_raw_completion"] < -0.5
    assert rep["spearman_duration_raw_avg_watch"] > 0.3
    # 桶内分位恢复按吸引力的排序，明显好于两种原始指标
    assert rep["spearman_appeal_bucket_completion"] > rep["spearman_appeal_raw_completion"] + 0.2
    assert rep["spearman_appeal_bucket_completion"] > rep["spearman_appeal_raw_avg_watch"] + 0.2


def test_within_bucket_percentile_range():
    rows = [{"duration": 10.0, "completion": c} for c in (0.1, 0.5, 0.9)] + [{"duration": 60.0, "completion": 0.05}]
    pct = within_bucket_percentile(rows, "completion")
    assert pct[:3] == pytest.approx([1 / 6, 0.5, 5 / 6])
    assert pct[3] == pytest.approx(0.5)


def test_duration_config_validation():
    with pytest.raises(ValueError):
        DurationConfig(durations=(0.0,)).validate()


# ---------- D. 诱导信号净杠杆 ----------

def test_net_score_and_breakeven():
    assert net_score_change(0.01, 1.0, 0.002, 5.0) == pytest.approx(0.0)
    assert breakeven_neg_ratio(1.0, 5.0) == pytest.approx(0.2)
    assert breakeven_neg_ratio(1.0, 0.0) == math.inf
    with pytest.raises(ValueError):
        net_score_change(0.01, -1.0, 0.0, 1.0)


def test_induced_gain_depends_on_distance_to_threshold():
    far = induced_reach_change(0.03, 0.004, 0.0, CFG)
    near = induced_reach_change(0.048, 0.004, 0.0, CFG)
    assert near > 50 * far
    # 负反馈抵消掉全部诱导增量时，曝光不变
    assert induced_reach_change(0.048, 0.004, 0.004, CFG) == pytest.approx(0.0)
