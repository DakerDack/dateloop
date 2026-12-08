"""Generate one immutable DateLoop dataset ID in the contract format."""

from __future__ import annotations

import argparse
import secrets
import time


CROCKFORD = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"


def encode(value: int) -> str:
    chars = ["0"] * 26
    for index in range(25, -1, -1):
        chars[index] = CROCKFORD[value & 31]
        value >>= 5
    return "".join(chars)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prefix", default="ds_")
    args = parser.parse_args()
    timestamp_ms = int(time.time() * 1000)
    value = (timestamp_ms << 80) | secrets.randbits(80)
    print(args.prefix + encode(value))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
