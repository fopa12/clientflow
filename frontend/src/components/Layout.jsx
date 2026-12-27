import { useEffect, useState } from "react";
import { NavLink, Outlet, useLocation } from "react-router-dom";
import { LANG_KEY, useApi } from "../api";
import { useAuth } from "../auth";
import { ROLES, useLang } from "../lang";

export function LangSwitch() {
  const { lang, setLang } = useLang();
  const other = lang === "fr" ? "en" : "fr";
  return (
    <button type="button" className="quiet" lang={other} onClick={() => {
      localStorage.setItem(`${LANG_KEY}_chosen`, "1");
      setLang(other);
    }}>{other === "en" ? "English" : "Français"}</button>
  );
}

export default function Layout() {
  const { user, logout, isManager, config } = useAuth();
  const { t } = useLang();
  const { pathname } = useLocation();
  const [open, setOpen] = useState(false);
  const tasks = useApi("/tasks/summary");
  const { reload } = tasks;

  // La pastille des tâches se met à jour à chaque page, et quand une tâche change
  useEffect(() => { setOpen(false); reload(); window.scrollTo(0, 0); }, [pathname, reload]);
  useEffect(() => {
    window.addEventListener("clientflow:tasks", reload);
    return () => window.removeEventListener("clientflow:tasks", reload);
  }, [reload]);

  const due = (tasks.data?.late ?? 0) + (tasks.data?.today ?? 0);
  return (
    <>
      <a className="skip" href="#content">{t("Aller au contenu", "Skip to content")}</a>
      {config.demo && (
        <p className="demo-bar">{t("Démo : données fictives, remises à zéro chaque nuit.", "Demo: made-up data, reset every night.")} <a href="https://github.com/fopa12/clientflow" target="_blank" rel="noreferrer">{t("Voir le code sur GitHub", "See the code on GitHub")}</a></p>
      )}
      <header className="topbar">
        <NavLink to="/" className="brand"><img src="/logo.png" alt="" /><span>ClientFlow</span></NavLink>
        <button type="button" className="quiet menu" aria-expanded={open} onClick={() => setOpen(!open)}>{t("Menu", "Menu")}</button>
        <div className={`topbar-links ${open ? "open" : ""}`}>
          <nav aria-label={t("Navigation principale", "Main navigation")}>
            <NavLink to="/" end>{t("Aujourd'hui", "Today")}</NavLink>
            <NavLink to="/clients">{t("Clients", "Customers")}</NavLink>
            <NavLink to="/ventes">{t("Ventes en cours", "Deals")}</NavLink>
            <NavLink to="/taches">{t("Tâches", "Tasks")}{due > 0 && <b className="count">{due}</b>}</NavLink>
            {isManager && <NavLink to="/emails">{t("Relances", "Follow-ups")}</NavLink>}
            {isManager && <NavLink to="/achats">{t("Achats reçus", "Purchases")}</NavLink>}
            {user.role === "admin" && <NavLink to="/equipe">{t("Équipe", "Team")}</NavLink>}
          </nav>
          <div className="me">
            <LangSwitch />
            <NavLink to="/compte" title={t("Mon compte", "My account")}><strong>{user.full_name}</strong><small>{t(...ROLES[user.role])}</small></NavLink>
            <button type="button" className="quiet" onClick={logout}>{t("Se déconnecter", "Sign out")}</button>
          </div>
        </div>
      </header>
      <main id="content" tabIndex="-1"><Outlet /></main>
    </>
  );
}
