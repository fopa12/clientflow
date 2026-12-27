// Client de l'API ClientFlow : ajoute le jeton, et rend les erreurs lisibles dans la langue de l'écran.
import { useCallback, useEffect, useRef, useState } from "react";
import { translateError } from "./errors";

const TOKEN_KEY = "clientflow_token";
export const LANG_KEY = "clientflow_lang";
export const API_BASE = (import.meta.env.VITE_API_URL || "").replace(/\/$/, "");

export const getToken = () => localStorage.getItem(TOKEN_KEY);
export const setToken = (t) => localStorage.setItem(TOKEN_KEY, t);
export const clearToken = () => localStorage.removeItem(TOKEN_KEY);

export class ApiError extends Error {
  constructor(status, detail) {
    super(translateError(detail, localStorage.getItem(LANG_KEY) || "fr"));
    this.status = status;
  }
}

export async function api(path, { method = "GET", body, form, params } = {}) {
  const headers = {};
  const token = getToken();
  if (token) headers.Authorization = `Bearer ${token}`;

  let payload;
  if (form) payload = new URLSearchParams(form);
  else if (body !== undefined) {
    headers["Content-Type"] = "application/json";
    payload = JSON.stringify(body);
  }
  // Les filtres vides ne sont pas envoyés
  const filled = Object.entries(params || {}).filter(([, v]) => v !== "" && v !== null && v !== undefined);
  const query = filled.length ? `?${new URLSearchParams(filled)}` : "";

  let res;
  try {
    res = await fetch(`${API_BASE}/api${path}${query}`, { method, headers, body: payload });
  } catch {
    throw new ApiError(0, "Serveur injoignable");
  }
  if (res.status === 401 && token) {
    clearToken();
    window.dispatchEvent(new Event("clientflow:logout"));
  }
  if (res.status === 204) return null;
  const data = await res.json().catch(() => null);
  if (!res.ok) throw new ApiError(res.status, data?.detail ?? (res.status >= 500 ? "Serveur injoignable" : null));
  return data;
}

// Charge une adresse et la recharge quand elle change. Une réponse en retard ne remplace jamais une plus récente.
export function useApi(path, params) {
  const [state, setState] = useState({ data: null, error: null, loading: Boolean(path) });
  const latest = useRef(0);
  const key = JSON.stringify(params || {});

  const reload = useCallback(async () => {
    const mine = ++latest.current;
    if (!path) return setState({ data: null, error: null, loading: false });
    setState((s) => ({ ...s, loading: true }));
    try {
      const data = await api(path, { params: JSON.parse(key) });
      if (mine === latest.current) setState({ data, error: null, loading: false });
    } catch (error) {
      if (mine === latest.current) setState((s) => ({ data: s.data, error, loading: false }));
    }
  }, [path, key]);

  useEffect(() => { reload(); }, [reload]);
  return { ...state, reload };
}
