import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Insight } from "../learningApi";
import { ClassroomPage } from "../pages/ClassroomPage";
import { SchoolsPage } from "../pages/SchoolsPage";
import { StudentPage } from "../pages/StudentPage";
import { AiPanel, InsightCard } from "./AiPanel";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

let root: Root;
let host: HTMLElement;
let routes: Record<string, unknown>;
let sent: Array<{ path: string; body: unknown }>;

beforeEach(() => {
  host = document.body.appendChild(document.createElement("div"));
  root = createRoot(host);
  sent = [];
  vi.stubGlobal("fetch", async (path: string, init?: RequestInit) => {
    if (init?.method === "POST") sent.push({ path, body: JSON.parse(String(init.body)) });
    const value = routes[path];
    return new Response(JSON.stringify(value ?? { detail: "You do not have access to this classroom." }), { status: value ? 200 : 403 });
  });
});
afterEach(() => {
  act(() => root.unmount());
  host.remove();
  vi.unstubAllGlobals();
});

async function show(element: React.ReactNode) {
  await act(async () => root.render(<MemoryRouter initialEntries={["/x/id1"]}>{element}</MemoryRouter>));
  await act(async () => new Promise((resolve) => setTimeout(resolve, 10)));
}
const page = (path: string, element: React.ReactNode) => (
  <Routes>
    <Route path={path} element={element} />
  </Routes>
);
const button = (label: string) => [...host.querySelectorAll("button")].find((b) => b.textContent === label);

const insight = (extra: Partial<Insight>): Insight => ({
  insight_id: "i1",
  kind: "ask_materials",
  status: "completed",
  model: "qwen3.5:2b",
  error: null,
  latency_s: 40,
  created_at: "2026-12-29",
  request: { question: "What is a fraction?" },
  payload: null,
  sources: [],
  ...extra,
});

describe("AI results", () => {
  it("shows citations, only cited sources, and how much was removed", async () => {
    await show(
      <InsightCard
        label="Answer"
        row={insight({
          payload: { points: [{ text: "It shows equal parts.", source_ids: ["S1"] }], disclaimer: "Check it.", removed_unsupported: 2 },
          sources: [
            { id: "S1", label: "Notes, p. 1", text: "equal parts", cited: true },
            { id: "S2", label: "Notes, p. 9", text: "unused", cited: false },
          ],
        })}
      />,
    );
    expect(host.textContent).toContain("It shows equal parts.");
    expect(host.textContent).toContain("[S1]");
    expect(host.textContent).toContain("2 unsupported statement(s) were removed");
    expect(host.textContent).not.toContain("p. 9");
  });

  it("keeps the measured point apart from the AI idea", async () => {
    await show(
      <InsightCard
        label="Next steps"
        row={insight({
          payload: { points: [{ action: "Pause longer.", reason: "6 of 9 had no reply.", idea: "Count to five." }], disclaimer: "", removed_unsupported: 0 },
        })}
      />,
    );
    expect(host.textContent).toContain("Pause longer. 6 of 9 had no reply.");
    expect(host.textContent).toContain("AI idea: Count to five.");
  });

  it("says when the material has no answer and shows failures", async () => {
    await show(<InsightCard label="Answer" row={insight({ payload: { found_in_sources: false, points: [], disclaimer: "", removed_unsupported: 0 } })} />);
    expect(host.textContent).toContain("does not answer this");
    await show(<InsightCard label="Answer" row={insight({ status: "failed", error: "The local model took too long." })} />);
    expect(host.textContent).toContain("took too long");
  });

  it("offers no buttons when AI is off", async () => {
    routes = {
      "/api/ai/status": { enabled: false, ready: false, model: null, reason: "No local language model is configured." },
      "/api/ai/insights?scope_type=session&scope_id=id1": { insights: [] },
    };
    await show(<AiPanel scope="session" scopeId="id1" actions={[{ kind: "lesson_summary", label: "Summarise the lesson" }]} />);
    expect(host.textContent).toContain("AI features are off. No local language model is configured.");
    expect(button("Summarise the lesson")).toBeUndefined();
  });

  it("needs a topic before it asks for a quiz, then sends it", async () => {
    routes = {
      "/api/ai/status": { enabled: true, ready: true, model: "qwen3.5:2b" },
      "/api/ai/insights?scope_type=classroom&scope_id=id1": { insights: [] },
      "/api/ai/insights": insight({ kind: "quiz", status: "queued", request: { topic: "fractions" } }),
    };
    await show(<AiPanel scope="classroom" scopeId="id1" actions={[{ kind: "quiz", label: "Draft a quiz", needs: "topic" }]} />);
    expect(button("Draft a quiz")?.disabled).toBe(true);
    const input = host.querySelector("input")!;
    await act(async () => {
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(input, "fractions");
      input.dispatchEvent(new Event("input", { bubbles: true }));
    });
    await act(async () => button("Draft a quiz")!.click());
    expect(sent).toEqual([{ path: "/api/ai/insights", body: { kind: "quiz", scope_type: "classroom", scope_id: "id1", topic: "fractions" } }]);
    expect(host.textContent).toContain("Waiting for its turn");
  });
});

describe("classroom workspace", () => {
  const room = { classroom_id: "id1", name: "Year 8", created_at: "", can_edit: false, ai: {} };
  it("explains a refusal instead of showing an empty page", async () => {
    routes = {};
    await show(page("/x/:classroomId", <ClassroomPage />));
    expect(host.querySelector('[role="alert"]')?.textContent).toBe("You do not have access to this classroom.");
  });

  it("hides changes from someone who can only view", async () => {
    routes = {
      "/api/classrooms/id1": room,
      "/api/classrooms/id1/insights": { teaching: { sessions: [], suggestions: [], disclaimer: "" }, learning: { topics: [] }, evidence: [] },
      "/api/classrooms/id1/students": { students: [] },
      "/api/classrooms/id1/assessments": { assessments: [] },
    };
    await show(page("/x/:classroomId", <ClassroomPage />));
    expect(host.textContent).toContain("Add marks with topics");
    await act(async () => button("Students and marks")!.click());
    await act(async () => new Promise((resolve) => setTimeout(resolve, 10)));
    expect(host.textContent).toContain("No students yet");
    expect(button("Save marks")).toBeUndefined();
  });
});

describe("student and school pages", () => {
  it("labels thin evidence instead of judging it", async () => {
    routes = {
      "/api/students/id1": {
        student: { student_id: "id1", classroom_id: "c", display_name: "Student A" },
        progress: {
          assessments: [],
          overall_pct: 40,
          topics: [{ topic: "Fractions", pct: 40, items_marked: 1, assessments: 1, status: "not_enough_evidence", change_pct: null }],
          disclaimer: "Not ability.",
        },
      },
      "/api/classrooms/c": { can_edit: false },
      "/api/ai/status": { enabled: false, ready: false, model: null, reason: "Off." },
      "/api/ai/insights?scope_type=student&scope_id=id1": { insights: [] },
    };
    await show(page("/x/:studentId", <StudentPage />));
    expect(host.textContent).toContain("Not enough evidence");
    expect(host.textContent).not.toContain("Needs support");
  });

  it("tells someone without a school what to do", async () => {
    routes = { "/api/schools": { schools: [], can_create: false }, "/api/classrooms": { classrooms: [] } };
    await show(<SchoolsPage />);
    expect(host.textContent).toContain("Ask your InteractIQ administrator");
  });
});
