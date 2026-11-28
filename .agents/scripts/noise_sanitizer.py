#!/usr/bin/env python3
"""Forwarder shim for noise_sanitizer delegating to canonical antigravity_cheaper package."""
import sys
from pathlib import Path

_SRC = Path(__file__).resolve().parents[2] / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

import antigravity_cheaper.noise_sanitizer as _canon

for _k, _v in _canon.__dict__.items():
    if not _k.startswith("__") or _k in ("__version__", "__all__"):
        globals()[_k] = _v

__all__ = [a for a in dir(_canon) if not a.startswith("__")]

if __name__ == "__main__":
    sys.exit(_canon.main())
