"""Elo estimates with 95 percent intervals from seat-swapped opening pairs."""

from __future__ import annotations

import math
import random
from dataclasses import dataclass

Z_95 = 1.959964
BOOTSTRAP_RESAMPLES = 2000
_RATING_LOW, _RATING_HIGH = -4000.0, 8000.0


@dataclass(frozen=True)
class EloEstimate:
    """Elo with a 95 percent interval. An infinite bound means the interval is one-sided."""

    elo: float
    low: float
    high: float
    score: float
    pairs: int


def elo_from_score(score: float) -> float:
    if score <= 0.0:
        return -math.inf
    if score >= 1.0:
        return math.inf
    return -400.0 * math.log10(1.0 / score - 1.0)


def expected_score(rating: float, opponent: float) -> float:
    return 1.0 / (1.0 + 10.0 ** ((opponent - rating) / 400.0))


def elo_vs_anchor(pair_scores: list[float], anchor_elo: float = 0.0) -> EloEstimate:
    """Elo against one opponent of known rating.

    pair_scores holds one value per opening pair: the mean score of its two games (0 to 1).
    """
    pairs = len(pair_scores)
    if pairs == 0:
        raise ValueError("no completed pairs")
    score = sum(pair_scores) / pairs
    if pairs > 1:
        variance = sum((value - score) ** 2 for value in pair_scores) / (pairs - 1)
        standard_error = math.sqrt(variance / pairs)
    else:
        standard_error = math.inf
    low_score, high_score = score - Z_95 * standard_error, score + Z_95 * standard_error
    games = 2 * pairs
    if score <= 0.0:  # no spread to estimate from: one-sided exact binomial bound on games
        low_score, high_score = 0.0, 1.0 - 0.05 ** (1.0 / games)
    elif score >= 1.0:
        low_score, high_score = 0.05 ** (1.0 / games), 1.0
    return EloEstimate(
        elo=anchor_elo + elo_from_score(score),
        low=anchor_elo + elo_from_score(low_score),
        high=anchor_elo + elo_from_score(high_score),
        score=score,
        pairs=pairs,
    )


def _fit_rating(groups: dict[float, list[float]]) -> float:
    """Maximum-likelihood rating: total expected score equals total actual score."""
    actual = sum(2.0 * sum(scores) for scores in groups.values())
    games = sum(2 * len(scores) for scores in groups.values())
    if actual <= 0.0:
        return -math.inf
    if actual >= games:
        return math.inf

    def surplus(rating: float) -> float:
        return sum(2 * len(scores) * expected_score(rating, anchor) for anchor, scores in groups.items()) - actual

    low, high = _RATING_LOW, _RATING_HIGH
    for _ in range(60):
        middle = (low + high) / 2.0
        if surplus(middle) < 0.0:
            low = middle
        else:
            high = middle
    return (low + high) / 2.0


def combined_elo(
    groups: dict[float, list[float]], resamples: int = BOOTSTRAP_RESAMPLES, seed: int = 0
) -> EloEstimate:
    """One rating from several anchored opponents.

    groups maps each opponent's rating to its list of per-pair mean scores. The interval is
    the 2.5 to 97.5 percentile of a bootstrap that resamples opening pairs within each opponent.
    """
    groups = {anchor: scores for anchor, scores in groups.items() if scores}
    if not groups:
        raise ValueError("no completed pairs")
    pairs = sum(len(scores) for scores in groups.values())
    score = sum(sum(scores) for scores in groups.values()) / pairs
    rng = random.Random(seed)
    fits = sorted(
        _fit_rating({anchor: rng.choices(scores, k=len(scores)) for anchor, scores in groups.items()})
        for _ in range(resamples)
    )
    return EloEstimate(
        elo=_fit_rating(groups),
        low=fits[int(0.025 * resamples)],
        high=fits[min(resamples - 1, int(0.975 * resamples))],
        score=score,
        pairs=pairs,
    )


Pairing = tuple[str, str, list[float]]  # (player a, player b, per-pair mean scores of a)


