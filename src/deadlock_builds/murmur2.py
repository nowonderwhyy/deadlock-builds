"""Valve MurmurHash2 (seed 0x31415926) used for Deadlock ability, item, and tag IDs."""

from __future__ import annotations

import struct

DEADLOCK_MURMUR_SEED = 0x31415926


def murmurhash2(key: bytes, seed: int = DEADLOCK_MURMUR_SEED) -> int:
    """Compute unsigned 32-bit MurmurHash2 matching Source 2 / Deadlock IDs."""
    m = 0x5BD1E995
    r = 24
    length = len(key)
    h = (seed ^ length) & 0xFFFFFFFF

    offset = 0
    while length - offset >= 4:
        k = struct.unpack_from("<I", key, offset)[0]
        k = (k * m) & 0xFFFFFFFF
        k ^= k >> r
        k = (k * m) & 0xFFFFFFFF
        h = ((h * m) & 0xFFFFFFFF) ^ k
        offset += 4

    rem = length - offset
    if rem == 3:
        h ^= key[offset + 2] << 16
    if rem >= 2:
        h ^= key[offset + 1] << 8
    if rem >= 1:
        h ^= key[offset]
        h = (h * m) & 0xFFFFFFFF

    h ^= h >> 13
    h = (h * m) & 0xFFFFFFFF
    h ^= h >> 15
    return h


def ability_id(internal_name: str) -> int:
    """Return the Deadlock numeric ability/item/tag ID for an internal string key."""
    return murmurhash2(internal_name.encode("utf-8"))
