import { describe, expect, it } from "vitest";

function looksLikeYoutube(url: string): boolean {
  return /youtu(\.be|be\.com)/i.test(url);
}

describe("video URL helpers", () => {
  it("recognizes a YouTube watch URL", () => {
    expect(looksLikeYoutube("https://www.youtube.com/watch?v=dQw4w9wgGcQ")).toBe(true);
  });

  it("rejects an unrelated host", () => {
    expect(looksLikeYoutube("https://example.com/watch?v=dQw4w9wgGcQ")).toBe(false);
  });
});
