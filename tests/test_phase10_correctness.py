"""Phase 10 Stage 2 — focused correctness tests (do not weaken assertions)."""

from __future__ import annotations

import numpy as np

from classroom_analytics.pipeline.asr import Word, offset_words_to_timeline
from classroom_analytics.pipeline.clustering import (
    _average_linkage_merge_history,
    absorb_opening_outlier_clusters,
    absorb_small_clusters,
    labels_from_history,
    l2_normalize,
)
from classroom_analytics.pipeline.p1 import resolve_asr_mode
from classroom_analytics.pipeline.questions import _is_question_utterance, detect_questions
from classroom_analytics.pipeline.teacher import identify_teacher
from classroom_analytics.pipeline.timeline import SpeakerSegment
from classroom_analytics.pipeline.vad import VadSegment, merge_segments
from classroom_analytics.pipeline.word_assign import AssignedWord, assign_words


def _leaf_mean_upgma(sim: np.ndarray) -> list[tuple[int, int, float, int]]:
    """Reference average-linkage on similarity (mean of leaf cross-block)."""
    n = sim.shape[0]
    active = set(range(n))
    members = {i: [i] for i in range(n)}
    next_id = n
    history: list[tuple[int, int, float, int]] = []
    while len(active) > 1:
        best_sim = -np.inf
        best_pair: tuple[int, int] | None = None
        alive = sorted(active)
        for i, ca in enumerate(alive):
            for cb in alive[i + 1 :]:
                s = float(np.mean(sim[np.ix_(members[ca], members[cb])]))
                if s > best_sim:
                    best_sim = s
                    best_pair = (ca, cb)
        assert best_pair is not None
        ca, cb = best_pair
        new_id = next_id
        next_id += 1
        members[new_id] = members[ca] + members[cb]
        active.remove(ca)
        active.remove(cb)
        active.add(new_id)
        history.append((ca, cb, best_sim, new_id))
        del members[ca]
        del members[cb]
    return history


def test_upgma_lance_williams_matches_leaf_mean_reference() -> None:
    rng = np.random.default_rng(42)
    for n in (5, 12, 20):
        x = l2_normalize(rng.normal(size=(n, 8)))
        sim = x @ x.T
        ref = _leaf_mean_upgma(sim)
        fast = _average_linkage_merge_history(sim)
        assert len(ref) == len(fast) == n - 1
        for a, b in zip(ref, fast):
            assert a[0] == b[0] and a[1] == b[1]
            assert abs(a[2] - b[2]) < 1e-9
        # Label cuts must agree for every k
        for k in range(1, n + 1):
            assert np.array_equal(
                labels_from_history(n, ref, k),
                labels_from_history(n, fast, k),
            )


def test_mcs_preserves_distinct_short_student() -> None:
    """Short but dissimilar student must not be absorbed into teacher."""
    dim = 16
    teacher = l2_normalize(
        np.random.default_rng(0).normal(size=(40, dim)) * 0.03
        + np.array([1.0] + [0.0] * (dim - 1))
    )
    student = l2_normalize(
        np.random.default_rng(1).normal(size=(6, dim)) * 0.03
        + np.array([-1.0] + [0.0] * (dim - 1))
    )
    x = np.vstack([teacher, student])
    labels = np.array([0] * 40 + [1] * 6, dtype=np.int64)
    # ~9 s student — above noise floor, dissimilar → keep
    durs = np.array([1.5] * 40 + [1.5] * 6, dtype=np.float64)
    out = absorb_small_clusters(
        x,
        labels,
        durations_s=durs,
        min_cluster_speech_s=20.0,
        min_cluster_windows=10,
        absorb_min_cosine=0.55,
        noise_max_speech_s=4.0,
    )
    assert len(set(out.tolist())) == 2


