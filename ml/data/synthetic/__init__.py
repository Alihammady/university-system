"""Synthetic university data (ADR-014): generated, clearly fake people only."""

from .generator import (
    DEFAULT_SEED,
    EMAIL_DOMAIN,
    FIXTURE_USERS,
    GENERATOR_VERSION,
    dataset_hash,
    generate,
)

__all__ = [
    "DEFAULT_SEED",
    "EMAIL_DOMAIN",
    "FIXTURE_USERS",
    "GENERATOR_VERSION",
    "dataset_hash",
    "generate",
]
