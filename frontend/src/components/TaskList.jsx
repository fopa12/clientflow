import { useState } from "react";
import { Link } from "react-router-dom";
import { api, useApi } from "../api";
import { useAuth } from "../auth";
import { useLang } from "../lang";
import Dialog from "./Dialog";
import { useToast } from "./Toast";
import { ContactPicker, Field, localInput, patch, post, Problem, tomorrowMorning, useAction } from "./ui";

export const tasksChanged = () => window.dispatchEvent(new Event("clientflow:tasks"));

export function TaskForm({ task, contact: fixed, onClose, onSaved }) {
  const { t } = useLang();
  const { user, isManager } = useAuth();
  const team = useApi(isManager ? "/team" : null);
  const { busy, error, run } = useAction();
  const [contact, setContact] = useState(fixed ?? null);
  const [title, setTitle] = useState(task?.title ?? "");
  const [due, setDue] = useState(task ? localInput(new Date(task.due_at)) : tomorrowMorning());
  const [who, setWho] = useState(task?.assigned_to ?? user.id);
  const submit = (e) => {
    e.preventDefault();
    run(async () => {
      const body = { title, due_at: new Date(due).toISOString(), assigned_to: Number(who) };
      if (task) await patch(`/tasks/${task.id}`, body);
      else await post("/tasks", { ...body, contact_id: contact?.id ?? null });
      tasksChanged();
      onSaved();
    });
  };
  return (
    <Dialog title={task ? t("Modifier la tâche", "Edit task") : t("Nouvelle tâche", "New task")} onClose={onClose}>
      <form onSubmit={submit}>
        <Field label={t("Que faut-il faire ?", "What needs doing?")}>
          <input required autoFocus minLength={2} maxLength={200} value={title} onChange={(e) => setTitle(e.target.value)}
                 placeholder={t("Rappeler pour confirmer la pointure", "Call back to confirm the size")} />
        </Field>
        <div className="pair">
          <Field label={t("Pour quand", "Due")}><input type="datetime-local" required value={due} onChange={(e) => setDue(e.target.value)} /></Field>
          {isManager && (
            <Field label={t("Confiée à", "Assigned to")}>
              <select value={who} onChange={(e) => setWho(e.target.value)}>
                {team.data?.map((m) => <option key={m.id} value={m.id}>{m.full_name}</option>) ?? <option value={who}>…</option>}
              </select>
            </Field>
          )}
        </div>
        {!task && !fixed && <ContactPicker value={contact} onChange={setContact} />}
        <Problem error={error} />
        <div className="actions"><button className="primary" disabled={busy}>{task ? t("Enregistrer", "Save") : t("Créer la tâche", "Create task")}</button></div>
      </form>
    </Dialog>
  );
}

export default function TaskList({ tasks, onChanged, showContact = true }) {
  const { t, dayTime } = useLang();
  const { user } = useAuth();
  const toast = useToast();
  const [editing, setEditing] = useState(null);

  const act = async (action, message) => {
    try {
      await action();
      toast(message);
      tasksChanged();
      onChanged();
    } catch (e) {
      toast(e.message, true);
    }
  };
  const toggle = (task) => act(() => post(`/tasks/${task.id}/${task.done_at ? "reopen" : "done"}`),
    task.done_at ? t("Tâche rouverte", "Task reopened") : t("Tâche terminée", "Task done"));

  return (
    <>
      <ul className="tasks">
        {tasks.map((task) => (
          <li key={task.id} className={task.is_late ? "late" : task.done_at ? "done" : ""}>
            <input type="checkbox" checked={Boolean(task.done_at)} onChange={() => toggle(task)} id={`task-${task.id}`} />
            <div>
              <label htmlFor={`task-${task.id}`}>{task.title}</label>
              <p>
                <time dateTime={task.due_at}>{task.is_late && t("En retard, ", "Late, ")}{dayTime(task.due_at)}</time>
                {showContact && task.contact_id && <Link to={`/clients/${task.contact_id}`}>{task.contact_name}</Link>}
                {task.deal_title && <span>{task.deal_title}</span>}
                {task.assigned_to !== user.id && <span>{task.assignee_name ?? t("Personne", "Nobody")}</span>}
              </p>
            </div>
            <div className="row-actions">
              <button type="button" className="quiet" onClick={() => setEditing(task)}>{t("Modifier", "Edit")}</button>
              <button type="button" className="quiet" onClick={() => act(() => api(`/tasks/${task.id}`, { method: "DELETE" }), t("Tâche supprimée", "Task deleted"))}>{t("Supprimer", "Delete")}</button>
            </div>
          </li>
        ))}
      </ul>
      {editing && <TaskForm task={editing} onClose={() => setEditing(null)} onSaved={() => { setEditing(null); toast(t("Tâche enregistrée", "Task saved")); onChanged(); }} />}
    </>
  );
}
