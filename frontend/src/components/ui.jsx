// Petits éléments partagés par les écrans
import { useEffect, useState } from "react";
import { api, useApi } from "../api";
import { useLang } from "../lang";

export function Problem({ error, retry }) {
  const { t } = useLang();
  if (!error) return null;
  return (
    <p className="problem" role="alert">
      {error.message ?? error}
      {retry && <button type="button" className="quiet" onClick={retry}>{t("Réessayer", "Try again")}</button>}
    </p>
  );
}

export const Loading = () => {
  const { t } = useLang();
  return <p className="hint" aria-busy="true">{t("Chargement…", "Loading…")}</p>;
};

export function Field({ label, hint, children }) {
  return (
    <label className="field">
      <span>{label}</span>
      {children}
      {hint && <small>{hint}</small>}
    </label>
  );
}

export function useDebounced(value, delay = 250) {
  const [slow, setSlow] = useState(value);
  useEffect(() => {
    const timer = setTimeout(() => setSlow(value), delay);
    return () => clearTimeout(timer);
  }, [value, delay]);
  return slow;
}

// Lance une action : bloque le bouton pendant l'envoi et garde l'erreur à afficher
export function useAction() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const run = async (action) => {
    setBusy(true);
    setError(null);
    try {
      await action();
      return true;
    } catch (e) {
      setError(e);
      return false;
    } finally {
      setBusy(false);
    }
  };
  return { busy, error, run };
}

export function ContactPicker({ value, onChange }) {
  const { t } = useLang();
  const [q, setQ] = useState("");
  const slow = useDebounced(q.trim());
  const { data } = useApi(!value && slow ? "/contacts" : null, { q: slow, limit: 6 });
  if (value) {
    return (
      <div className="field">
        <span>{t("Client", "Customer")}</span>
        <div className="picked">
          <strong>{value.full_name}</strong>
          <button type="button" className="quiet" onClick={() => onChange(null)}>{t("Changer", "Change")}</button>
        </div>
      </div>
    );
  }
  return (
    <div className="field">
      <label>
        <span>{t("Client", "Customer")}</span>
        <input type="search" value={q} onChange={(e) => setQ(e.target.value)} autoComplete="off"
               placeholder={t("Tape un nom, un e-mail ou un téléphone", "Type a name, an email or a phone number")} />
      </label>
      {slow && data && (
        <ul className="picker">
          {data.items.map((c) => (
            <li key={c.id}>
              <button type="button" onClick={() => onChange(c)}>
                <strong>{c.full_name}</strong> <span>{c.email || c.phone}</span>
              </button>
            </li>
          ))}
          {!data.items.length && <li className="hint">{t("Aucun client trouvé.", "No customer found.")}</li>}
        </ul>
      )}
    </div>
  );
}

// « 2026-12-27T14:30 » dans l'heure de l'appareil, pour les champs de date
export function localInput(date) {
  return new Date(date.getTime() - date.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
}
export function tomorrowMorning() {
  const d = new Date();
  d.setDate(d.getDate() + 1);
  d.setHours(9, 0, 0, 0);
  return localInput(d);
}

export const post = (path, body) => api(path, { method: "POST", body });
export const patch = (path, body) => api(path, { method: "PATCH", body });
