import math
import random
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from wo06_exclusion import (
    VIDEO_A,
    VIDEO_B,
    BatchResult,
    Video,
    binom,
    draw_batch,
    empirical_power,
    expected_aggregate_range,
    flip_rates,
    mix_swing_vs_content_gap,
    n_per_group,
    videos_needed,
)


def test_setting_a_better_in_every_segment():
    # 前提：A 在每一类人群里跳过概率都更低，否则"排反"无从谈起
    assert VIDEO_A.p_target < VIDEO_B.p_target
    assert VIDEO_A.p_other < VIDEO_B.p_other


def test_skip_rate_is_weighted_mean():
    v = Video(0.2, 0.6)
    assert v.skip_rate(0.0) == pytest.approx(0.6)
    assert v.skip_rate(1.0) == pytest.approx(0.2)
    assert v.skip_rate(0.25) == pytest.approx(0.5)


def test_binom_mean_close():
    rng = random.Random(1)
    xs = [binom(rng, 200, 0.3) for _ in range(800)]
    assert abs(sum(xs) / len(xs) - 60) < 2


def test_standardized_falls_back_when_stratum_empty():
    r = BatchResult(n_target=0, k_target=0, n_other=10, k_other=4)
    assert r.standardized(0.5) == pytest.approx(r.aggregate)


def test_standardized_uses_reference_weights():
    r = BatchResult(n_target=10, k_target=2, n_other=30, k_other=18)
    assert r.aggregate == pytest.approx(0.5)
    assert r.standardized(0.5) == pytest.approx(0.5 * 0.2 + 0.5 * 0.6)


def test_draw_batch_sizes():
    rng = random.Random(2)
    r = draw_batch(rng, VIDEO_A, 300, 0.4)
    assert r.n_target + r.n_other == 300
    assert 0 <= r.k_target <= r.n_target and 0 <= r.k_other <= r.n_other


def test_mix_swing_exceeds_content_gap_in_setting():
    # 这是设定决定的数值（摆幅 = 两层差 × 占比范围），只检查本设定下摆幅大于内容差距这一前提
    swing, gap = mix_swing_vs_content_gap()
    assert swing == pytest.approx((VIDEO_A.p_other - VIDEO_A.p_target) * 0.6)
    assert swing > gap > 0


def test_expected_range_monotone():
    lo, hi = expected_aggregate_range(VIDEO_A, 0.2, 0.8)
    assert lo == pytest.approx(VIDEO_A.skip_rate(0.8))
    assert hi == pytest.approx(VIDEO_A.skip_rate(0.2))


@pytest.mark.parametrize("seed", [0, 1, 2, 3])
def test_aggregate_flips_more_than_standardized(seed):
    r = flip_rates(trials=1500, seed=seed)
    assert r["aggregate"] > 2 * r["standardized"]
    assert r["aggregate"] > 0.2
    assert r["standardized"] < 0.12


def test_flip_rate_grows_with_mix_variability():
    narrow = flip_rates(share_lo=0.45, share_hi=0.55, trials=1500, seed=5)
    wide = flip_rates(share_lo=0.2, share_hi=0.8, trials=1500, seed=5)
    assert wide["aggregate"] > narrow["aggregate"] + 0.1
    # 分层口径基本不随构成变化（只剩抽样噪声）
    assert abs(wide["standardized"] - narrow["standardized"]) < 0.05


def test_no_mix_variation_no_extra_flips():
    # 构成固定时两种口径几乎相同
    r = flip_rates(share_lo=0.5, share_hi=0.5, trials=1500, seed=7)
    assert abs(r["aggregate"] - r["standardized"]) < 0.04


def test_n_per_group_known_value_and_power():
    n = n_per_group(0.35, 0.45)
    assert 350 <= n <= 400
    assert empirical_power(0.35, 0.45, n, trials=1500, seed=3) == pytest.approx(0.8, abs=0.05)


def test_n_per_group_scales_inverse_square():
    small = n_per_group(0.30, 0.35)
    big = n_per_group(0.30, 0.40)
    assert 3.0 < small / big < 4.5


def test_n_per_group_rejects_bad_input():
    with pytest.raises(ValueError):
        n_per_group(0.3, 0.3)
    with pytest.raises(ValueError):
        n_per_group(0.0, 0.3)


def test_videos_needed():
    assert videos_needed(100, 376) == 4
    assert videos_needed(400, 376) == 1
    with pytest.raises(ValueError):
        videos_needed(0, 10)
    assert math.isfinite(videos_needed(1, 5))
