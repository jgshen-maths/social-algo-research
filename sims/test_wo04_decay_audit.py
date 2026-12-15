import math
import random
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from wo04_decay_audit import (
    LifecycleConfig,
    audit_power,
    baseline_excluding_top,
    cliff_index,
    decline_test,
    design_effect,
    effective_sample,
    gated_lifecycle,
    lifecycle_catalog,
    ols,
    poisson,
    regression_to_mean_report,
    share_within,
    smooth_lifecycle,
    spearman,
    t_crit_975,
)

# ---------------- 小工具 ----------------


def test_poisson_mean_close():
    rng = random.Random(0)
    for lam in (3.0, 80.0):
        xs = [poisson(rng, lam) for _ in range(4000)]
        assert abs(statistics.fmean(xs) - lam) < 0.05 * lam + 0.2


def test_ols_recovers_line():
    a, b = ols([0, 1, 2, 3], [1, 3, 5, 7])
    assert abs(a - 1) < 1e-9 and abs(b - 2) < 1e-9


def test_t_crit_reasonable():
    assert abs(t_crit_975(18) - 2.101) < 0.01
    assert abs(t_crit_975(78) - 1.991) < 0.01


def test_spearman_monotone():
    assert spearman([1, 2, 3, 4], [10, 20, 30, 40]) == 1.0


# ---------------- A. 分段衰减（H1） ----------------


def test_failed_first_batch_has_no_big_cliff():
    cfg = LifecycleConfig()
    res = gated_lifecycle(0.02, cfg, random.Random(3))
    assert res["levels_passed"] == 0
    assert res["rec_end_h"] == cfg.first_window_h


def test_gated_cliff_far_exceeds_smooth_powerlaw():
    cfg = LifecycleConfig()
    rng = random.Random(7)
    gated = []
    while len(gated) < 15:
        res = gated_lifecycle(rng.uniform(0.055, 0.09), cfg, rng)
        if res["levels_passed"] >= 2:
            gated.append(cliff_index(res["hourly"])[0])
    smooth = [cliff_index(smooth_lifecycle(20000, th, 6.0, cfg.horizon_h, random.Random(s)))[0]
              for th in (0.2, 0.4, 0.6) for s in range(5)]
    # 形状结论：分段序列的最小超额下降仍远大于平滑幂律的最大值
    assert min(gated) > 2.0
    assert max(smooth) < 1.0


def test_cliff_located_at_end_of_recommendation():
    cfg = LifecycleConfig()
    rng = random.Random(11)
    checked = 0
    while checked < 10:
        res = gated_lifecycle(rng.uniform(0.055, 0.09), cfg, rng)
        if res["levels_passed"] < 2 or res["rec_end_h"] >= cfg.horizon_h - 12:
            continue
        _, where = cliff_index(res["hourly"])
        assert abs(where - res["rec_end_h"]) <= 6.0
        checked += 1


def test_levels_track_engagement_rate():
    cat = lifecycle_catalog(150, LifecycleConfig(), seed=5)
    rho = spearman([c["p"] for c in cat], [c["levels_passed"] for c in cat])
    assert rho > 0.5


def test_most_views_arrive_early_for_gated():
    cfg = LifecycleConfig()
    res = gated_lifecycle(0.07, cfg, random.Random(2))
    assert share_within(res["hourly"], 5 * 24) > 0.8


def test_catalog_deterministic():
    a = lifecycle_catalog(20, LifecycleConfig(), seed=9)
    b = lifecycle_catalog(20, LifecycleConfig(), seed=9)
    assert [x["total"] for x in a] == [x["total"] for x in b]


# ---------------- B. 回归均值（H2） ----------------


def test_baseline_excludes_top_share():
    base = baseline_excluding_top([float(i) for i in range(30)])
    assert len(base) == 27 and max(base) == 26.0


def test_after_hit_looks_like_decay_without_any_change():
    rep = regression_to_mean_report(n_accounts=60, sigma=1.0, seed=44)
    assert rep["accounts_used"] >= 50
    assert rep["mean_after_over_hit"] < 0.35          # 相对爆款像"断崖"
    assert 0.85 < rep["median_after_over_base"] < 1.3  # 相对基线基本没变


def test_decision_rule_rarely_false_alarms():
    for sigma in (0.6, 1.0):
        rep = regression_to_mean_report(n_accounts=80, sigma=sigma, seed=45)
        assert rep["flag_rate"] <= 0.05


def test_power_depends_on_dispersion():
    low = regression_to_mean_report(n_accounts=80, sigma=0.6, true_drop_log=math.log(0.5), seed=46)
    high = regression_to_mean_report(n_accounts=80, sigma=1.0, true_drop_log=math.log(0.5), seed=46)
    assert low["flag_rate"] > 0.6
    assert high["flag_rate"] < 0.5
    assert low["flag_rate"] - high["flag_rate"] > 0.25


def test_decline_test_detects_obvious_drop():
    rng = random.Random(1)
    base = [math.exp(rng.gauss(8, 0.3)) for _ in range(30)]
    after = [math.exp(rng.gauss(8 + math.log(0.3), 0.3)) for _ in range(20)]
    flagged, lo, hi = decline_test(base, after, random.Random(2))
    assert flagged and hi < 1.0 and lo < hi


# ---------------- C. 审计功效（H4） ----------------


def test_more_bots_beats_more_videos_at_fixed_total():
    few_bots = audit_power(10, 1000, reps=300)
    many_bots = audit_power(40, 250, reps=300)
    assert many_bots - few_bots > 0.25


def test_power_rises_with_bots():
    powers = [audit_power(n, 20000 // n, reps=200) for n in (10, 20, 40, 80)]
    assert all(b >= a - 0.05 for a, b in zip(powers, powers[1:]))
    assert powers[-1] > 0.85


def test_design_effect_formula():
    assert design_effect(1, 0.3, 0.08) == 1.0
    icc = 0.08 ** 2 / (0.08 ** 2 + 0.21)
    assert abs(design_effect(101, 0.3, 0.08) - (1 + 100 * icc)) < 1e-12
    # 每号视频数趋于无穷时，有效样本量的上限约为 账号数 / ICC
    assert effective_sample(20, 100000, 0.3, 0.08) < 20 / icc + 1


def test_no_between_bot_variance_means_videos_count_fully():
    assert design_effect(500, 0.3, 0.0) == 1.0
    assert abs(effective_sample(10, 500, 0.3, 0.0) - 5000) < 1e-9


def test_cliff_threshold_robust_to_daily_windows():
    """S-01 的 ln 3 门槛在按天记录时仍能区分分段与平滑。"""
    cfg = LifecycleConfig()
    rng = random.Random(7)
    gated = []
    while len(gated) < 20:
        res = gated_lifecycle(rng.uniform(0.055, 0.09), cfg, rng)
        if res["levels_passed"] >= 2:
            gated.append(cliff_index(res["hourly"], width=24)[0])
    smooth = [cliff_index(smooth_lifecycle(20000, th, 6.0, cfg.horizon_h, random.Random(s)), width=24)[0]
              for th in (0.2, 0.4, 0.6) for s in range(5)]
    assert min(gated) > math.log(3)
    assert max(smooth) < math.log(3)
