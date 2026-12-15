"""CPU runtime knobs for offline RTF target (no GPU)."""

from __future__ import annotations

import os
from typing import Any


def recommended_cpu_threads(asr_mode: str | None = None) -> int:
    """
    CPU thread recommendation for this project's offline laptop profile.

    P1–P4 audit:
    - 90s Nano single-pass crop preferred 8 threads, but full ~270s e2e with
      8 threads during ASR was slower than the threads=4 baseline under load.
    - Keep ASR (full_file) at 4 threads; use 8 for per_segment / embedding.
    """
    logical = os.cpu_count() or 2
    if asr_mode == "per_segment":
        return max(1, min(8, logical))
    return max(1, min(4, logical))


def configure_cpu_threads(
    num_threads: int | None = None,
    *,
    asr_mode: str | None = None,
) -> dict[str, Any]:
    """
    Cap BLAS / Torch threads to avoid oversubscription on laptop CPUs.

    Default: mode-aware recommendation (4 for full_file, 8 for per_segment),
    capped by logical CPUs. Pass an explicit count to override.
    """
    logical = os.cpu_count() or 2
    if num_threads is not None:
        n = max(1, int(num_threads))
    else:
        n = recommended_cpu_threads(asr_mode)

    for key in (
        "OMP_NUM_THREADS",
        "MKL_NUM_THREADS",
        "OPENBLAS_NUM_THREADS",
        "NUMEXPR_NUM_THREADS",
    ):
        # Force-set when caller passes an explicit thread count; otherwise keep
        # any pre-existing env (setdefault) so outer launchers can pin threads.
        if num_threads is not None:
            os.environ[key] = str(n)
        else:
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
        # Prefer faster CPU GEMM kernels when available (no accuracy change for FP32).
        if hasattr(torch, "set_float32_matmul_precision"):
            try:
                torch.set_float32_matmul_precision("high")
                info["float32_matmul_precision"] = "high"
            except Exception:  # noqa: BLE001
                pass
        info["torch_set"] = True
        info["torch_version"] = torch.__version__
        info["cuda"] = bool(torch.cuda.is_available())
    except Exception as exc:  # noqa: BLE001
        info["torch_error"] = str(exc)
    return info
