import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { api, API_BASE, clearToken, getToken, LANG_KEY, setToken } from "./api";
import { useLang } from "./lang";

const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  const { setLang } = useLang();
  const [user, setUser] = useState(null);
  const [loading, setLoading] = useState(Boolean(getToken()));
  const [expired, setExpired] = useState(false);
  const [config, setConfig] = useState({ demo: false, waiting: Boolean(API_BASE) }); // API_BASE : seulement dans la démo

  // Démo publique ? (lu sans connexion)
  useEffect(() => { api("/config").then(setConfig).catch(() => setConfig({ demo: false })); }, []);

  const logout = useCallback(() => {
    clearToken();
    setUser(null);
  }, []);

  useEffect(() => {
    if (!getToken()) return;
    api("/auth/me").then(setUser).catch(() => {}).finally(() => setLoading(false));
  }, []);

  // Session terminée pendant l'utilisation : retour à la connexion, avec une explication
  useEffect(() => {
    const onExpired = () => { setExpired(true); logout(); };
    window.addEventListener("clientflow:logout", onExpired);
    return () => window.removeEventListener("clientflow:logout", onExpired);
  }, [logout]);

  const login = async (email, password) => {
    const chosen = localStorage.getItem(`${LANG_KEY}_chosen`);
    const { access_token } = await api("/auth/login", { method: "POST", form: { username: email, password } });
    setToken(access_token);
    const me = await api("/auth/me");
    if (!chosen && !config.demo) setLang(me.language === "en" ? "en" : "fr"); // la démo garde la langue du visiteur
    setExpired(false);
    setUser(me);
  };

  const isManager = user?.role === "admin" || user?.role === "manager";
  return <AuthContext.Provider value={{ user, loading, expired, login, logout, isManager, config }}>{children}</AuthContext.Provider>;
}

export const useAuth = () => useContext(AuthContext);
