"""VAD segment merge helper (no Silero download)."""

from classroom_analytics.pipeline.vad import VadSegment, merge_segments


def test_merge_close_gaps() -> None:
    segs = [
        VadSegment(0.0, 1.0),
        VadSegment(1.1, 2.0),
        VadSegment(3.0, 4.0),
    ]
    merged = merge_segments(segs, merge_gap_s=0.2)
    assert len(merged) == 2
    assert merged[0].start_s == 0.0
    assert merged[0].end_s == 2.0
    assert merged[1].start_s == 3.0


def test_no_merge_large_gap() -> None:
    segs = [VadSegment(0.0, 1.0), VadSegment(2.0, 3.0)]
    merged = merge_segments(segs, merge_gap_s=0.2)
    assert len(merged) == 2
