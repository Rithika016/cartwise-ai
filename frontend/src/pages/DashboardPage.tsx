import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiFetch } from "../lib/api";

interface EvalRun {
  id: number;
  run_name: string;
  dataset_version: string;
  provider_mode: string;
  total_cases: number;
  passed_cases: number;
  pass_rate: number;
  metrics_json: {
    avg_latency_ms?: number;
    p95_latency_ms?: number;
    by_category?: Record<string, { total: number; passed: number; pass_rate: number }>;
  };
}

interface SystemSummary {
  catalog_products: number;
  support_documents: number;
  evaluation_cases: number;
  orders_count: number;
  agent_task_runs: number;
  latest_eval_runs: EvalRun[];
}

interface TaskRun {
  id: number;
  intent: string;
  status: string;
  tools_used_json: string[];
  latency_ms: number;
  estimated_cost_usd: number;
  created_at: string;
}

export function DashboardPage() {
  const qc = useQueryClient();

  const summaryQuery = useQuery({
    queryKey: ["eval-summary"],
    queryFn: () => apiFetch<SystemSummary>("/evaluation/summary"),
  });

  const tasksQuery = useQuery({
    queryKey: ["agent-tasks"],
    queryFn: () => apiFetch<TaskRun[]>("/agent/tasks?limit=15"),
  });

  const runEvalMutation = useMutation({
    mutationFn: () =>
      apiFetch<EvalRun>("/evaluation/runs", {
        method: "POST",
        body: JSON.stringify({ run_name: "dashboard-eval", dataset_version: "1.0.0" }),
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["eval-summary"] });
    },
  });

  const s = summaryQuery.data;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-800 bg-slate-900 p-5">
        <div>
          <h1 className="text-xl font-semibold text-white">Evaluation & System Activity Dashboard</h1>
          <p className="mt-1 text-sm text-slate-400">
            Live database metrics, agent task history, and repeatable 105-case evaluation runs.
          </p>
        </div>
        <button
          onClick={() => runEvalMutation.mutate()}
          disabled={runEvalMutation.isPending}
          className="rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-500"
        >
          {runEvalMutation.isPending ? "Running 105 Cases..." : "Run Evaluation Suite"}
        </button>
      </div>

      {s && (
        <div className="grid grid-cols-2 gap-4 md:grid-cols-5">
          {[
            ["Catalog Products", s.catalog_products],
            ["Support Docs", s.support_documents],
            ["Eval Cases", s.evaluation_cases],
            ["Orders", s.orders_count],
            ["Agent Runs", s.agent_task_runs],
          ].map(([label, val]) => (
            <div key={String(label)} className="rounded-xl border border-slate-800 bg-slate-900 p-4">
              <div className="text-xs text-slate-400">{label}</div>
              <div className="mt-1 text-2xl font-bold text-white">{val}</div>
            </div>
          ))}
        </div>
      )}

      <div className="rounded-xl border border-slate-800 bg-slate-900 p-5">
        <h2 className="text-lg font-semibold text-white">Recent Evaluation Runs</h2>
        <div className="mt-3 space-y-3">
          {(s?.latest_eval_runs || []).map((r) => (
            <div key={r.id} className="rounded-lg border border-slate-800 bg-slate-950 p-3 text-sm">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="font-semibold text-white">
                  #{r.id} {r.run_name} ({r.provider_mode})
                </span>
                <span className="rounded bg-emerald-900/50 px-2 py-0.5 text-xs text-emerald-300">
                  {r.passed_cases}/{r.total_cases} Passed ({(r.pass_rate * 100).toFixed(1)}%)
                </span>
              </div>
              <div className="mt-2 flex flex-wrap gap-3 text-xs text-slate-400">
                <span>Avg Latency: {r.metrics_json.avg_latency_ms ?? 0} ms</span>
                <span>P95 Latency: {r.metrics_json.p95_latency_ms ?? 0} ms</span>
                {r.metrics_json.by_category &&
                  Object.entries(r.metrics_json.by_category).map(([cat, st]) => (
                    <span key={cat}>
                      {cat}: {st.passed}/{st.total} ({(st.pass_rate * 100).toFixed(0)}%)
                    </span>
                  ))}
              </div>
            </div>
          ))}
        </div>
      </div>

      <div className="rounded-xl border border-slate-800 bg-slate-900 p-5">
        <h2 className="text-lg font-semibold text-white">Recent Agent Task History</h2>
        <div className="mt-3 overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-slate-800 text-slate-400">
              <tr>
                <th className="py-2">Run ID</th>
                <th>Intent</th>
                <th>Status</th>
                <th>Tools Used</th>
                <th>Latency</th>
                <th>Est. Cost</th>
              </tr>
            </thead>
            <tbody>
              {(tasksQuery.data || []).map((t) => (
                <tr key={t.id} className="border-b border-slate-800/50 text-slate-300">
                  <td className="py-2">#{t.id}</td>
                  <td>{t.intent}</td>
                  <td>{t.status}</td>
                  <td>{t.tools_used_json.join(", ") || "—"}</td>
                  <td>{t.latency_ms} ms</td>
                  <td>${t.estimated_cost_usd.toFixed(6)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
