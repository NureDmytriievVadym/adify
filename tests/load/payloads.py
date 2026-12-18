"""Generate valid synthetic PNG payloads at the requested exact MiB sizes."""

import struct
import zlib
from pathlib import Path


def chunk(kind: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


def generate(directory: Path) -> None:
    header = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
    pixels = chunk(b"IDAT", zlib.compress(bytes(4)))
    end = chunk(b"IEND", b"")
    for size in (1, 5, 10):
        padding = size * 1024 * 1024 - len(header + pixels + end) - 12
        data = header + chunk(b"paDd", bytes(padding)) + pixels + end
        (directory / f"payload-{size}.png").write_bytes(data)


if __name__ == "__main__":
    import sys

    generate(Path(sys.argv[1]))
