"""SpeechBrain ECAPA speaker embeddings (pretrained encoder only — not a diarizer).

Phase 10 CPU notes:
- Process-level model cache (unchanged).
- Length-sorted micro-batches reduce padding waste and pad-induced drift.
- Default batch size 16 (similar-length windows); still L2-normalized.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import torch

from classroom_analytics.constants import SAMPLE_RATE_HZ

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
    return _classifier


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
    batch_size: int = 16,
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
    outs: list[np.ndarray] = [np.zeros(0, dtype=np.float64) for _ in range(n)]

    # Prepare valid clips; process longest-first within each batch for less pad.
    valid: list[tuple[int, np.ndarray]] = []
    for i, wav in enumerate(waveforms):
        x = _as_float32_1d(wav)
        if x.size < min_samples:
            continue
        valid.append((i, x))

    dim: int | None = None

    def flush(batch_items: list[tuple[int, np.ndarray]]) -> None:
        nonlocal dim
        if not batch_items:
            return
        # Sort by length descending inside the batch (SpeechBrain pad sensitivity).
        batch_items = sorted(batch_items, key=lambda it: it[1].shape[0], reverse=True)
        lengths = [w.shape[0] for _, w in batch_items]
        max_len = max(lengths)
        batch = torch.zeros(len(batch_items), max_len, dtype=torch.float32)
        wav_lens = torch.zeros(len(batch_items), dtype=torch.float32)
        for row, (_, w) in enumerate(batch_items):
            batch[row, : w.shape[0]] = torch.from_numpy(w)
            wav_lens[row] = w.shape[0] / max_len
        with torch.inference_mode():
            emb = classifier.encode_batch(batch, wav_lens=wav_lens)
        emb_np = emb.squeeze(1).detach().cpu().numpy().astype(np.float64)
        if emb_np.ndim == 1:
            emb_np = emb_np.reshape(1, -1)
        dim = emb_np.shape[1]
        for row, (idx, _) in enumerate(batch_items):
            outs[idx] = emb_np[row]

    pending: list[tuple[int, np.ndarray]] = []
    for item in valid:
        pending.append(item)
        if len(pending) >= batch_size:
            flush(pending)
            pending = []
    flush(pending)

    if dim is None:
        return np.zeros((n, 192), dtype=np.float64)

    result = np.zeros((n, dim), dtype=np.float64)
    for i, vec in enumerate(outs):
        if vec.size == dim:
            result[i] = vec
    norms = np.linalg.norm(result, axis=1, keepdims=True)
    nonzero = norms[:, 0] > 1e-12
    result[nonzero] = result[nonzero] / norms[nonzero]
    return result
