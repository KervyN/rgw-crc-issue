"""CRC-32C (Castagnoli) helpers and deterministic test data."""
import base64
import struct

POLY = 0x82F63B78  # reflected Castagnoli polynomial
_TAB = []
for _i in range(256):
    _c = _i
    for _ in range(8):
        _c = (_c >> 1) ^ (POLY if _c & 1 else 0)
    _TAB.append(_c)


def crc32c(data, crc=0):
    crc ^= 0xFFFFFFFF
    for b in data:
        crc = _TAB[(crc ^ b) & 0xFF] ^ (crc >> 8)
    return crc ^ 0xFFFFFFFF


def b64(value):
    """Base64 of a CRC32C value, big-endian, as S3 sends it."""
    return base64.b64encode(struct.pack(">I", value)).decode()


def full_object(data):
    """Checksum over the object bytes."""
    return b64(crc32c(data))


def composite(part_digests):
    """Checksum over the concatenated raw part digests, as AWS defines it.

    Note the value carries a '-<partcount>' suffix on the wire.
    """
    raw = b"".join(base64.b64decode(d) for d in part_digests)
    return b64(crc32c(raw))


def testdata(size, seed=2654435761, shift=13):
    """Deterministic bytes, so every run produces the same checksums."""
    return bytes((i * seed >> shift) & 0xFF for i in range(size))
