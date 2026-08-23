"""Named, reproducible probability distributions for simulation inputs."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, Mapping

import numpy as np

from .exceptions import DistributionError


class Distribution(ABC):
    """Base class for a time distribution.

    Call :meth:`sample` with a NumPy generator to obtain one value in seconds.
    """

    @abstractmethod
    def sample(self, rng: np.random.Generator) -> float:
        """Return one nonnegative sample."""

    def to_config(self) -> dict[str, Any]:
        """Return a JSON-serializable description."""
        return {"type": type(self).__name__, **self.__dict__}


@dataclass(frozen=True)
class Constant(Distribution):
    """A deterministic value, such as ``Constant(60)`` seconds."""

    value: float

    def __post_init__(self) -> None:
        if self.value < 0:
            raise DistributionError("Constant value must be nonnegative.")

    def sample(self, rng: np.random.Generator) -> float:
        return float(self.value)


@dataclass(frozen=True)
class Uniform(Distribution):
    """A continuous uniform distribution between ``low`` and ``high``."""

    low: float
    high: float

    def __post_init__(self) -> None:
        if self.low < 0 or self.high < self.low:
            raise DistributionError("Uniform requires 0 <= low <= high.")

    def sample(self, rng: np.random.Generator) -> float:
        return float(rng.uniform(self.low, self.high))


@dataclass(frozen=True)
class Normal(Distribution):
    """A normal distribution that resamples, rather than clamps, negatives."""

    mean: float
    std: float

    def __post_init__(self) -> None:
        if self.mean < 0 or self.std < 0:
            raise DistributionError("Normal requires a nonnegative mean and standard deviation.")
        if self.mean == 0 and self.std > 0:
            raise DistributionError("Normal with mean=0 and std>0 cannot reliably produce a positive time.")

    def sample(self, rng: np.random.Generator) -> float:
        if self.std == 0:
            return float(self.mean)
        for _ in range(100_000):
            value = float(rng.normal(self.mean, self.std))
            if value >= 0:
                return value
        raise DistributionError("Normal could not produce a nonnegative sample; revise mean/std.")


@dataclass(frozen=True)
class Exponential(Distribution):
    """An exponential distribution parameterized by its mean."""

    mean: float

    def __post_init__(self) -> None:
        if self.mean <= 0:
            raise DistributionError("Exponential mean must be greater than zero.")

    def sample(self, rng: np.random.Generator) -> float:
        return float(rng.exponential(self.mean))


@dataclass(frozen=True)
class Triangular(Distribution):
    """A triangular distribution with low, most-likely mode, and high."""

    low: float
    mode: float
    high: float

    def __post_init__(self) -> None:
        if self.low < 0 or not self.low <= self.mode <= self.high:
            raise DistributionError("Triangular requires 0 <= low <= mode <= high.")

    def sample(self, rng: np.random.Generator) -> float:
        return float(rng.triangular(self.low, self.mode, self.high))


def as_distribution(value: float | Distribution) -> Distribution:
    """Convert a numeric time to :class:`Constant`, preserving distributions."""
    if isinstance(value, Distribution):
        return value
    if isinstance(value, (int, float)):
        return Constant(float(value))
    raise DistributionError(f"Expected a number or Distribution, got {type(value).__name__}.")


def distribution_from_config(config: Mapping[str, Any]) -> Distribution:
    """Recreate a distribution from :meth:`Distribution.to_config` output."""
    data = dict(config)
    kind = data.pop("type", None)
    classes = {c.__name__: c for c in (Constant, Uniform, Normal, Exponential, Triangular)}
    if kind not in classes:
        raise DistributionError(f"Unknown distribution type {kind!r}.")
    return classes[kind](**data)