def fit_ratings(pairings: list[Pairing], fixed: dict[str, float], sweeps: int = 5000,
                start: dict[str, float] | None = None) -> dict[str, float]:
    """Maximum-likelihood ratings for every player in a set of pairings.

    Players in `fixed` keep their rating; every other player must be connected to a fixed
    player through the pairings. A player with a 0 or 100 percent total score is pinned to
    the edge of the search range. The fit iterates until no rating moves by more than
    0.0001; `start` gives initial ratings, which speeds up a refit of similar data.
    """
    opponents: dict[str, list[tuple[str, int, float]]] = {}
    for player_a, player_b, scores in pairings:
        games = 2 * len(scores)
        points = 2.0 * sum(scores)
        opponents.setdefault(player_a, []).append((player_b, games, points))
        opponents.setdefault(player_b, []).append((player_a, games, games - points))
    ratings = {name: fixed.get(name, (start or {}).get(name, 0.0)) for name in opponents}
    if start is None:  # walk out from the fixed players, so the iteration starts close to the answer
        placed = set(fixed) & set(ratings)
        frontier = list(placed)
        while frontier:
            name = frontier.pop()
            for other, games, points in opponents[name]:
                if other not in placed:
                    share = min(max((games - points) / games, 0.02), 0.98)
                    ratings[other] = ratings[name] + elo_from_score(share)
                    placed.add(other)
                    frontier.append(other)
    free = [name for name in opponents if name not in fixed]
    if not fixed:
        raise ValueError("at least one player needs a fixed rating")
    for _ in range(sweeps):
        largest_step = 0.0
        for name in free:
            actual = sum(points for _, _, points in opponents[name])
            low, high = _RATING_LOW, _RATING_HIGH
            for _ in range(50):
                middle = (low + high) / 2.0
                expected = sum(games * expected_score(middle, ratings[other])
                               for other, games, _ in opponents[name])
                if expected < actual:
                    low = middle
                else:
                    high = middle
            updated = (low + high) / 2.0
            largest_step = max(largest_step, abs(updated - ratings[name]))
            ratings[name] = updated
        if largest_step < 1e-4:
            break
    return ratings


def bootstrap_ratings(
    pairings: list[Pairing], fixed: dict[str, float], resamples: int = BOOTSTRAP_RESAMPLES, seed: int = 0
) -> dict[str, EloEstimate]:
    """Ratings with 95 percent percentile intervals from resampling opening pairs.

    Every pairing is resampled in each replicate, so a player's interval includes the
    uncertainty of the ladder it was rated against.
    """
    point = fit_ratings(pairings, fixed)
    return estimates_from_samples(pairings, point, bootstrap_replicates(pairings, fixed, point, resamples, seed))


def bootstrap_replicates(pairings: list[Pairing], fixed: dict[str, float], point: dict[str, float],
                         count: int, seed: int) -> dict[str, list[float]]:
    """`count` refits of resampled pairings, warm-started from the point fit (one chunk of a bootstrap)."""
    rng = random.Random(seed)
    samples: dict[str, list[float]] = {name: [] for name in point}
    for _ in range(count):
        replicate = [(a, b, rng.choices(scores, k=len(scores))) for a, b, scores in pairings]
        for name, rating in fit_ratings(replicate, fixed, start=point).items():
            samples[name].append(rating)
    return samples


def estimates_from_samples(pairings: list[Pairing], point: dict[str, float],
                           samples: dict[str, list[float]]) -> dict[str, EloEstimate]:
    """Point ratings with 95 percent percentile intervals from bootstrap samples."""
    estimates: dict[str, EloEstimate] = {}
    for name, rating in point.items():
        ordered = sorted(samples[name])
        resamples = len(ordered)
        own = [(scores if a == name else [1.0 - value for value in scores])
               for a, b, scores in pairings if name in (a, b)]
        pairs = sum(len(scores) for scores in own)
        estimates[name] = EloEstimate(
            elo=rating,
            # min and max only absorb rounding when every replicate is identical to the data
            low=min(rating, ordered[int(0.025 * resamples)]),
            high=max(rating, ordered[min(resamples - 1, int(0.975 * resamples))]),
            score=sum(sum(scores) for scores in own) / pairs if pairs else float("nan"),
            pairs=pairs,
        )
    return estimates
