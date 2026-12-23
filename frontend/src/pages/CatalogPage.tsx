import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { apiFetch, Product, SearchHit } from "../lib/api";

interface SearchResponse {
  query: string;
  mode: string;
  total_candidates_after_filters: number;
  latency_ms: number;
  hits: SearchHit[];
}

interface CompareResponse {
  items: {
    asin: string;
    title: string;
    brand: string | null;
    live_price_inr: number | null;
    historical_price_inr: number | null;
    ram_gb: number | null;
    storage_gb: number | null;
    battery_hours: number | null;
    rating: number | null;
    in_stock: boolean;
    constraints_met: boolean;
    constraint_violations: string[];
    fit_score: number;
  }[];
  recommended_asin: string | null;
  summary: string;
}

export function CatalogPage() {
  const [query, setQuery] = useState("laptop 16GB RAM long battery");
  const [mode, setMode] = useState<"hybrid" | "lexical" | "semantic">("hybrid");
  const [category, setCategory] = useState("Laptops");
  const [maxPrice, setMaxPrice] = useState("70000");
  const [minRam, setMinRam] = useState("16");
  const [minBattery, setMinBattery] = useState("");
  const [selectedAsins, setSelectedAsins] = useState<string[]>([]);

  const categoriesQuery = useQuery({
    queryKey: ["categories"],
    queryFn: () => apiFetch<string[]>("/products/categories"),
  });

  const searchMutation = useMutation({
    mutationFn: () =>
      apiFetch<SearchResponse>("/products/search", {
        method: "POST",
        body: JSON.stringify({
          query,
          mode,
          filters: {
            category: category || null,
            max_price_inr: maxPrice ? Number(maxPrice) : null,
            min_ram_gb: minRam ? Number(minRam) : null,
            min_battery_hours: minBattery ? Number(minBattery) : null,
          },
          page: 1,
          page_size: 12,
        }),
      }),
  });

  const compareMutation = useMutation({
    mutationFn: () =>
      apiFetch<CompareResponse>("/products/compare", {
        method: "POST",
        body: JSON.stringify({
          asins: selectedAsins,
          max_price_inr: maxPrice ? Number(maxPrice) : null,
          min_ram_gb: minRam ? Number(minRam) : null,
          min_battery_hours: minBattery ? Number(minBattery) : null,
        }),
      }),
  });

  const initialProducts = useQuery({
    queryKey: ["products-initial"],
    queryFn: () => apiFetch<{ items: Product[]; total: number }>("/products?page=1&page_size=12"),
  });

  const toggleCompare = (asin: string) => {
    setSelectedAsins((prev) =>
      prev.includes(asin) ? prev.filter((a) => a !== asin) : prev.length < 5 ? [...prev, asin] : prev
    );
  };

  const hits: SearchHit[] =
    searchMutation.data?.hits ??
    (initialProducts.data?.items.map((p) => ({
      product: p,
      score: 1,
      lexical_score: 1,
      semantic_score: 1,
      matched_constraints: [],
    })) ||
      []);

  return (
    <div className="space-y-6">
      <div className="rounded-xl border border-slate-800 bg-slate-900 p-5">
        <h1 className="text-xl font-semibold text-white">Constraint-First Product Search & Comparison</h1>
        <p className="mt-1 text-sm text-slate-400">
          Hard SQL constraints (price, RAM, battery, category) are enforced before lexical + semantic ranking.
        </p>

        <div className="mt-4 grid grid-cols-1 gap-3 md:grid-cols-6">
          <input
            className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white md:col-span-2"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search products..."
          />
          <select
            className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
            value={category}
            onChange={(e) => setCategory(e.target.value)}
          >
            <option value="">All Categories</option>
            {(categoriesQuery.data || ["Laptops", "Headphones", "Smartphones"]).map((c) => (
              <option key={c} value={c}>
                {c}
              </option>
            ))}
          </select>
          <input
            type="number"
            className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
            value={maxPrice}
            onChange={(e) => setMaxPrice(e.target.value)}
            placeholder="Max ₹ Price"
          />
          <input
            type="number"
            className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
            value={minRam}
            onChange={(e) => setMinRam(e.target.value)}
            placeholder="Min RAM (GB)"
          />
          <select
            className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
            value={mode}
            onChange={(e) => setMode(e.target.value as "hybrid" | "lexical" | "semantic")}
          >
            <option value="hybrid">Hybrid Rank</option>
            <option value="lexical">Lexical Only</option>
            <option value="semantic">Semantic Only</option>
          </select>
        </div>

        <div className="mt-3 flex flex-wrap items-center gap-3">
          <input
            type="number"
            className="w-44 rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
            value={minBattery}
            onChange={(e) => setMinBattery(e.target.value)}
            placeholder="Min Battery (hrs)"
          />
          <button
            onClick={() => searchMutation.mutate()}
            className="rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-500"
          >
            {searchMutation.isPending ? "Searching..." : "Search Catalog"}
          </button>
          {selectedAsins.length >= 2 && (
            <button
              onClick={() => compareMutation.mutate()}
              className="rounded-lg bg-emerald-600 px-4 py-2 text-sm font-medium text-white hover:bg-emerald-500"
            >
              Compare Selected ({selectedAsins.length})
            </button>
          )}
          {searchMutation.data && (
            <span className="text-xs text-slate-400">
              {searchMutation.data.total_candidates_after_filters} candidates matched filters in{" "}
              {searchMutation.data.latency_ms} ms
            </span>
          )}
        </div>
      </div>

      {compareMutation.data && (
        <div className="rounded-xl border border-emerald-800 bg-slate-900 p-5">
          <h2 className="text-lg font-semibold text-emerald-400">AI Constraint Comparison</h2>
          <p className="mt-1 text-sm text-slate-200">{compareMutation.data.summary}</p>
          <div className="mt-3 overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-slate-800 text-slate-400">
                <tr>
                  <th className="py-2">Product</th>
                  <th>Price</th>
                  <th>RAM / SSD</th>
                  <th>Battery</th>
                  <th>Stock</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {compareMutation.data.items.map((item) => (
                  <tr key={item.asin} className="border-b border-slate-800/60">
                    <td className="py-2 font-medium text-white">
                      {item.title} <span className="text-xs text-slate-400">({item.asin})</span>
                    </td>
                    <td>₹{(item.live_price_inr ?? item.historical_price_inr ?? 0).toLocaleString()}</td>
                    <td>
                      {item.ram_gb ? `${item.ram_gb}GB` : "—"} /{" "}
                      {item.storage_gb ? `${item.storage_gb}GB` : "—"}
                    </td>
                    <td>{item.battery_hours ? `${item.battery_hours}h` : "—"}</td>
                    <td>{item.in_stock ? "In Stock" : "Out"}</td>
                    <td>
                      {item.constraints_met ? (
                        <span className="rounded bg-emerald-900/60 px-2 py-0.5 text-xs text-emerald-300">
                          Meets All (Score {item.fit_score})
                        </span>
                      ) : (
                        <span className="text-xs text-rose-400">
                          {item.constraint_violations.join("; ")}
                        </span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
        {hits.map(({ product, score }) => {
          const price = product.live_price_inr ?? product.historical_price_inr;
          const isSelected = selectedAsins.includes(product.asin);
          return (
            <div
              key={product.asin}
              className="flex flex-col justify-between rounded-xl border border-slate-800 bg-slate-900 p-4"
            >
              <div>
                <div className="flex items-center justify-between text-xs text-slate-400">
                  <span>{product.category}</span>
                  <span>{product.asin}</span>
                </div>
                <h3 className="mt-1 font-semibold text-white">{product.title}</h3>
                <p className="mt-1 line-clamp-2 text-xs text-slate-400">{product.description}</p>
                <div className="mt-3 flex flex-wrap gap-2 text-xs">
                  {product.ram_gb && (
                    <span className="rounded bg-slate-800 px-2 py-0.5 text-slate-200">
                      {product.ram_gb}GB RAM
                    </span>
                  )}
                  {product.storage_gb && (
                    <span className="rounded bg-slate-800 px-2 py-0.5 text-slate-200">
                      {product.storage_gb}GB SSD
                    </span>
                  )}
                  {product.battery_hours && (
                    <span className="rounded bg-slate-800 px-2 py-0.5 text-slate-200">
                      {product.battery_hours}h Battery
                    </span>
                  )}
                  {product.rating && (
                    <span className="rounded bg-amber-900/40 px-2 py-0.5 text-amber-300">
                      ★ {product.rating}
                    </span>
                  )}
                </div>
              </div>
              <div className="mt-4 flex items-center justify-between border-t border-slate-800 pt-3">
                <div>
                  <div className="text-base font-bold text-white">
                    {price ? `₹${price.toLocaleString()}` : "Price N/A"}
                  </div>
                  <div className="text-[11px] text-slate-400">
                    {product.price_source === "live_store" ? "Live Store" : "Historical Dataset"} •
                    Stock: {product.inventory?.available_qty ?? 0} • Score {score.toFixed(2)}
                  </div>
                </div>
                <button
                  onClick={() => toggleCompare(product.asin)}
                  className={`rounded-lg px-3 py-1.5 text-xs font-medium ${
                    isSelected
                      ? "bg-emerald-600 text-white"
                      : "border border-slate-700 text-slate-300 hover:bg-slate-800"
                  }`}
                >
                  {isSelected ? "Selected" : "Compare"}
                </button>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
