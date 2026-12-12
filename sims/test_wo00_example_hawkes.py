import pytest

from wo00_example_hawkes import expected_count, mean_cascade_size, simulate_hawkes


def test_hawkes_mean_count_matches_theory():
    mu, alpha, beta, T = 0.5, 0.6, 1.5, 2000.0
    counts = [len(simulate_hawkes(mu, alpha, beta, T, seed=s)) for s in range(5)]
    mean = sum(counts) / len(counts)
    assert mean == pytest.approx(expected_count(mu, alpha, T), rel=0.08)


def test_events_sorted_and_within_horizon():
    ev = simulate_hawkes(1.0, 0.3, 2.0, 100.0, seed=1)
    assert ev == sorted(ev)
    assert all(0 < t <= 100.0 for t in ev)


def test_more_self_excitation_more_events():
    low = len(simulate_hawkes(0.5, 0.1, 1.0, 1000.0, seed=3))
    high = len(simulate_hawkes(0.5, 0.8, 1.0, 1000.0, seed=3))
    assert high > low


def test_supercritical_rejected():
    with pytest.raises(ValueError):
        simulate_hawkes(0.5, 1.0, 1.0, 10.0)


def test_cascade_size_matches_branching_theory():
    assert mean_cascade_size(0.5, 20000, seed=11) == pytest.approx(2.0, rel=0.05)
