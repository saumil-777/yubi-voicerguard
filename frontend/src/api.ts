import type {
  EvaluateJsonlResponse,
  EvaluationResult,
  HealthResponse,
  PoliciesResponse,
} from "./types";

export const API_BASE =
  import.meta.env.VITE_API_URL?.replace(/\/$/, "") || "http://127.0.0.1:8000";

async function handleResponse<T>(res: Response): Promise<T> {
  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      const data = await res.json();
      if (typeof data?.detail === "string") {
        detail = data.detail;
      } else if (Array.isArray(data?.detail)) {
        detail = data.detail
          .map((d: { loc?: string[]; msg?: string }) =>
            d.loc ? `${d.loc.join(".")}: ${d.msg}` : d.msg
          )
          .join("; ");
      }
    } catch {
      // ignore non-JSON error body
    }
    throw new Error(detail);
  }
  return (await res.json()) as T;
}

export async function fetchHealth(): Promise<HealthResponse> {
  const res = await fetch(`${API_BASE}/health`);
  return handleResponse<HealthResponse>(res);
}

export async function fetchPolicies(): Promise<PoliciesResponse> {
  const res = await fetch(`${API_BASE}/policies`);
  return handleResponse<PoliciesResponse>(res);
}

export async function evaluateJsonlContent(
  content: string
): Promise<EvaluateJsonlResponse> {
  const res = await fetch(`${API_BASE}/evaluate-jsonl`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ content }),
  });
  return handleResponse<EvaluateJsonlResponse>(res);
}

export async function evaluateSingleCall(
  payload: Record<string, unknown>
): Promise<EvaluationResult> {
  const res = await fetch(`${API_BASE}/evaluate`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return handleResponse<EvaluationResult>(res);
}
