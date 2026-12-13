import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pytest

from wo01_funnel import FunnelConfig, run_once, survival_rate, sweep_rho_light

SMALL = FunnelConfig(n_pool=1500, k_retrieval=300, k_light=60, k_final=10,
                     rho_retrieval=0.9, rho_light=0.6)


def _cfg(**kw):
    d = SMALL.__dict__.copy()
    d.update(kw)
    return FunnelConfig(**d)


def test_perfect_stages_keep_everything():
    assert survival_rate(_cfg(rho_retrieval=1.0, rho_light=1.0), trials=5, seed=1) == pytest.approx(1.0)


def test_survival_is_a_fraction():
    import random
    s = run_once(SMALL, random.Random(3))
    assert 0.0 <= s <= 1.0


def test_survival_increases_with_light_stage_correlation():
    pts = sweep_rho_light([0.0, 0.5, 0.9, 1.0], SMALL, trials=30, seed=7)
    rates = [s for _, s in pts]
    assert rates == sorted(rates)
    assert rates[-1] - rates[0] > 0.3


def test_uninformative_light_stage_is_near_random():
    # rho_light = 0：轻量阶段等于从检索结果中随机抽 k_light 条
    s = survival_rate(_cfg(rho_light=0.0), trials=40, seed=11)
    # 随机保留 60/300 = 20% 的检索结果，存活率上限约为 0.2
    assert s < 0.3


def test_wider_shortlist_helps():
    narrow = survival_rate(_cfg(k_light=20), trials=30, seed=5)
    wide = survival_rate(_cfg(k_light=150), trials=30, seed=5)
    assert wide > narrow


def test_invalid_config_rejected():
    with pytest.raises(ValueError):
        survival_rate(_cfg(k_light=500), trials=1)
    with pytest.raises(ValueError):
        survival_rate(_cfg(rho_light=1.5), trials=1)
