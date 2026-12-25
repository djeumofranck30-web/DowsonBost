// Small fetch wrapper around the FastAPI backend (same origin, under /api).

import { getLanguage, t } from "../i18n";

export const API_BASE = (import.meta.env.VITE_API_BASE as string | undefined) ?? "/api";
const TOKEN_KEY = "dowsonbost.token";

export class ApiError extends Error {
  readonly status: number;

  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

export function getToken(): string | null {
  return localStorage.getItem(TOKEN_KEY);
}

export function setToken(token: string | null): void {
  if (token) localStorage.setItem(TOKEN_KEY, token);
  else localStorage.removeItem(TOKEN_KEY);
}

/** FastAPI returns `{detail: "..."}` or `{detail: [{msg, loc}, ...]}` on errors. */
export function errorMessage(body: unknown, fallback: string): string {
  if (body && typeof body === "object" && "detail" in body) {
    const detail = (body as { detail: unknown }).detail;
    if (typeof detail === "string") return detail;
    if (Array.isArray(detail) && detail.length > 0) {
      return detail
        .map((item) => (item && typeof item === "object" && "msg" in item ? String(item.msg) : String(item)))
        .join(" · ");
    }
  }
  return fallback;
}

type Method = "GET" | "POST" | "PATCH" | "PUT" | "DELETE";

async function request(method: Method, path: string, body?: unknown): Promise<Response> {
  const headers: Record<string, string> = { "X-DowsonBost-Lang": getLanguage() };
  const token = getToken();
  if (token) headers.Authorization = `Bearer ${token}`;
  let payload: BodyInit | undefined;
  if (body instanceof FormData) {
    payload = body;
  } else if (body !== undefined) {
    headers["Content-Type"] = "application/json";
    payload = JSON.stringify(body);
  }

  let response: Response;
  try {
    response = await fetch(`${API_BASE}${path}`, { method, headers, body: payload });
  } catch {
    throw new ApiError(0, t("Connexion au service impossible. Vérifiez votre accès à internet, puis réessayez."));
  }
  if (!response.ok) {
    if (response.status === 401 && token) {
      setToken(null);
      window.dispatchEvent(new Event("dowsonbost:logout"));
    }
    // Without a message from the API, the proxy answered: the site is being updated.
    const fallback = [502, 503, 504].includes(response.status)
      ? t("DowsonBost est momentanément indisponible. Réessayez dans une minute.")
      : t("Erreur {status}", { status: response.status });
    throw new ApiError(response.status, errorMessage(await readBody(response), fallback));
  }
  return response;
}

async function readBody(response: Response): Promise<unknown> {
  const text = await response.text();
  if (!text) return null;
  try {
    return JSON.parse(text);
  } catch {
    return text;
  }
}

export async function api<T>(method: Method, path: string, body?: unknown): Promise<T> {
  return (await readBody(await request(method, path, body))) as T;
}

export const get = <T>(path: string) => api<T>("GET", path);
export const post = <T>(path: string, body?: unknown) => api<T>("POST", path, body);
export const patch = <T>(path: string, body?: unknown) => api<T>("PATCH", path, body);
export const put = <T>(path: string, body?: unknown) => api<T>("PUT", path, body);
export const del = <T>(path: string) => api<T>("DELETE", path);

/** Binary resource (e.g. the profile photo), or null when the server has none (404). */
export async function getBlob(path: string): Promise<Blob | null> {
  try {
    return await (await request("GET", path)).blob();
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) return null;
    throw error;
  }
}

/** File built by the server, with the name it gives. */
export async function postForFile(path: string, body: unknown): Promise<{ blob: Blob; filename: string }> {
  const response = await request("POST", path, body);
  const filename = /filename="([^"]+)"/.exec(response.headers.get("Content-Disposition") ?? "")?.[1];
  return { blob: await response.blob(), filename: filename ?? "document.pdf" };
}
