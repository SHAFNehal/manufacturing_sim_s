import numpy as np
import pytest

from manufacturing_sim_s import (
    Constant,
    DistributionError,
    Exponential,
    Normal,
    Triangular,
    Uniform,
)


def test_named_distributions_are_reproducible_and_nonnegative():
    distributions = [
        Constant(5),
        Uniform(1, 3),
        Normal(10, 20),
        Exponential(4),
        Triangular(1, 2, 5),
    ]
    first = np.random.default_rng(42)
    second = np.random.default_rng(42)
    samples_a = [[item.sample(first) for _ in range(30)] for item in distributions]
    samples_b = [[item.sample(second) for _ in range(30)] for item in distributions]
    assert samples_a == samples_b
    assert all(value >= 0 for values in samples_a for value in values)


def test_invalid_distribution_parameters_fail_early():
    with pytest.raises(DistributionError, match="Constant"):
        Constant(-1)
    with pytest.raises(DistributionError, match="Uniform"):
        Uniform(3, 2)
    with pytest.raises(DistributionError, match="Normal"):
        Normal(-1, 2)
    with pytest.raises(DistributionError, match="Exponential"):
        Exponential(0)
    with pytest.raises(DistributionError, match="Triangular"):
        Triangular(1, 5, 3)
