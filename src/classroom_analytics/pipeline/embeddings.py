"""SpeechBrain ECAPA speaker embeddings (pretrained encoder only — not a diarizer)."""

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


def embed_waveforms(
    waveforms: list[np.ndarray],
    *,
    sample_rate: int = SAMPLE_RATE_HZ,
    batch_size: int = 8,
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

    # Determine embedding dim from first valid clip
    dim: int | None = None
    pending_idx: list[int] = []
    pending_wavs: list[torch.Tensor] = []

    def flush() -> None:
        nonlocal pending_idx, pending_wavs, dim
        if not pending_wavs:
            return
        # Pad to max length in batch
        lengths = [w.shape[-1] for w in pending_wavs]
        max_len = max(lengths)
        batch = torch.zeros(len(pending_wavs), max_len, dtype=torch.float32)
        wav_lens = torch.zeros(len(pending_wavs), dtype=torch.float32)
        for i, w in enumerate(pending_wavs):
            batch[i, : w.shape[-1]] = w
            wav_lens[i] = w.shape[-1] / max_len
        with torch.inference_mode():
            emb = classifier.encode_batch(batch, wav_lens=wav_lens)
        emb_np = emb.squeeze(1).detach().cpu().numpy().astype(np.float64)
        if emb_np.ndim == 1:
            emb_np = emb_np.reshape(1, -1)
        dim = emb_np.shape[1]
        for row, idx in enumerate(pending_idx):
            outs[idx] = emb_np[row]
        pending_idx = []
        pending_wavs = []

    for i, wav in enumerate(waveforms):
        x = np.ascontiguousarray(wav, dtype=np.float32).reshape(-1)
        if x.size < min_samples:
            continue
        pending_idx.append(i)
        pending_wavs.append(torch.from_numpy(x))
        if len(pending_wavs) >= batch_size:
            flush()
    flush()

    if dim is None:
        # All windows too short — return zeros with ECAPA dim 192
        dim = 192
        return np.zeros((n, dim), dtype=np.float64)

    result = np.zeros((n, dim), dtype=np.float64)
    for i, vec in enumerate(outs):
        if vec.size == dim:
            result[i] = vec
    # L2 normalize non-zero rows
    norms = np.linalg.norm(result, axis=1, keepdims=True)
    nonzero = norms[:, 0] > 1e-12
    result[nonzero] = result[nonzero] / norms[nonzero]
    return result
