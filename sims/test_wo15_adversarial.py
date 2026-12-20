"""WO-15 仿真测试：只检查形状与前提，不检查由示意参数决定的具体数值。"""
from __future__ import annotations

import random

import pytest

import wo15_adversarial as w


def test_premises():
    assert w.N_PER_GROUP == 30
    assert 0 < w.PATCH_LO < w.PATCH_HI < w.N_POSTS
    assert w.EFFECT_BEFORE > 0 and w.NOISE_SD > 0 and w.FAKE_SD > 0
    assert 0 < w.FLAG_WATCH_PCT < w.FLAG_LIKE_PCT <= 1


def test_diff_ci_basic():
    d, lo, hi = w.diff_ci([0.0, 1.0, 2.0], [1.0, 2.0, 3.0])
    assert d == pytest.approx(1.0) and lo < d < hi


def test_no_retest_means_all_post_patch_uses_are_harmful():
    for seed in range(20):
        r = w.decay_retest(seed, None)
        assert r["harmful_uses"] == max(0, w.N_POSTS - r["patch_at"])
        assert not r["stopped"]


def test_rule_validation():
    with pytest.raises(ValueError):
        w.decay_retest(1, 50, rule="maybe")


@pytest.mark.parametrize("seed", [1, 2])
def test_retest_reduces_harm(seed):
    none = w.summarize_decay(seed, None, reps=300)["mean_harmful"]
    refute = w.summarize_decay(seed, 100, rule="refute", reps=300)["mean_harmful"]
    support = w.summarize_decay(seed, 100, rule="support", reps=300)["mean_harmful"]
    assert refute < 0.8 * none
    assert support < refute


def test_support_rule_trades_harm_for_false_stops():
    refute_fs = w.summarize_decay(3, 100, rule="refute", patched=False, reps=300)["stop_rate"]
    support_fs = w.summarize_decay(3, 100, rule="support", patched=False, reps=300)["stop_rate"]
    assert refute_fs < 0.05
    assert support_fs > 0.3


def test_bigger_reversal_caught_sooner():
    small = w.summarize_decay(4, 50, effect_after=-0.2, reps=300)["mean_harmful"]
    big = w.summarize_decay(4, 50, effect_after=-1.0, reps=300)["mean_harmful"]
    assert big < small


def test_null_rejection_near_nominal():
    for p in (0.0, 0.3):
        r = w.summarize_contamination(5, 0.0, p, reps=800)
        for k in ("watch", "like", "like_flag"):
            assert r[k] < 0.1


def test_contamination_costs_like_power_not_watch_power():
    clean = w.summarize_contamination(6, 0.5, 0.0, reps=800, fake_mu=1.5)
    dirty = w.summarize_contamination(6, 0.5, 0.3, reps=800, fake_mu=1.5)
    assert dirty["like"] < clean["like"] - 0.05
    assert abs(dirty["watch"] - clean["watch"]) < 0.08


def test_flag_rule_catches_few_contaminated_videos():
    r = w.summarize_contamination(7, 0.5, 0.3, reps=400, fake_mu=1.5)
    assert r["catch_rate"] is not None and r["catch_rate"] < 0.2
    assert r["mean_flagged"] <= 3


def test_contamination_independent_of_treatment():
    rng = random.Random(8)
    r = w.contamination_trial(rng, 0.0, 1.0)
    assert r["n_contam"] == 2 * w.N_PER_GROUP
