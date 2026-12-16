import math
import random
import statistics
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))

from wo05_segments import (
    SEGMENT_ORDER,
    THRESHOLDS_28D,
    PopulationConfig,
    User,
    classify_counts,
    cohen_kappa,
    comment_composition,
    make_population,
    max_share_swing,
    overrepresentation,
    poisson,
    retest_curve,
    shares_of,
    test_retest as run_test_retest,
    threshold_sensitivity,
    top_share,
    total_variation,
    true_segment,
)

ENUM = Path(__file__).resolve().parent.parent / "contracts" / "SEGMENT_ENUM.yaml"

# ---------------- 小工具 ----------------


def test_poisson_mean_close():
    rng = random.Random(0)
    for lam in (2.0, 60.0):
        xs = [poisson(rng, lam) for _ in range(4000)]
        assert abs(statistics.fmean(xs) - lam) < 0.05 * lam + 0.2


def test_kappa_perfect_and_chance():
    a = ["SEG-CREATOR", "SEG-DRIFTER"] * 50
    assert abs(cohen_kappa(a, a) - 1.0) < 1e-9
    rng = random.Random(1)
    b = [rng.choice(SEGMENT_ORDER) for _ in range(5000)]
    c = [rng.choice(SEGMENT_ORDER) for _ in range(5000)]
    assert abs(cohen_kappa(b, c)) < 0.05


# ---------------- 判定规则与契约一致 ----------------


def test_priority_rule_order():
    # 同时满足多个条件时取优先级最高者
    assert classify_counts(28, 1, 10, 10, 20, 0.9) == "SEG-CREATOR"
    assert classify_counts(28, 0, 4, 10, 20, 0.9) == "SEG-CONVERSER"
    assert classify_counts(28, 0, 3, 4, 20, 0.9) == "SEG-SHARER"
    assert classify_counts(28, 0, 3, 3, 8, 0.9) == "SEG-SEEKER"
    assert classify_counts(28, 0, 3, 3, 7, 0.30) == "SEG-LOYALIST"
    assert classify_counts(28, 0, 3, 3, 7, 0.29) == "SEG-DRIFTER"


def test_thresholds_scale_with_window():
    # 7 天窗：评论门槛 1 条
    assert classify_counts(7, 0, 1, 0, 0, 0.0) == "SEG-CONVERSER"
    assert classify_counts(56, 0, 7, 0, 0, 0.0) == "SEG-DRIFTER"
    assert classify_counts(56, 0, 8, 0, 0, 0.0) == "SEG-CONVERSER"


def test_enum_matches_sim_rule():
    data = yaml.safe_load(ENUM.read_text(encoding="utf-8"))
    assert data["locked"] is True
    ids = [s["id"] for s in data["segments"]]
    assert tuple(ids) == SEGMENT_ORDER
    rule = data["assignment_rule"]
    assert rule["window_days"] == 28
    th = rule["thresholds"]
    assert th["posts_min"] == THRESHOLDS_28D["posts"]
    assert th["comments_min"] == THRESHOLDS_28D["comments"]
    assert th["shares_min"] == THRESHOLDS_28D["shares"]
    assert th["searches_min"] == THRESHOLDS_28D["searches"]
    assert th["follow_view_share_min"] == THRESHOLDS_28D["follow_share"]
    assert len(data["dimensions"]) == 4


def test_true_segment_uses_rates():
    u = User(views_per_day=90, post_rate=0.0, comment_rate=0.2, share_rate=0.0,
             search_rate=0.0, follow_frac=0.1)
    assert true_segment(u) == "SEG-CONVERSER"   # 0.2*28 = 5.6 >= 4


# ---------------- A. 复测一致性 ----------------


def test_retest_improves_with_window():
    users = make_population(PopulationConfig(n=2000), seed=0)
    curve = retest_curve(users, windows=(7, 28, 56), seed=5)
    kappas = [r["kappa"] for r in curve]
    accs = [r["accuracy"] for r in curve]
    tvs = [r["share_tv"] for r in curve]
    assert kappas[0] < kappas[1] < kappas[2]
    assert accs[0] < accs[1] < accs[2]
    assert tvs[0] > tvs[2]
    # 7 天窗的个体标签很不稳定；28 天窗也达不到 0.8（形状结论：硬门槛个体标签有噪声）
    assert kappas[0] < 0.45
    assert kappas[1] < 0.8


def test_aggregate_shares_more_stable_than_labels():
    users = make_population(PopulationConfig(n=2000), seed=1)
    r = run_test_retest(users, 28, seed=6)
    # 个体标签有约三成不一致，但各类占比的总变差远小于个体不一致率
    assert (1 - r["agreement"]) > 2.5 * r["share_tv"]


# ---------------- B. 门槛敏感度 ----------------


def test_residual_class_most_threshold_sensitive():
    users = make_population(PopulationConfig(n=2000), seed=2)
    swing = max_share_swing(threshold_sensitivity(users))
    assert max(swing, key=swing.get) == "SEG-DRIFTER"
    for s in SEGMENT_ORDER:
        assert 0 <= swing[s] < 0.2
    sens = threshold_sensitivity(users)
    for k in ("low", "base", "high"):
        assert abs(sum(sens[k].values()) - 1) < 1e-9


# ---------------- C. 按互动计数的构成偏差 ----------------


def test_comment_count_overrepresents_heavy_commenters():
    users = make_population(PopulationConfig(n=3000), seed=0)
    comp = comment_composition(users)
    by_count = overrepresentation(comp, "SEG-CONVERSER", "comments")
    by_author = overrepresentation(comp, "SEG-CONVERSER", "authors")
    by_ipw = overrepresentation(comp, "SEG-CONVERSER", "ipw")
    assert by_count > 2.0
    assert 1.15 < by_author < by_count
    assert abs(by_ipw - 1) < 0.15
    tv_c = total_variation(comp["comments"], comp["viewers"])
    tv_a = total_variation(comp["authors"], comp["viewers"])
    tv_i = total_variation(comp["ipw"], comp["viewers"])
    assert tv_c > tv_a > tv_i
    assert tv_i < 0.05


def test_bias_shape_robust_to_comment_dispersion():
    for cs in (0.8, 2.0):
        users = make_population(PopulationConfig(n=2000, comment_sigma=cs), seed=3)
        comp = comment_composition(users, seed=4)
        assert overrepresentation(comp, "SEG-CONVERSER", "comments") > 2.0
        assert overrepresentation(comp, "SEG-CONVERSER", "authors") > 1.1


def test_top_decile_concentration():
    users = make_population(PopulationConfig(n=3000), seed=0)
    assert top_share(users) > 0.4
    # 速率完全相同时集中度低得多
    flat = [User(90, 0, 0.05, 0, 0, 0.1) for _ in range(3000)]
    assert top_share(flat) < 0.35


def test_shares_sum_to_one():
    users = make_population(PopulationConfig(n=500), seed=9)
    s = shares_of([true_segment(u) for u in users])
    assert abs(sum(s.values()) - 1) < 1e-9
    assert all(not math.isnan(v) for v in s.values())
