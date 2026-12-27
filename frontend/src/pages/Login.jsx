import { useState } from "react";
import { useAuth } from "../auth";
import { LangSwitch } from "../components/Layout";
import { Field, Problem, useAction } from "../components/ui";
import { ROLES, useLang } from "../lang";

export default function Login() {
  const { login, expired, config } = useAuth();
  const { t } = useLang();
  const { busy, error, run } = useAction();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  return (
    <div className="login">
      <div className="login-brand"><img src="/logo.png" alt="Kamershoes" /></div>
      <main>
        <LangSwitch />
        <form onSubmit={(e) => { e.preventDefault(); run(() => login(email, password)); }}>
          <h1>ClientFlow</h1>
          <p className="lead">{t("Les clients de Kamershoes Canada, et ce qu'il reste à faire pour chacun.", "Kamershoes Canada's customers, and what to do next for each one.")}</p>
          {config.waiting && <p className="demo-login" aria-busy="true">{t("La démo se prépare, quelques secondes…", "Getting the demo ready, a few seconds…")}</p>}
          {config.demo && (
            <div className="demo-login">
              <p><strong>{t("Essaie la démo en un clic", "Try the demo in one click")}</strong></p>
              {config.accounts.map((a) => (
                <button type="button" key={a.email} className="primary" disabled={busy} onClick={() => run(() => login(a.email, config.password))}>
                  {t("Entrer comme", "Enter as")} {t(...ROLES[a.role]).toLowerCase()}
                </button>
              ))}
              <p className="hint">{t("Données fictives, remises à zéro chaque nuit. Aucun e-mail ne part.", "Made-up data, reset every night. No emails are sent.")}</p>
            </div>
          )}
          {expired && !error && <p className="hint">{t("Ta session est terminée. Reconnecte-toi pour continuer.", "Your session has ended. Sign in to continue.")}</p>}
          <Field label={t("E-mail", "Email")}><input type="email" autoComplete="username" required value={email} onChange={(e) => setEmail(e.target.value)} /></Field>
          <Field label={t("Mot de passe", "Password")}><input type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} /></Field>
          <Problem error={error} />
          <button className={config.demo ? "" : "primary"} disabled={busy}>{t("Se connecter", "Sign in")}</button>
        </form>
      </main>
    </div>
  );
}
