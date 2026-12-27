import { useState } from "react";
import { Link } from "react-router-dom";
import { useApi } from "../api";
import { useAuth } from "../auth";
import TaskList, { TaskForm } from "../components/TaskList";
import { useToast } from "../components/Toast";
import { Loading, Problem } from "../components/ui";
import { STAGES, useLang } from "../lang";

export default function Today() {
  const { user, isManager } = useAuth();
  const { t, moneyShort, percent, plural, day } = useLang();
  const toast = useToast();
  const [adding, setAdding] = useState(false);
  const late = useApi("/tasks", { view: "late", assigned_to: user.id });
  const today = useApi("/tasks", { view: "today", assigned_to: user.id });
  const next = useApi("/tasks", { view: "upcoming", assigned_to: user.id, limit: 3 });
  const stats = useApi("/deals/stats");
  const links = useApi(isManager ? "/integrations/status" : null);
  const recent = useApi("/contacts", { limit: 5 });

  const reload = () => { late.reload(); today.reload(); next.reload(); };
  const first = user.full_name.split(" ")[0];
  const lateCount = late.data?.total ?? 0;
  const todayCount = today.data?.total ?? 0;
  const ready = late.data && today.data;
  const toLink = links.data ? Object.values(links.data).reduce((n, l) => n + (l.counts.needs_contact ?? 0), 0) : 0;

  let headline = "…";
  if (ready) {
    if (lateCount) headline = plural(lateCount, "tâche en retard", "tâches en retard", "late task", "late tasks");
    else if (todayCount) headline = plural(todayCount, "tâche aujourd'hui", "tâches aujourd'hui", "task today", "tasks today");
    else headline = t("Rien d'urgent aujourd'hui", "Nothing urgent today");
  }

  return (
    <div className="today">
      <section>
        <p className="lead">{t(`Bonjour ${first}.`, `Hello ${first}.`)}</p>
        <h1 className={lateCount ? "alarm" : ""}>{headline}</h1>
        <button type="button" className="primary" onClick={() => setAdding(true)}>{t("Ajouter une tâche", "Add a task")}</button>
        <Problem error={late.error || today.error} retry={reload} />
        {!ready && !late.error && <Loading />}
        {lateCount > 0 && <><h2>{t("En retard", "Late")}</h2><TaskList tasks={late.data.items} onChanged={reload} /></>}
        {todayCount > 0 && <><h2>{t("Aujourd'hui", "Today")}</h2><TaskList tasks={today.data.items} onChanged={reload} /></>}
        {next.data?.items.length > 0 && <><h2>{t("Ensuite", "Coming up")}</h2><TaskList tasks={next.data.items} onChanged={reload} /></>}
        {ready && !lateCount && !todayCount && !next.data?.items.length && (
          <p className="hint">{t("Note ici les rappels et les relances à faire : ils apparaîtront le bon jour.", "Write down your follow-ups here. They will show up on the right day.")}</p>
        )}
      </section>

      <aside>
        <h2>{t("Ventes en cours", "Deals")}</h2>
        <Problem error={stats.error} retry={stats.reload} />
        {stats.data && (stats.data.created ? (
          <>
            <p className="figure"><strong>{moneyShort(stats.data.open_amount)}</strong> {t("à conclure, sur", "to close, across")} {plural(stats.data.open, "vente", "ventes", "deal", "deals")}</p>
            <Funnel steps={stats.data.funnel} />
            <p>{stats.data.win_rate === null ? t("Aucune vente fermée pour l'instant.", "No closed deals yet.")
              : t(`${percent(stats.data.win_rate)} des ventes fermées sont gagnées.`, `${percent(stats.data.win_rate)} of closed deals were won.`)}</p>
          </>
        ) : <p className="hint">{t("Aucune vente en cours.", "No deals yet.")} <Link to="/ventes">{t("Créer la première", "Create the first one")}</Link></p>)}
        {toLink > 0 && <p className="note">{plural(toLink, "achat sans e-mail attend d'être relié à une fiche.", "achats sans e-mail attendent d'être reliés à une fiche.", "purchase without an email needs to be linked to a customer.", "purchases without an email need to be linked to a customer.")} <Link to="/achats">{t("Les relier", "Link them")}</Link></p>}
        <h2>{t("Derniers clients ajoutés", "Newest customers")}</h2>
        <ul className="plain">
          {recent.data?.items.map((c) => <li key={c.id}><Link to={`/clients/${c.id}`}>{c.full_name}</Link><span>{day(c.created_at)}</span></li>)}
        </ul>
      </aside>
      {adding && <TaskForm onClose={() => setAdding(false)} onSaved={() => { setAdding(false); toast(t("Tâche créée", "Task created")); reload(); }} />}
    </div>
  );
}

function Funnel({ steps }) {
  const { t } = useLang();
  return (
    <table className="funnel">
      <caption>{t("Combien de ventes ont atteint chaque étape", "How many deals reached each stage")}</caption>
      <tbody>
        {steps.map((s) => (
          <tr key={s.stage}>
            <th scope="row">{t(...STAGES[s.stage])}</th>
            <td><div style={{ width: `${Math.max(s.percent, 1)}%` }} /></td>
            <td>{s.reached}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
