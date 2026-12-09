"""CPU runtime knobs for offline RTF target (no GPU)."""

from __future__ import annotations

import os
from typing import Any


def configure_cpu_threads(num_threads: int | None = None) -> dict[str, Any]:
    """
    Cap BLAS / Torch threads to avoid oversubscription on laptop CPUs.

    Default: min(4, logical CPUs) — better wall-clock for ASR than saturating
    all cores with nested OpenMP.
    """
    logical = os.cpu_count() or 2
    n = num_threads if num_threads is not None else min(4, max(1, logical))
    n = max(1, int(n))

    for key in (
        "OMP_NUM_THREADS",
        "MKL_NUM_THREADS",
        "OPENBLAS_NUM_THREADS",
        "NUMEXPR_NUM_THREADS",
    ):
        os.environ.setdefault(key, str(n))

    info: dict[str, Any] = {
        "logical_cpus": logical,
        "threads": n,
        "torch_set": False,
    }
    try:
        import torch

        torch.set_num_threads(n)
        if hasattr(torch, "set_num_interop_threads"):
            try:
                torch.set_num_interop_threads(max(1, min(2, n)))
            except RuntimeError:
                # May already be set
                pass
        info["torch_set"] = True
        info["torch_version"] = torch.__version__
        info["cuda"] = bool(torch.cuda.is_available())
    except Exception as exc:  # noqa: BLE001
        info["torch_error"] = str(exc)
    return info
