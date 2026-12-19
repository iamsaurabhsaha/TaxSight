import type {
  CalculationMode,
  ChatTurn,
  LocalAnswer,
  ModelInfo,
  SavingsDecision,
  EstimateResult,
  PrivacyInfo,
  ReturnDetail,
  ScopeInfo,
  TaxDocument,
  TaxProfile,
  TaxSession,
  WhatIfResult,
} from "./types";

const API_BASE = import.meta.env.VITE_API_URL ?? "";

export class ApiError extends Error {
  status: number;
  detail: unknown;

  constructor(message: string, status: number, detail: unknown) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...init?.headers,
    },
  });

  if (!response.ok) {
    let payload: { detail?: unknown } = {};
    try {
      payload = await response.json();
    } catch {
      // The status text is enough when the response has no JSON body.
    }
    const detail = payload.detail;
    const message =
      typeof detail === "string"
        ? detail
        : typeof detail === "object" && detail && "message" in detail
          ? String((detail as { message: unknown }).message)
          : `TaxSight could not complete that request (${response.status}).`;
    throw new ApiError(message, response.status, detail);
  }

  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}

function fileAsBase64(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      const result = String(reader.result ?? "");
      resolve(result.includes(",") ? result.split(",", 2)[1] : result);
    };
    reader.onerror = () => reject(new Error("The selected file could not be read."));
    reader.readAsDataURL(file);
  });
}

export const api = {
  model: () => request<ModelInfo>("/api/model"),
  testModel: () => request<{connected: boolean}>("/api/model/test", { method: "POST" }),
  general: (question: string, history: ChatTurn[], signal: AbortSignal) =>
    request<LocalAnswer>("/api/general-chat", {
      method: "POST", body: JSON.stringify({question, history}), signal,
    }),

  getPrivacy: () => request<PrivacyInfo>("/api/privacy"),

  listSessions: () => request<TaxSession[]>("/api/sessions"),

  createSession: (payload: { name: string; tax_year: number; demo: boolean }) =>
    request<TaxSession>("/api/sessions", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  getSession: (sessionId: string) => request<ReturnDetail>(`/api/sessions/${sessionId}`),

  answerSavings: (sessionId: string, revision: string, key: string, answer: SavingsDecision, amount?: number) =>
    request<ReturnDetail>(`/api/sessions/${sessionId}/savings/${key}`, {
      method: "PATCH",
      body: JSON.stringify({ answer, amount, revision }),
    }),

  reportUrl: (sessionId: string, estimateId: string) =>
    `${API_BASE}/api/sessions/${sessionId}/estimate/${estimateId}/report.pdf`,

  saveProfile: (sessionId: string, profile: TaxProfile, revision: string) =>
    request<{ profile: TaxProfile; scope: ScopeInfo }>(`/api/sessions/${sessionId}/profile`, {
      method: "PUT",
      headers: { "If-Match": revision },
      body: JSON.stringify(profile),
    }),

  uploadDocument: async (sessionId: string, file: File, docType: string, allowExternalProcessing: boolean) =>
    request<TaxDocument>(`/api/sessions/${sessionId}/documents`, {
      method: "POST",
      body: JSON.stringify({
        filename: file.name,
        content_base64: await fileAsBase64(file),
        doc_type: docType,
        allow_external_processing: allowExternalProcessing,
      }),
    }),

  reviewDocument: (
    sessionId: string,
    documentId: string,
    action: "accept" | "correct" | "reject",
    correctedData?: Record<string, string | number | boolean | null>,
  ) =>
    request<TaxDocument>(`/api/sessions/${sessionId}/documents/${documentId}`, {
      method: "PATCH",
      body: JSON.stringify({ action, corrected_data: correctedData }),
    }),

  calculate: (sessionId: string, mode: CalculationMode) =>
    request<{ result: EstimateResult; scope: ScopeInfo }>(`/api/sessions/${sessionId}/estimate`, {
      method: "POST",
      body: JSON.stringify({ mode }),
    }),

  whatIf: (
    sessionId: string,
    mode: CalculationMode,
    changes: Record<string, number | string | boolean>,
  ) =>
    request<WhatIfResult>(`/api/sessions/${sessionId}/what-if`, {
      method: "POST",
      body: JSON.stringify({ mode, changes }),
    }),

  deleteSession: (sessionId: string, confirmation: string) =>
    request<void>(`/api/sessions/${sessionId}`, {
      method: "DELETE",
      body: JSON.stringify({ confirmation }),
    }),
};
