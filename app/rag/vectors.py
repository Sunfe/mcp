from __future__ import annotations

import math
import struct
from collections.abc import Sequence

from app.rag.models import RagError


def normalize(values: Sequence[float], dimension: int) -> tuple[float, ...]:
    if len(values) != dimension or any(not math.isfinite(value) for value in values):
        raise RagError("invalid_vector")
    length = math.sqrt(math.fsum(value * value for value in values))
    if not math.isfinite(length) or length <= 0:
        raise RagError("invalid_vector")
    return tuple(value / length for value in values)


def encode(values: Sequence[float], dimension: int) -> bytes:
    return struct.pack(f"<{dimension}f", *normalize(values, dimension))


def decode(blob: bytes, dimension: int) -> tuple[float, ...]:
    if len(blob) != dimension * 4:
        raise RagError("invalid_vector_blob")
    values = struct.unpack(f"<{dimension}f", blob)
    normalized = normalize(values, dimension)
    if abs(math.fsum(value * value for value in values) - 1.0) > 0.001:
        raise RagError("unnormalized_vector")
    return normalized
