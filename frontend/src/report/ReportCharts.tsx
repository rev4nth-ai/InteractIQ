import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Scatter, ScatterChart, Tooltip, XAxis, YAxis } from "recharts";
import type { Metrics, Question } from "../types";
import { ChartCard } from "./parts";

/** Loaded after the page itself, because the chart library is larger than everything else here. */
export default function ReportCharts({ metrics, questions }: { metrics: Metrics; questions: Question[] }) {
  const questionData = [
    { name: "Teacher", count: metrics.questions_teacher ?? 0 },
    { name: "Student", count: metrics.questions_student ?? 0 },
  ];
  const points = questions.map((question) => ({
    time: Number(question.start_s.toFixed(1)),
    role: question.asker_role === "teacher" ? 2 : question.asker_role === "student" ? 1 : 0,
    text: question.text,
  }));
  return (
    <section className="grid gap-4 lg:grid-cols-2">
      <ChartCard title="Question distribution">
        <ResponsiveContainer width="100%" height={240}>
          <BarChart data={questionData}>
            <CartesianGrid stroke="#e4e9f1" vertical={false} />
            <XAxis dataKey="name" />
            <YAxis allowDecimals={false} />
            <Tooltip />
            <Bar dataKey="count" fill="#0f8a6a" radius={[6, 6, 0, 0]} />
          </BarChart>
        </ResponsiveContainer>
      </ChartCard>
      <ChartCard title="Question activity over time">
        <ResponsiveContainer width="100%" height={240}>
          <ScatterChart>
            <CartesianGrid stroke="#e4e9f1" />
            <XAxis dataKey="time" name="Time" unit="s" type="number" />
            <YAxis dataKey="role" domain={[0, 2]} ticks={[0, 1, 2]} tickFormatter={(value) => ["Unclear", "Student", "Teacher"][value] ?? ""} width={70} />
            <Tooltip cursor={{ strokeDasharray: "3 3" }} />
            <Scatter data={points} fill="#3157d5" />
          </ScatterChart>
        </ResponsiveContainer>
      </ChartCard>
    </section>
  );
}
