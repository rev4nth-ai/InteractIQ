"""SpeechBrain ECAPA speaker embeddings (pretrained encoder only — not a diarizer).

Phase 12 CPU optimizations (measured):
- Process-level model cache (unchanged).
- Group same-length windows into dense batches (classroom windows are near-fixed length).
- Larger default batch size; float32 path until L2 norm.
- ``eval()`` + ``inference_mode``; no per-window model reload.
"""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path

import numpy as np
import torch

from classroom_analytics.constants import SAMPLE_RATE_HZ
from classroom_analytics.runtime import has_fast_bfloat16

ECAPA_SOURCE = "speechbrain/spkrec-ecapa-voxceleb"

_classifier = None


def load_ecapa(savedir: Path | None = None):
    """Load ECAPA encoder on CPU (cached in-process)."""
    global _classifier
    if _classifier is not None:
        return _classifier

    from speechbrain.inference.speaker import EncoderClassifier

    kwargs = {
        "source": ECAPA_SOURCE,
        "run_opts": {"device": "cpu"},
    }
    if savedir is not None:
        savedir = Path(savedir)
        savedir.mkdir(parents=True, exist_ok=True)
        kwargs["savedir"] = str(savedir)

    _classifier = EncoderClassifier.from_hparams(**kwargs)
    _classifier.eval()
    return _classifier


def reset_ecapa_cache() -> None:
    """Test / profiler helper — drop process cache."""
    global _classifier
    _classifier = None


def _as_float32_1d(wav: np.ndarray) -> np.ndarray:
    x = np.asarray(wav)
    if x.ndim != 1:
        x = x.reshape(-1)
    if x.dtype != np.float32 or not x.flags.c_contiguous:
        return np.ascontiguousarray(x, dtype=np.float32)
    return x


def embed_waveforms(
    waveforms: list[np.ndarray],
    *,
    sample_rate: int = SAMPLE_RATE_HZ,
    batch_size: int = 64,
    savedir: Path | None = None,
    min_samples: int = int(0.5 * SAMPLE_RATE_HZ),
) -> np.ndarray:
    """
    Return L2-normalized embeddings, shape (N, D).

    Short / empty clips get a zero vector (later filtered or weakly clustered).
    """
    if sample_rate != SAMPLE_RATE_HZ:
        raise ValueError(f"ECAPA path expects {SAMPLE_RATE_HZ} Hz")

    n = len(waveforms)
    if n == 0:
        return np.zeros((0, 192), dtype=np.float64)

    classifier = load_ecapa(savedir=savedir)

    # Bucket by exact sample length so batches need little/no padding.
    by_len: dict[int, list[tuple[int, np.ndarray]]] = defaultdict(list)
    for i, wav in enumerate(waveforms):
        x = _as_float32_1d(wav)
        if x.size < min_samples:
            continue
        by_len[int(x.shape[0])].append((i, x))

    result = np.zeros((n, 192), dtype=np.float64)

    def flush(batch_items: list[tuple[int, np.ndarray]]) -> None:
        if not batch_items:
            return
        lengths = [w.shape[0] for _, w in batch_items]
        max_len = max(lengths)
        same_len = min(lengths) == max_len
        bsz = len(batch_items)
        if same_len:
            batch = torch.from_numpy(np.stack([w for _, w in batch_items], axis=0))
            wav_lens = torch.ones(bsz, dtype=torch.float32)
        else:
            batch = torch.zeros(bsz, max_len, dtype=torch.float32)
            wav_lens = torch.zeros(bsz, dtype=torch.float32)
            for row, (_, w) in enumerate(batch_items):
                batch[row, : w.shape[0]] = torch.from_numpy(w)
                wav_lens[row] = w.shape[0] / max_len
        with torch.inference_mode(), torch.autocast("cpu", dtype=torch.bfloat16, enabled=has_fast_bfloat16()):
            emb = classifier.encode_batch(batch, wav_lens=wav_lens)
        emb_np = emb.squeeze(1).detach().cpu().float().numpy()
        if emb_np.ndim == 1:
            emb_np = emb_np.reshape(1, -1)
        d = int(emb_np.shape[1])
        for row, (idx, _) in enumerate(batch_items):
            result[idx, :d] = emb_np[row]

    # Process longest lengths first; chunk by batch_size.
    for length in sorted(by_len.keys(), reverse=True):
        items = by_len[length]
        for start in range(0, len(items), batch_size):
            flush(items[start : start + batch_size])

    norms = np.linalg.norm(result, axis=1, keepdims=True)
    nonzero = norms[:, 0] > 1e-12
    result[nonzero] = result[nonzero] / norms[nonzero]
    return result