def test_mcs_absorbs_high_sim_fragment() -> None:
    dim = 16
    center = np.array([1.0] + [0.0] * (dim - 1))
    main = l2_normalize(np.random.default_rng(2).normal(size=(40, dim)) * 0.02 + center)
    frag = l2_normalize(np.random.default_rng(3).normal(size=(3, dim)) * 0.02 + center)
    x = np.vstack([main, frag])
    labels = np.array([0] * 40 + [1] * 3, dtype=np.int64)
    durs = np.ones(43) * 1.5
    out = absorb_small_clusters(
        x, labels, durations_s=durs, min_cluster_speech_s=20.0, min_cluster_windows=8
    )
    assert len(set(out.tolist())) == 1


def test_mcs_absorbs_pure_noise_short() -> None:
    dim = 8
    main = l2_normalize(np.ones((30, dim)))
    # Short windows pointing in unrelated directions are treated as noise.
    noise = l2_normalize(np.eye(6, dim, 1))
    x = np.vstack([main, noise])
    labels = np.array([0] * 30 + [1] * 6, dtype=np.int64)
    durs = np.array([1.5] * 30 + [0.5] * 6)  # short incoherent noise
    out = absorb_small_clusters(
        x,
        labels,
        durations_s=durs,
        min_cluster_speech_s=20.0,
        noise_max_speech_s=4.0,
        absorb_min_cosine=0.99,  # force noise path, not similarity
    )
    assert len(set(out.tolist())) == 1


def test_opening_absorb_only_opening_heavy_small_share() -> None:
    dim = 8
    main = l2_normalize(np.ones((40, dim)))
    bump = l2_normalize(-np.ones((4, dim)))
    x = np.vstack([bump, main])
    labels = np.array([1] * 4 + [0] * 40, dtype=np.int64)
    starts = np.array([0.0, 2.0, 4.0, 6.0] + list(np.linspace(60, 200, 40)))
    ends = starts + 1.5
    # Mid-recording small cluster (not opening) must survive
    mid_lab = labels.copy()
    mid_starts = np.array([100.0, 102.0, 104.0, 106.0] + list(np.linspace(0, 80, 40)))
    mid_ends = mid_starts + 1.5
    kept = absorb_opening_outlier_clusters(
        x, mid_lab, mid_starts, mid_ends, opening_s=45.0, max_opening_share=0.2
    )
    assert len(set(kept.tolist())) == 2
    absorbed = absorb_opening_outlier_clusters(
        x, labels, starts, ends, opening_s=45.0, max_opening_share=0.2
    )
    assert len(set(absorbed.tolist())) == 1


def test_vad_merge_preserves_long_gap() -> None:
    segs = [VadSegment(0.0, 1.0), VadSegment(1.2, 2.0), VadSegment(5.0, 6.0)]
    merged = merge_segments(segs, merge_gap_s=0.45)
    assert len(merged) == 2
    assert merged[0].end_s == 2.0
    assert merged[1].start_s == 5.0


def test_word_assign_near_vad_gap_same_speaker() -> None:
    segs = [
        SpeakerSegment("SPK_00", 0.0, 1.0),
        SpeakerSegment("SPK_00", 1.35, 2.5),
    ]
    words = [Word("hello", 1.12, 1.22, "en")]
    assigned = assign_words(words, segs, {"SPK_00": "teacher"}, silence_eps_s=0.55)
    assert assigned[0].speaker_id == "SPK_00"


def test_word_assign_far_gap_stays_unknown() -> None:
    segs = [SpeakerSegment("SPK_00", 0.0, 1.0)]
    words = [Word("echo", 5.0, 5.2, "en")]
    assigned = assign_words(words, segs, {"SPK_00": "teacher"}, silence_eps_s=0.55)
    assert assigned[0].speaker_id == "UNKNOWN"


