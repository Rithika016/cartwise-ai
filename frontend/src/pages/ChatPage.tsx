import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiFetch, Citation, ToolTrace } from "../lib/api";

interface ChatResponse {
  conversation_id: number;
  intent: string;
  answer: string;
  citations: Citation[];
  tool_calls: ToolTrace[];
  provider_mode: string;
  latency_ms: number;
}

interface ConversationSummary {
  id: number;
  title: string;
  message_count: number;
  updated_at: string;
}

interface ConversationDetail {
  id: number;
  title: string;
  messages: {
    id: number;
    role: string;
    content: string;
    citations: Citation[];
    tool_calls: ToolTrace[];
  }[];
}

export function ChatPage() {
  const qc = useQueryClient();
  const [conversationId, setConversationId] = useState<number | null>(null);
  const [input, setInput] = useState("");

  const convsQuery = useQuery({
    queryKey: ["conversations"],
    queryFn: () => apiFetch<ConversationSummary[]>("/agent/conversations"),
  });

  const detailQuery = useQuery({
    queryKey: ["conversation", conversationId],
    queryFn: () => apiFetch<ConversationDetail>(`/agent/conversations/${conversationId}`),
    enabled: conversationId !== null,
  });

  const sendMutation = useMutation({
    mutationFn: (msg: string) =>
      apiFetch<ChatResponse>("/agent/chat", {
        method: "POST",
        body: JSON.stringify({ message: msg, conversation_id: conversationId }),
      }),
    onSuccess: (data) => {
      setConversationId(data.conversation_id);
      setInput("");
      qc.invalidateQueries({ queryKey: ["conversations"] });
      qc.invalidateQueries({ queryKey: ["conversation", data.conversation_id] });
    },
  });

  const quickPrompts = [
    "Find a laptop under ₹70,000 with 16GB RAM and good battery life",
    "What is the warranty period for laptop batteries?",
    "Where is my order CW-ORD-1001?",
    "Am I eligible to return order CW-ORD-1001?",
  ];

  return (
    <div className="grid grid-cols-1 gap-5 md:grid-cols-4">
      <div className="rounded-xl border border-slate-800 bg-slate-900 p-4">
        <div className="flex items-center justify-between">
          <h2 className="text-sm font-semibold text-white">Conversations</h2>
          <button
            onClick={() => setConversationId(null)}
            className="rounded bg-indigo-600 px-2 py-1 text-xs text-white"
          >
            + New
          </button>
        </div>
        <div className="mt-3 space-y-2">
          {(convsQuery.data || []).map((c) => (
            <button
              key={c.id}
              onClick={() => setConversationId(c.id)}
              className={`w-full rounded-lg p-2 text-left text-xs ${
                conversationId === c.id
                  ? "bg-indigo-600/30 text-white border border-indigo-500"
                  : "bg-slate-950 text-slate-300 hover:bg-slate-800"
              }`}
            >
              <div className="truncate font-medium">{c.title}</div>
              <div className="text-[11px] text-slate-400">{c.message_count} messages</div>
            </button>
          ))}
        </div>
      </div>

      <div className="flex flex-col rounded-xl border border-slate-800 bg-slate-900 p-4 md:col-span-3">
        <div className="flex flex-wrap gap-2 border-b border-slate-800 pb-3">
          {quickPrompts.map((p) => (
            <button
              key={p}
              onClick={() => sendMutation.mutate(p)}
              className="rounded-full border border-slate-700 bg-slate-950 px-3 py-1 text-xs text-slate-300 hover:border-indigo-500 hover:text-white"
            >
              {p}
            </button>
          ))}
        </div>

        <div className="my-4 flex-1 space-y-4 overflow-y-auto max-h-[520px]">
          {!detailQuery.data?.messages.length && (
            <p className="text-sm text-slate-400">
              Ask CartWise AI about products, warranties, order tracking, or returns.
            </p>
          )}
          {detailQuery.data?.messages.map((m) => (
            <div
              key={m.id}
              className={`rounded-xl p-3 text-sm ${
                m.role === "user"
                  ? "ml-auto max-w-xl bg-indigo-600 text-white"
                  : "mr-auto max-w-2xl border border-slate-800 bg-slate-950 text-slate-100"
              }`}
            >
              <div className="whitespace-pre-wrap">{m.content}</div>
              {m.tool_calls && m.tool_calls.length > 0 && (
                <div className="mt-2 flex flex-wrap gap-1.5">
                  {m.tool_calls.map((t, idx) => (
                    <span
                      key={idx}
                      className="rounded bg-slate-800 px-2 py-0.5 text-[11px] text-sky-300"
                    >
                      Tool: {t.tool_name} ({t.status})
                    </span>
                  ))}
                </div>
              )}
              {m.citations && m.citations.length > 0 && (
                <div className="mt-2 space-y-1 border-t border-slate-800 pt-2">
                  <div className="text-[11px] font-semibold text-emerald-400">Citations</div>
                  {m.citations.map((c, idx) => (
                    <div key={idx} className="text-xs text-slate-400">
                      [{c.doc_code} v{c.doc_version} p.{c.page_number}] {c.title} — {c.section_title}
                    </div>
                  ))}
                </div>
              )}
            </div>
          ))}
        </div>

        <form
          onSubmit={(e) => {
            e.preventDefault();
            if (input.trim()) sendMutation.mutate(input.trim());
          }}
          className="flex gap-2 border-t border-slate-800 pt-3"
        >
          <input
            className="flex-1 rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder="Ask about laptops, warranties, order status, or returns..."
          />
          <button
            type="submit"
            disabled={sendMutation.isPending}
            className="rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-500"
          >
            {sendMutation.isPending ? "Thinking..." : "Send"}
          </button>
        </form>
      </div>
    </div>
  );
}
