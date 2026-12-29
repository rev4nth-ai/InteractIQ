import { describe, expect, it } from "vitest";
import { V1_RECORDINGS } from "./v1Evaluation";

describe("v1 evaluation showcase", () => {
  it("keeps the labelled A/B/C scores from the saved evaluation files", () => {
    expect(V1_RECORDINGS.map((row) => row.eval.recording_id)).toEqual(["yt_rec_a", "yt_rec_b", "yt_rec_c"]);
    expect(V1_RECORDINGS[0].eval.der).toBeCloseTo(0.1456, 4);
    expect(V1_RECORDINGS[1].eval.questions_teacher.f1).toBeCloseTo(0.8095, 4);
    expect(V1_RECORDINGS[2].eval.speaker_count_pred).toBe(2);
    expect(V1_RECORDINGS[1].studentTalkS).toBe(24.4);
  });
});