def test_questions_direct_rhetorical_incomplete() -> None:
    assert _is_question_utterance("What is a peak finding algorithm?", role="teacher")
    assert _is_question_utterance("Ready?", role="teacher")
    assert not _is_question_utterance("right?", role="teacher")  # bare rhetorical
    assert not _is_question_utterance("And what I mean by that is", role="teacher")
    assert not _is_question_utterance(
        "which has a billion letters in its alphabet.", role="teacher"
    )
    words = [
        AssignedWord("What", 1.0, 1.1, "en", "SPK_00", "teacher"),
        AssignedWord("is", 1.1, 1.2, "en", "SPK_00", "teacher"),
        AssignedWord("gravity?", 1.2, 1.6, "en", "SPK_00", "teacher"),
    ]
    assert len(detect_questions(words)) == 1


def test_teacher_unassigned_and_bumper() -> None:
    segs = [
        SpeakerSegment("SPK_00", 0.0, 2.0),
        SpeakerSegment("SPK_01", 10.0, 100.0),
    ]
    d = identify_teacher(segs, None, rule="T1", unassigned_max_share=0.05)
    assert d.teacher_speaker_id == "SPK_01"
    assert d.role_map["SPK_00"] == "unassigned"
    assert d.confidence >= 0.0

    words = [
        Word("Creative", 0.5, 0.8, "en"),
        Word("Commons", 0.8, 1.1, "en"),
        Word("OpenCourseWare", 1.1, 1.5, "en"),
    ]
    segs2 = [
        SpeakerSegment("SPK_00", 0.0, 25.0),
        SpeakerSegment("SPK_01", 40.0, 200.0),
    ]
    d2 = identify_teacher(segs2, words, rule="T1")
    assert d2.teacher_speaker_id == "SPK_01"
    assert "bumper_skip" in d2.rule


def test_asr_mode_auto_sparse_vs_dense() -> None:
    sparse = [VadSegment(0.0, 4.0)]
    dense = [VadSegment(0.0, 17.0), VadSegment(18.0, 19.5)]
    assert resolve_asr_mode("auto", sparse, 20.0) == "per_segment"
    assert resolve_asr_mode("auto", dense, 20.0) == "full_file"


def test_word_timestamp_offset_preserves_relative_gaps() -> None:
    words = [
        Word("a", 0.0, 0.1, "en"),
        Word("b", 0.5, 0.7, "en"),
    ]
    shifted = offset_words_to_timeline(words, 12.0)
    assert abs((shifted[1].start_s - shifted[0].start_s) - 0.5) < 1e-9
    assert shifted[0].start_s == 12.0


def test_ecapa_batch_order_preserved_without_model(monkeypatch) -> None:
    """Ordering contract: outputs[i] corresponds to waveforms[i] (length-bucketed batches)."""
    from classroom_analytics.pipeline import embeddings as emb

    class FakeClf:
        def encode_batch(self, batch, wav_lens=None):
            import torch

            out = []
            for i in range(batch.shape[0]):
                v = torch.zeros(1, 192)
                # Two nonzero dims so L2-norm keeps relative identity.
                v[0, 0] = float(batch[i].mean().item())
                v[0, 1] = 1.0  # fixed — L2 preserves ratio out[0]/out[1] == mean
                out.append(v)
            return torch.stack(out, dim=0)

    monkeypatch.setattr(emb, "_classifier", FakeClf())
    monkeypatch.setattr(emb, "load_ecapa", lambda savedir=None: FakeClf())

    w0 = np.ones(8000, dtype=np.float32) * 0.1
    w1 = np.ones(16000, dtype=np.float32) * 0.2
    w2 = np.ones(12000, dtype=np.float32) * 0.3
    out = emb.embed_waveforms([w0, w1, w2], batch_size=3, min_samples=1000)
    assert out.shape == (3, 192)
    r = out[:, 0] / np.maximum(out[:, 1], 1e-12)
    # Means 0.1, 0.2, 0.3 must map back to indices 0,1,2
    assert r[0] < r[1] < r[2]
