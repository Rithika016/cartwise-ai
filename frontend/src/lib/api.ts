const API_BASE = "/api/v1";

export function getStoredToken(): string | null {
  return localStorage.getItem("cartwise_token");
}

export function setStoredToken(token: string | null): void {
  if (token) {
    localStorage.setItem("cartwise_token", token);
  } else {
    localStorage.removeItem("cartwise_token");
  }
}

export async function apiFetch<T>(path: string, init: RequestInit = {}): Promise<T> {
  const token = getStoredToken();
  const headers = new Headers(init.headers);
  if (!headers.has("Content-Type") && init.body) {
    headers.set("Content-Type", "application/json");
  }
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  const resp = await fetch(`${API_BASE}${path}`, { ...init, headers });
  if (!resp.ok) {
    const err = await resp.json().catch(() => ({ detail: resp.statusText }));
    throw new Error(err.detail || `Request failed (${resp.status})`);
  }
  return resp.json() as Promise<T>;
}

export interface Product {
  id: number;
  asin: string;
  title: string;
  brand: string | null;
  category: string;
  description: string;
  historical_price_inr: number | null;
  live_price_inr: number | null;
  price_source: string;
  rating: number | null;
  rating_count: number | null;
  ram_gb: number | null;
  storage_gb: number | null;
  battery_hours: number | null;
  processor: string | null;
  inventory?: {
    stock_qty: number;
    available_qty: number;
    warehouse_code: string;
  } | null;
}

export interface SearchHit {
  product: Product;
  score: number;
  lexical_score: number;
  semantic_score: number;
  matched_constraints: string[];
}

export interface Citation {
  doc_code: string;
  title: string;
  doc_version: string;
  page_number: number;
  section_title: string;
  score: number;
  excerpt: string;
}

export interface ToolTrace {
  tool_name: string;
  arguments: Record<string, unknown>;
  status: string;
  summary: string;
}
