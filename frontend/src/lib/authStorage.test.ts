import { describe, expect, it, beforeEach } from "vitest";
import { accessToken, readAuth, readAuthCallback, writeAuth } from "./auth";

describe("auth session persistence", () => {
  beforeEach(() => {
    localStorage.clear();
  });

  it("stores and restores tokens across reloads", () => {
    writeAuth({
      access_token: "token-1",
      refresh_token: "refresh-1",
      expires_at: Date.now() + 60_000,
      profile: { user_id: "user-1", role: "teacher", email: "teacher@example.com" },
    });
    expect(accessToken()).toBe("token-1");
    expect(readAuth()?.profile?.role).toBe("teacher");
  });

  it("reads confirmation tokens from the email redirect hash", () => {
    window.location.hash = "#access_token=token-2&refresh_token=refresh-2&expires_in=1200&type=signup";
    const callback = readAuthCallback();
    expect(callback?.access_token).toBe("token-2");
    expect(callback?.type).toBe("signup");
    window.location.hash = "";
  });

  it("clears the session on logout", () => {
    writeAuth({
      access_token: "token-1",
      refresh_token: "refresh-1",
      expires_at: Date.now() + 60_000,
      profile: { user_id: "user-1" },
    });
    writeAuth(null);
    expect(readAuth()).toBeNull();
    expect(accessToken()).toBeNull();
  });
});
