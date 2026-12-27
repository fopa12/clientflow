import { useState } from "react";
import { useApi } from "../api";
import { useAuth } from "../auth";
import TaskList, { TaskForm } from "../components/TaskList";
import { useToast } from "../components/Toast";
import { Loading, Problem } from "../components/ui";
import { useLang } from "../lang";

export default function Tasks() {
  const { t } = useLang();
  const { user, isManager } = useAuth();
  const toast = useToast();
  const [view, setView] = useState("open");
  const [who, setWho] = useState(user.id);
  const [adding, setAdding] = useState(false);
  const team = useApi(isManager ? "/team" : null);
  const tasks = useApi("/tasks", { view, assigned_to: who, limit: 100 });
  const views = { open: t("À faire", "To do"), late: t("En retard", "Late"), today: t("Aujourd'hui", "Today"), upcoming: t("À venir", "Upcoming"), done: t("Terminées", "Done") };
  const nothing = {
    open: t("Aucune tâche à faire.", "No tasks to do."), late: t("Aucun retard.", "Nothing late."), today: t("Rien d'autre aujourd'hui.", "Nothing else today."),
    upcoming: t("Rien de prévu.", "Nothing planned."), done: t("Aucune tâche terminée pour l'instant.", "No finished tasks yet."),
  };
  return (
    <>
      <div className="page-head">
        <h1>{t("Tâches", "Tasks")}</h1>
        <button type="button" className="primary" onClick={() => setAdding(true)}>{t("Ajouter une tâche", "Add a task")}</button>
      </div>
      <div className="filters">
        <div className="choices" role="group" aria-label={t("Afficher", "Show")}>
          {Object.entries(views).map(([k, label]) => <button type="button" key={k} aria-pressed={view === k} onClick={() => setView(k)}>{label}</button>)}
        </div>
        {isManager && (
          <select aria-label={t("Personne", "Person")} value={who} onChange={(e) => setWho(e.target.value)}>
            <option value="">{t("Toute l'équipe", "Whole team")}</option>
            {team.data?.map((m) => <option key={m.id} value={m.id}>{m.full_name}</option>)}
          </select>
        )}
      </div>
      <Problem error={tasks.error} retry={tasks.reload} />
      {!tasks.data && tasks.loading && <Loading />}
      {tasks.data && (tasks.data.total ? <TaskList tasks={tasks.data.items} onChanged={tasks.reload} /> : <p className="empty">{nothing[view]}</p>)}
      {adding && <TaskForm onClose={() => setAdding(false)} onSaved={() => { setAdding(false); toast(t("Tâche créée", "Task created")); tasks.reload(); }} />}
    </>
  );
}
