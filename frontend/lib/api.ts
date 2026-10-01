const configuredApiUrl = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000/api";
const apiOrigin = /^https?:\/\//i.test(configuredApiUrl)
  ? configuredApiUrl
  : `https://${configuredApiUrl}`;
const normalizedApiOrigin = apiOrigin.replace(/\/+$/, "");
export const API_BASE_URL = `${normalizedApiOrigin}${normalizedApiOrigin.endsWith("/api") ? "" : "/api"}`;
export const API_HEALTH_URL = `${normalizedApiOrigin.replace(/\/api$/, "")}/health`;

export type ErrorItem = {
  original: string;
  corrected: string;
  confidence: number;
  reason: string;
  category: "spelling" | "grammar" | "punctuation" | "word_choice";
  start?: number | null;
  end?: number | null;
};
export type CorrectionResult = {
  original: string;
  corrected: string;
  errors: ErrorItem[];
  total_errors: number;
  profile_matches: string[];
  engine?: "fallback" | "ollama" | "openai";
};
export type Analytics = {
  user_id: string;
  total_corrections: number;
  common_mistakes: { original: string; corrected: string; count: number }[];
};
export type CustomCorrection = {
  id: number;
  original: string;
  corrected: string;
  created_at: string;
};

export type UserSettings = {
  auto_correct_spelling: boolean;
  auto_correct_punctuation: boolean;
  confidence_threshold: number;
  save_history: boolean;
  corrections_enabled: boolean;
};

export type Account = {
  id: string;
  email: string;
  settings?: UserSettings;
};

const TOKEN_KEY = "spellsense_access_token";

function getToken(): string | null {
  return typeof window === "undefined" ? null : window.sessionStorage.getItem(TOKEN_KEY);
}

export function hasStoredSession(): boolean {
  return getToken() !== null;
}

export function clearSession(): void {
  if (typeof window !== "undefined") window.sessionStorage.removeItem(TOKEN_KEY);
}

async function apiFetch(path: string, init: RequestInit = {}): Promise<Response> {
  const headers = new Headers(init.headers);
  const token = getToken();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  if (init.body && !headers.has("Content-Type")) headers.set("Content-Type", "application/json");
  const response = await fetch(`${API_BASE_URL}${path}`, { ...init, headers });
  if (response.status === 401) {
    clearSession();
    if (typeof window !== "undefined") window.dispatchEvent(new Event("spellsense:session-expired"));
  }
  return response;
}

async function responseError(response: Response): Promise<Error> {
  const data = await response.json().catch(() => ({}));
  return new Error(data.detail || "API error");
}

async function jsonRequest<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await apiFetch(path, init);
  if (!response.ok) throw await responseError(response);
  return response.status === 204 ? undefined as T : response.json();
}

export async function registerAccount(email: string, password: string): Promise<Account> {
  const session = await jsonRequest<{ access_token: string; user: Account }>("/auth/register", {
    method: "POST",
    body: JSON.stringify({ email, password }),
  });
  window.sessionStorage.setItem(TOKEN_KEY, session.access_token);
  return session.user;
}

export async function loginAccount(email: string, password: string): Promise<Account> {
  const session = await jsonRequest<{ access_token: string; user: Account }>("/auth/login", {
    method: "POST",
    body: JSON.stringify({ email, password }),
  });
  window.sessionStorage.setItem(TOKEN_KEY, session.access_token);
  return session.user;
}

export async function getCurrentAccount(): Promise<Account> {
  return jsonRequest<Account>("/auth/me");
}

export async function logoutAccount(): Promise<void> {
  try {
    await jsonRequest<void>("/auth/logout", { method: "POST" });
  } finally {
    clearSession();
  }
}

export async function correctText(body: object): Promise<CorrectionResult> {
  return jsonRequest<CorrectionResult>("/correct", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export async function getAnalytics(): Promise<Analytics> {
  return jsonRequest<Analytics>("/analytics/me", { cache: "no-store" });
}

export async function getUserSettings(): Promise<UserSettings> {
  return jsonRequest<UserSettings>("/auth/settings", { cache: "no-store" });
}

export async function saveUserSettings(settings: UserSettings): Promise<UserSettings> {
  return jsonRequest<UserSettings>("/auth/settings", {
    method: "PUT",
    body: JSON.stringify(settings),
  });
}

export async function getCustomCorrections(): Promise<CustomCorrection[]> {
  return jsonRequest<CustomCorrection[]>("/custom-corrections", { cache: "no-store" });
}

export async function saveCustomCorrection(
  original: string,
  corrected: string,
): Promise<CustomCorrection> {
  return jsonRequest<CustomCorrection>("/custom-corrections", {
    method: "POST",
    body: JSON.stringify({ original, corrected }),
  });
}

export async function deleteCustomCorrection(id: number): Promise<void> {
  return jsonRequest<void>(`/custom-corrections/${id}`, {
    method: "DELETE",
  });
}

export async function reportIncorrectSuggestion(
  original: string,
  suggested: string,
  category: ErrorItem["category"],
): Promise<void> {
  await jsonRequest("/feedback/incorrect-suggestion", {
    method: "POST",
    body: JSON.stringify({ original, suggested, category }),
  });
}

export async function exportAccountData(): Promise<Record<string, unknown>> {
  return jsonRequest("/auth/export");
}

export async function deleteCorrectionHistory(): Promise<void> {
  return jsonRequest("/auth/history", { method: "DELETE" });
}

export async function deleteAccount(): Promise<void> {
  return jsonRequest("/auth/account", { method: "DELETE" });
}

export async function changeAccountEmail(
  email: string,
  current_password: string,
): Promise<Account> {
  return jsonRequest("/auth/me/email", {
    method: "PUT",
    body: JSON.stringify({ email, current_password }),
  });
}

export async function changeAccountPassword(
  current_password: string,
  new_password: string,
): Promise<void> {
  return jsonRequest("/auth/me/password", {
    method: "PUT",
    body: JSON.stringify({ current_password, new_password }),
  });
}
