import { describe, expect, it } from "vitest";
import { day, today } from "../components/ui";
import type { GroundTruthDoc, TimelineTurn, Word } from "../types";
import { addTurn, clock, joinWithNext, moveEdge, notReady, parseClock, speakerChoices, splitTurn, toCsv, type Turn } from "./annotation";
import { decodeCsv } from "./csvFile";
import { transcriptTurns, voiceSamples, wordsByTurn } from "./turns";

const turn = (start_s: number, end_s: number, speaker_id: string, transcript = ""): Turn => ({ start_s, end_s, speaker_id, transcript });
const spans = (turns: Turn[]) => turns.map((t) => [t.start_s, t.end_s, t.speaker_id]);

describe("annotation editing", () => {
  it("reads and writes times", () => {
    expect(clock(75.25)).toBe("1:15.25");
    expect([parseClock("1:15.25"), parseClock("0:01:15"), parseClock("9,5"), parseClock("soon"), parseClock("")]).toEqual([75.25, 75, 9.5, null, null]);
  });

  it("lets a new turn push its neighbours aside", () => {
    const turns = [turn(0, 10, "T", "long"), turn(10, 12, "S1")];
    expect(spans(addTurn(turns, turn(4, 6, "S2")))).toEqual([[0, 4, "T"], [4, 6, "S2"], [6, 10, "T"], [10, 12, "S1"]]);
    expect(spans(addTurn(turns, turn(9, 13, "S2")))).toEqual([[0, 9, "T"], [9, 13, "S2"]]);
    expect(addTurn(turns, turn(5, 5.01, "S2"))).toBe(turns);
  });

  it("cuts, joins, and moves edges without overlaps", () => {
    const turns = [turn(0, 4, "T", "one two three four"), turn(4, 6, "S1", "five")];
    expect(splitTurn(turns, 0, 2).map((t) => t.transcript)).toEqual(["one two", "three four", "five"]);
    expect(splitTurn(turns, 0, 0.01)).toBe(turns);
    expect(joinWithNext(turns, 0)).toEqual([turn(0, 6, "T", "one two three four five")]);
    expect(moveEdge(turns, 0, "end_s", 5, 60)[0].end_s).toBe(4);
    expect(moveEdge(turns, 1, "end_s", 99, 60)[1].end_s).toBe(60);
  });

  it("offers one more student than were used", () => {
    expect(speakerChoices([turn(0, 1, "S6")])).toEqual(["T", "S1", "S2", "S3", "S4", "S5", "S6", "S7", "OVERLAP", "UNKNOWN"]);
  });

  it("says why it cannot be verified yet", () => {
    const doc: GroundTruthDoc = { recording_id: "r", duration_s: 60, review_status: "draft", turns: [turn(0, 4, "OVERLAP")] };
    expect(notReady(doc)).toContain("name");
    expect(notReady({ ...doc, annotator: "AB" })).toContain("at least one turn");
    expect(notReady({ ...doc, annotator: "AB", turns: [turn(0, 4, "T")], scope_start_s: 10, scope_end_s: 60 })).toContain("at least one turn");
    expect(notReady({ ...doc, annotator: "AB", turns: [turn(0, 4, "T")] })).toBeNull();
  });

  it("exports a table that a spreadsheet cannot run", () => {
    const doc: GroundTruthDoc = { recording_id: "r", duration_s: 60, review_status: "draft", turns: [turn(0, 1, "T", '=1+1, "so"'), turn(1, 2, "silence")] };
    expect(toCsv(doc)).toBe('\ufeffstart_s,end_s,speaker,unintelligible,transcript\n0,1,T,,"\'=1+1, ""so"""\n');
  });
});

describe("transcript on the report page", () => {
  const row = (start_s: number, end_s: number, speaker_id: string | null, role: string): TimelineTurn => ({ start_s, end_s, speaker_id, role });
  const word = (text: string, start_s: number, speaker_id: string): Word => ({ text, start_s, end_s: start_s + 0.4, language: "en", speaker_id, role: "teacher" });
  const timeline = [row(0, 2, "T", "teacher"), row(2, 3, null, "silence"), row(3, 5, "T", "teacher"), row(5, 6, "S1", "student"), row(6, 20, "T", "teacher")];

  it("puts every word in exactly one turn", () => {
    const words = [word("a", 0, "T"), word("b", 1.9, "T"), word("c", 4.85, "S1"), word("far", 40, "T")];
    const groups = wordsByTurn(timeline.filter((t) => t.role !== "silence"), words);
    expect(groups.map((g) => g.map((w) => w.text).join())).toEqual(["a,b", "", "c", ""]);
  });

  it("does not start a new entry after a pause", () => {
    expect(transcriptTurns(timeline, [word("a", 0, "T"), word("b", 3.2, "T")]).map((t) => [t.speakerId, t.start, t.text])).toEqual([["T", 0, "a b"], ["S1", 5, ""], ["T", 6, ""]]);
  });

  it("plays at most ten seconds of each voice", () => {
    const speakers = [{ speaker_id: "T", role: "teacher", total_speech_s: 18 }, { speaker_id: "S9", role: "student", total_speech_s: 0 }];
    expect(voiceSamples(speakers, timeline)).toEqual([{ speaker: speakers[0], start: 6, end: 16 }]);
  });
});

describe("files and dates", () => {
  it("reads names from Excel's old encoding and from UTF-8", () => {
    expect(decodeCsv(new Uint8Array([0x4a, 0x6f, 0x73, 0xe9]).buffer)).toBe("José");
    expect(decodeCsv(new TextEncoder().encode("José, आशा").buffer as ArrayBuffer)).toBe("José, आशा");
  });

  it("shows a calendar day as that day", () => {
    expect(day("2026-03-02")).toBe(new Date(2026, 2, 2).toLocaleDateString());
    expect(today()).toMatch(/^\d{4}-\d{2}-\d{2}$/);
  });
});
