# Phase 11 — ASR Optimization Findings

**Approved path (unchanged):** `CohereLabs/cohere-transcribe-2.0-nano`  
**Constraint:** word-level timestamps via `return_alignment_logits=True`

## Phase 9 vs Phase 10 vs Phase 11 (warm 30s, full_file, 4 threads)

| Metric | P9 (approx) | P10 | P11 |
|--------|------------:|----:|----:|
| Warm ASR RTF | 1.6–1.8 | ~1.6+ | **1.21** |
| Warm P1+P2 RTF | — | 2.56 | **2.55** |
| Timestamps | yes | yes | yes |

Source: `reports/phase11_performance.json`.

## Investigated levers

| Lever | Action | Effect |
|-------|--------|--------|
| PyTorch CPU threads | Keep mode-aware 4 (full_file) / 8 (per_segment) | Avoid oversubscription |
| Generation | `use_cache=True` | Modest warm ASR gain |
| Gradients | `requires_grad_(False)` on load | No graph overhead |
| Inference | `torch.inference_mode()` | Already present |
| Warmup | `warmup_asr()` + CLI `--preload-models` | Cold kernels outside timed RTF |
| Alignment logits | **Kept** | Required for word→speaker |
| Tensor copies | Contiguous float32 path unchanged | Minor |
| Chunking | Full-file default; per_segment experimental | Unchanged policy |
| GGUF / ONNX | Research only | **Mentor gate** — not shipped |

## Bottleneck attribution (warm P1+P2, 30s)

- ASR ~63.6 s / 76.6 s ≈ **83%**
- ECAPA embed ~12.2 s ≈ **16%**
- Speech recovery ~0.01 s (negligible)
- Clustering ≪1 s

## Sustained RTF&lt;1 (40 min wall for 40 min audio)

**Not achievable** on the measured CPU stack without leaving the approved Nano+alignment path. Phase 10 sustained 600s RTF was 3–8×. Phase 11 did not re-run 600s full ASR (no model change that would change the conclusion).

**Mentor approval needed for:** GGUF/`transcribe.cpp`, ONNX export with parity tests, or any non-Nano ASR that preserves word timestamps offline on CPU.
