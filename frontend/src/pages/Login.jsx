import { useState } from "react";
import { useAuth } from "../auth";
import { LangSwitch } from "../components/Layout";
import { Field, Problem, useAction } from "../components/ui";
import { useLang } from "../lang";

export default function Login() {
  const { login, expired } = useAuth();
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
          {expired && !error && <p className="hint">{t("Ta session est terminée. Reconnecte-toi pour continuer.", "Your session has ended. Sign in to continue.")}</p>}
          <Field label={t("E-mail", "Email")}><input type="email" autoComplete="username" required value={email} onChange={(e) => setEmail(e.target.value)} /></Field>
          <Field label={t("Mot de passe", "Password")}><input type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} /></Field>
          <Problem error={error} />
          <button className="primary" disabled={busy}>{t("Se connecter", "Sign in")}</button>
        </form>
      </main>
    </div>
  );
}
