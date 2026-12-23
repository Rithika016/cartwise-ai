import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiFetch } from "../lib/api";

interface Order {
  id: number;
  order_number: string;
  status: string;
  total_inr: number;
  return_window_days: number;
  delivered_at: string | null;
  items: { asin: string; product_title: string; quantity: number; unit_price_inr: number }[];
  shipment_events: { id: number; status: string; location: string; description: string }[];
}

interface ReturnEligibility {
  order_number: string;
  eligible: boolean;
  reason: string;
  estimated_refund_inr: number;
}

export function OrdersPage() {
  const qc = useQueryClient();
  const [selectedOrder, setSelectedOrder] = useState<string>("");
  const [reason, setReason] = useState("Product arrived with defect");
  const [feedback, setFeedback] = useState<string>("");

  const ordersQuery = useQuery({
    queryKey: ["orders"],
    queryFn: () => apiFetch<Order[]>("/orders"),
  });

  const eligQuery = useQuery({
    queryKey: ["return-elig", selectedOrder],
    queryFn: () => apiFetch<ReturnEligibility>(`/orders/${selectedOrder}/return-eligibility`),
    enabled: Boolean(selectedOrder),
  });

  const returnMutation = useMutation({
    mutationFn: (orderNumber: string) =>
      apiFetch<{ return_number: string; status: string; refund_amount_inr: number }>(
        "/orders/returns",
        {
          method: "POST",
          body: JSON.stringify({
            order_number: orderNumber,
            reason,
            idempotency_key: `ui-${orderNumber}-${Date.now()}`,
          }),
        }
      ),
    onSuccess: (res) => {
      setFeedback(`Return ${res.return_number} ${res.status} (Refund ₹${res.refund_amount_inr.toLocaleString()})`);
      qc.invalidateQueries({ queryKey: ["orders"] });
      qc.invalidateQueries({ queryKey: ["return-elig", selectedOrder] });
    },
    onError: (err: Error) => setFeedback(err.message),
  });

  return (
    <div className="space-y-5">
      <div className="rounded-xl border border-slate-800 bg-slate-900 p-5">
        <h1 className="text-xl font-semibold text-white">Orders & Deterministic Return Workflow</h1>
        <p className="mt-1 text-sm text-slate-400">
          Return eligibility and refund amounts are enforced by database-backed policy rules, never by the LLM.
        </p>
        {feedback && (
          <div className="mt-3 rounded-lg border border-indigo-700 bg-indigo-950/50 p-3 text-sm text-indigo-200">
            {feedback}
          </div>
        )}
      </div>

      <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
        {(ordersQuery.data || []).map((o) => (
          <div key={o.order_number} className="rounded-xl border border-slate-800 bg-slate-900 p-4">
            <div className="flex items-center justify-between">
              <span className="font-semibold text-white">{o.order_number}</span>
              <span className="rounded bg-slate-800 px-2 py-0.5 text-xs text-sky-300">
                {o.status}
              </span>
            </div>
            <div className="mt-1 text-sm text-slate-300">
              Total: ₹{o.total_inr.toLocaleString()} • Return Window: {o.return_window_days} days
            </div>
            <div className="mt-2 space-y-1 text-xs text-slate-400">
              {o.items.map((it) => (
                <div key={it.asin}>
                  • {it.product_title} ({it.asin}) × {it.quantity}
                </div>
              ))}
            </div>
            <div className="mt-3 border-t border-slate-800 pt-2 text-xs text-slate-400">
              {o.shipment_events.slice(-2).map((ev) => (
                <div key={ev.id}>
                  [{ev.status}] {ev.location} — {ev.description}
                </div>
              ))}
            </div>
            <div className="mt-3 flex items-center gap-2">
              <button
                onClick={() => setSelectedOrder(o.order_number)}
                className="rounded-lg border border-slate-700 px-3 py-1.5 text-xs text-slate-200 hover:bg-slate-800"
              >
                Check Return Eligibility
              </button>
            </div>

            {selectedOrder === o.order_number && eligQuery.data && (
              <div className="mt-3 rounded-lg border border-slate-700 bg-slate-950 p-3 text-xs">
                <div className={eligQuery.data.eligible ? "text-emerald-400" : "text-rose-400"}>
                  {eligQuery.data.reason}
                </div>
                {eligQuery.data.eligible && (
                  <div className="mt-2 flex gap-2">
                    <input
                      className="flex-1 rounded border border-slate-700 bg-slate-900 px-2 py-1 text-white"
                      value={reason}
                      onChange={(e) => setReason(e.target.value)}
                    />
                    <button
                      onClick={() => returnMutation.mutate(o.order_number)}
                      className="rounded bg-emerald-600 px-3 py-1 font-medium text-white"
                    >
                      Submit Return
                    </button>
                  </div>
                )}
              </div>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}
