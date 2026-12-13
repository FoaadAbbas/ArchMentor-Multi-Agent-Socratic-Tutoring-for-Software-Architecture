import type {
  AnalyzeResponse,
  ArchitectureGraph,
  ChatResponse,
  EvaluateResponse,
  HealthResponse,
  LlmOverride,
  MetricReport,
  SocraticMessage,
} from "./types";

export const API_URL = (process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000").trim().replace(/\/+$/, "");

const OVERRIDE_KEY = "archmentor-llm-override";
const EMPTY_OVERRIDE: LlmOverride = { provider: "", apiKey: "", model: "" };

export function getLlmOverride(): LlmOverride {
  if (typeof window === "undefined") return EMPTY_OVERRIDE;
  try {
    const raw = sessionStorage.getItem(OVERRIDE_KEY);
    if (!raw) return EMPTY_OVERRIDE;
    const parsed = JSON.parse(raw) as Partial<LlmOverride>;
    return {
      provider: parsed.provider ?? "",
      apiKey: parsed.apiKey ?? "",
      model: parsed.model ?? "",
    };
  } catch {
    return EMPTY_OVERRIDE;
  }
}

export function setLlmOverride(override: LlmOverride): void {
  if (typeof window === "undefined") return;
  try {
    if (!override.provider) {
      sessionStorage.removeItem(OVERRIDE_KEY);
    } else {
      sessionStorage.setItem(OVERRIDE_KEY, JSON.stringify(override));
    }
  } catch {
    /* ignore storage errors */
  }
}

function overrideHeaders(): Record<string, string> {
  const ov = getLlmOverride();
  if (!ov.provider) return {};
  const headers: Record<string, string> = { "X-LLM-Provider": ov.provider };
  if (ov.apiKey.trim()) headers["X-LLM-Api-Key"] = ov.apiKey.trim();
  if (ov.model.trim()) headers["X-LLM-Model"] = ov.model.trim();
  return headers;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${API_URL}${path}`, {
      ...init,
      headers: {
        "Content-Type": "application/json",
        ...overrideHeaders(),
        ...(init?.headers ?? {}),
      },
    });
  } catch {
    const local = /localhost|127\.0\.0\.1/.test(API_URL);
    throw new Error(
      local
        ? `Cannot reach the ArchMentor backend at ${API_URL}. Is uvicorn running?`
        : `Cannot reach the ArchMentor backend at ${API_URL}. If it is hosted on a free tier it may be waking up — please retry in ~30 seconds.`,
    );
  }
  if (!res.ok) {
    let detail = `${res.status} ${res.statusText}`;
    try {
      const body = await res.json();
      if (body?.detail) {
        detail = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail, null, 1);
      }
    } catch {
      /* non-JSON error body */
    }
    throw new Error(detail);
  }
  return res.json() as Promise<T>;
}

export const api = {
  health: () => request<HealthResponse>("/api/health"),

  probe: () => request<HealthResponse>("/api/health?probe=true"),

  analyze: (requirements_text: string) =>
    request<AnalyzeResponse>("/api/analyze", {
      method: "POST",
      body: JSON.stringify({ requirements_text }),
    }),

  evaluate: (architecture: ArchitectureGraph, previous_report: MetricReport | null, history: SocraticMessage[]) =>
    request<EvaluateResponse>("/api/evaluate", {
      method: "POST",
      body: JSON.stringify({ architecture, previous_report, history }),
    }),

  chat: (architecture: ArchitectureGraph, report: MetricReport, history: SocraticMessage[], message: string) =>
    request<ChatResponse>("/api/chat", {
      method: "POST",
      body: JSON.stringify({ architecture, report, history, message }),
    }),
};
