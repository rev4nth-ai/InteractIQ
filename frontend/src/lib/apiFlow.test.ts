import { describe, expect, it, vi, afterEach } from "vitest";
import { startAnalyze, uploadRecording } from "../api";

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("automatic submission helpers", () => {
  it("starts analysis through the analyze endpoint", async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({ session_id: "abc", status: "processing" }),
    });
    vi.stubGlobal("fetch", fetchMock);
    const session = await startAnalyze("abc");
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/sessions/abc/analyze",
      expect.objectContaining({ method: "POST" }),
    );
    expect(session.status).toBe("processing");
  });

  it("uploads the finalized recording blob", async () => {
    class FakeXHR {
      status = 200;
      response = { session_id: "abc", status: "uploaded" };
      upload = { onprogress: null as null | ((event: { lengthComputable: boolean; loaded: number; total: number }) => void) };
      onload: null | (() => void) = null;
      onerror: null | (() => void) = null;
      open() {}
      setRequestHeader() {}
      send() {
        this.onload?.();
      }
    }
    vi.stubGlobal("XMLHttpRequest", FakeXHR);
    const session = await uploadRecording("abc", new Blob(["audio"]), "class-recording.webm");
    expect(session.status).toBe("uploaded");
  });
});
