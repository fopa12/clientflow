import { useState } from "react";
import { Link } from "react-router-dom";
import { api, useApi } from "../api";
import Dialog from "../components/Dialog";
import { useToast } from "../components/Toast";
import { Field, Loading, post, Problem, useAction } from "../components/ui";
import { useLang } from "../lang";

const put = (path, body) => api(path, { method: "PUT", body });

export default function Emails() {
  const { t } = useLang();
  const [tab, setTab] = useState("rules");
  const status = useApi("/emails/status");
  const templates = useApi("/emails/templates");
  const tabs = { rules: t("Relances automatiques", "Automatic follow-ups"), templates: t("Modèles d'e-mails", "Email templates"), queue: t("Envois", "Sent and waiting") };
  return (
    <>
      <div className="page-head"><h1>{t("E-mails et relances", "Emails and follow-ups")}</h1></div>
      <Problem error={status.error || templates.error} retry={() => { status.reload(); templates.reload(); }} />
      {status.data && <SendingState status={status.data} />}
      <div className="filters"><div className="choices" role="group" aria-label={t("Afficher", "Show")}>
        {Object.entries(tabs).map(([k, label]) => <button type="button" key={k} aria-pressed={tab === k} onClick={() => setTab(k)}>{label}</button>)}
      </div></div>
      {tab === "rules" && <Rules templates={templates.data ?? []} />}
      {tab === "templates" && <Templates templates={templates} />}
      {tab === "queue" && <Queue ready={status.data?.ready} />}
    </>
  );
}

function SendingState({ status }) {
  const { t } = useLang();
  let text;
  if (status.mode === "demo") text = t("Démo : l'envoi est simulé, aucun e-mail ne part.", "Demo: sending is simulated, no emails leave.");
  else if (status.mode === "off") text = t("L'envoi est désactivé : tu peux tout préparer, rien ne partira.", "Sending is off: prepare everything you need, nothing will be sent.");
  else if (status.mode === "folder") text = t("Mode essai : les e-mails sont écrits dans le dossier outbox de ce PC, aucun client ne les reçoit.", "Test mode: emails are written to this computer's outbox folder, no customer receives them.");
  else if (!status.ready) text = t(`Il manque des réglages pour envoyer. ${status.problem}`, `Some settings are missing. ${status.problem}`);
  else text = t("L'envoi est activé : les clients reçoivent ces e-mails.", "Sending is on: customers receive these emails.");
  return <p className={`note spaced ${status.mode === "smtp" && status.ready ? "live" : ""}`}>{text}</p>;
}

// ---------- Relances ----------

const days = (n) => `${n} jour${n > 1 ? "s" : ""}`;
const enDays = (n) => `${n} day${n === 1 ? "" : "s"}`;
const TRIGGERS = {
  contact_created: [(n) => `${days(n)} après l'ajout d'un prospect`, (n) => `${enDays(n)} after a prospect is added`, "Ajout d'un prospect", "Prospect added"],
  purchase: [(n) => `${days(n)} après un achat`, (n) => `${enDays(n)} after a purchase`, "Achat", "Purchase"],
  deal_stale: [(n) => `${days(n)} sans mouvement sur une vente en cours`, (n) => `${enDays(n)} without progress on a deal`, "Vente en cours sans mouvement", "Deal without progress"],
  no_purchase: [(n) => `${days(n)} après le dernier achat`, (n) => `${enDays(n)} after the last purchase`, "Dernier achat", "Last purchase"],
};

function Rules({ templates }) {
  const { t } = useLang();
  const toast = useToast();
  const rules = useApi("/emails/rules");
  const [editing, setEditing] = useState(null);
  const name = Object.fromEntries(templates.map((m) => [m.id, m.name]));

  const toggle = async (rule) => {
    try {
      await put(`/emails/rules/${rule.id}`, { ...rule, is_active: !rule.is_active });
      toast(rule.is_active ? t(`${rule.name} : éteinte`, `${rule.name}: off`) : t(`${rule.name} : allumée`, `${rule.name}: on`));
    } catch (e) {
      toast(e.message, true);
    }
    rules.reload();
  };
  if (!rules.data) return rules.error ? <Problem error={rules.error} retry={rules.reload} /> : <Loading />;
  return (
    <>
      {rules.data.length ? (
        <ul className="rows">
          {rules.data.map((r) => (
            <li key={r.id}>
              <label className="switch"><input type="checkbox" role="switch" checked={r.is_active} onChange={() => toggle(r)} aria-label={r.name} /><span>{r.is_active ? t("Allumée", "On") : t("Éteinte", "Off")}</span></label>
              <div><strong>{r.name}</strong><p className="hint">{t(TRIGGERS[r.trigger][0](r.delay_days), TRIGGERS[r.trigger][1](r.delay_days))}, {t("modèle", "template")} « {name[r.template_id]} »</p></div>
              <button type="button" className="quiet" onClick={() => setEditing(r)}>{t("Modifier", "Edit")}</button>
            </li>
          ))}
        </ul>
      ) : <p className="empty">{t("Aucune relance. Crée d'abord un modèle d'e-mail, puis choisis quand l'envoyer.", "No follow-ups yet. Create an email template first, then choose when to send it.")}</p>}
      <p><button type="button" disabled={!templates.length} onClick={() => setEditing({})}>{t("Ajouter une relance", "Add a follow-up")}</button></p>
      <p className="hint narrow after">{t("Une relance ne part qu'aux clients qui l'acceptent, jamais deux fois, avec au moins 2 jours entre deux e-mails publicitaires. Allumer une relance ne touche pas les événements vieux de plus de 7 jours après l'échéance.",
        "Follow-ups only go to customers who accept them, never twice, with at least 2 days between two marketing emails. Turning one on ignores events more than 7 days past due.")}</p>
      {editing && <RuleForm rule={editing} templates={templates} onClose={() => setEditing(null)} onSaved={(m) => { setEditing(null); toast(m); rules.reload(); }} />}
    </>
  );
}

function RuleForm({ rule, templates, onClose, onSaved }) {
  const { t } = useLang();
  const { busy, error, run } = useAction();
  const [f, setF] = useState({ name: "", trigger: "purchase", delay_days: 14, template_id: templates[0]?.id, is_active: false, ...rule });
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  const submit = (e) => {
    e.preventDefault();
    run(async () => {
      const body = { ...f, delay_days: Number(f.delay_days), template_id: Number(f.template_id) };
      await (rule.id ? put(`/emails/rules/${rule.id}`, body) : post("/emails/rules", body));
      onSaved(t("Relance enregistrée", "Follow-up saved"));
    });
  };
  return (
    <Dialog title={rule.id ? t("Modifier la relance", "Edit follow-up") : t("Nouvelle relance", "New follow-up")} onClose={onClose}>
      <form onSubmit={submit}>
        <Field label={t("Nom", "Name")}><input required minLength={2} maxLength={100} value={f.name} onChange={set("name")} /></Field>
        <div className="pair">
          <Field label={t("Après quel événement", "After which event")}>
            <select value={f.trigger} onChange={set("trigger")}>{Object.entries(TRIGGERS).map(([k, v]) => <option key={k} value={k}>{t(v[2], v[3])}</option>)}</select>
          </Field>
          <Field label={t("Nombre de jours", "Number of days")}><input type="number" required min="0" max="730" value={f.delay_days} onChange={set("delay_days")} /></Field>
        </div>
        <Field label={t("E-mail à envoyer", "Email to send")}>
          <select value={f.template_id} onChange={set("template_id")}>{templates.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}</select>
        </Field>
        <Problem error={error} />
        <div className="actions">
          {rule.id && <button type="button" disabled={busy} onClick={() => run(async () => { await api(`/emails/rules/${rule.id}`, { method: "DELETE" }); onSaved(t("Relance supprimée", "Follow-up deleted")); })}>{t("Supprimer", "Delete")}</button>}
          <button className="primary" disabled={busy}>{t("Enregistrer", "Save")}</button>
        </div>
      </form>
    </Dialog>
  );
}

// ---------- Modèles ----------

function Templates({ templates }) {
  const { t } = useLang();
  const toast = useToast();
  const [editing, setEditing] = useState(null);
  const [preview, setPreview] = useState(null);
  if (!templates.data) return <Loading />;
  return (
    <>
      {templates.data.length ? (
        <ul className="rows">
          {templates.data.map((m) => (
            <li key={m.id}>
              <div><strong>{m.name}</strong><p className="hint">{t(m.subject_fr, m.subject_en)}</p></div>
              <button type="button" className="quiet" onClick={() => setPreview(m)}>{t("Aperçu", "Preview")}</button>
              <button type="button" className="quiet" onClick={() => setEditing(m)}>{t("Modifier", "Edit")}</button>
            </li>
          ))}
        </ul>
      ) : <p className="empty">{t("Aucun modèle pour l'instant.", "No templates yet.")}</p>}
      <p><button type="button" onClick={() => setEditing({})}>{t("Ajouter un modèle", "Add a template")}</button></p>
      {preview && <PreviewDialog template={preview} onClose={() => setPreview(null)} />}
      {editing && <TemplateForm template={editing} onClose={() => setEditing(null)} onSaved={(m) => { setEditing(null); toast(m); templates.reload(); }} />}
    </>
  );
}

function PreviewDialog({ template, onClose }) {
  const { t, lang } = useLang();
  const [language, setLanguage] = useState(lang);
  const { data, error } = useApi(`/emails/templates/${template.id}/preview`, { language });
  return (
    <Dialog title={template.name} onClose={onClose}>
      <div className="choices" role="group" aria-label={t("Langue de l'aperçu", "Preview language")}>
        {[["fr", "Français"], ["en", "English"]].map(([k, v]) => <button type="button" key={k} aria-pressed={language === k} onClick={() => setLanguage(k)}>{v}</button>)}
      </div>
      <Problem error={error} />
      {data && <><p>{t("Objet :", "Subject:")} <strong>{data.subject}</strong></p><iframe className="mail-frame" title={t("Aperçu de l'e-mail", "Email preview")} sandbox="" srcDoc={data.html} /></>}
    </Dialog>
  );
}

function TemplateForm({ template, onClose, onSaved }) {
  const { t } = useLang();
  const { busy, error, run } = useAction();
  const [f, setF] = useState({ name: "", subject_fr: "", body_fr: "", subject_en: "", body_en: "", is_marketing: true, ...template });
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  const submit = (e) => {
    e.preventDefault();
    run(async () => {
      await (template.id ? put(`/emails/templates/${template.id}`, f) : post("/emails/templates", f));
      onSaved(t("Modèle enregistré", "Template saved"));
    });
  };
  return (
    <Dialog wide title={template.id ? t("Modifier le modèle", "Edit template") : t("Nouveau modèle", "New template")} onClose={onClose}>
      <form onSubmit={submit}>
        <Field label={t("Nom du modèle", "Template name")}><input required minLength={2} maxLength={100} value={f.name} onChange={set("name")} /></Field>
        <p className="hint">{t("Tu peux écrire", "You can use")} <code>{"{{first_name}}"}</code>, <code>{"{{full_name}}"}</code> {t("et", "and")} <code>{"{{company}}"}</code>. {t("Le pied de page et le lien de désabonnement s'ajoutent tout seuls.", "The footer and the unsubscribe link are added automatically.")}</p>
        <div className="pair">
          <div className="stack">
            <Field label={t("Objet en français", "Subject in French")}><input lang="fr" required maxLength={200} value={f.subject_fr} onChange={set("subject_fr")} /></Field>
            <Field label={t("Texte en français", "Text in French")}><textarea lang="fr" required rows={11} maxLength={10000} value={f.body_fr} onChange={set("body_fr")} /></Field>
          </div>
          <div className="stack">
            <Field label={t("Objet en anglais", "Subject in English")}><input lang="en" required maxLength={200} value={f.subject_en} onChange={set("subject_en")} /></Field>
            <Field label={t("Texte en anglais", "Text in English")}><textarea lang="en" required rows={11} maxLength={10000} value={f.body_en} onChange={set("body_en")} /></Field>
          </div>
        </div>
        <label className="check"><input type="checkbox" checked={f.is_marketing} onChange={(e) => setF({ ...f, is_marketing: e.target.checked })} />
          <span>{t("E-mail publicitaire", "Marketing email")}<small>{t("À garder coché, sauf pour un message de service demandé par le client. Coché, il ne part qu'avec un accord.", "Keep it checked unless the customer asked for this service message. When checked, it is only sent with consent.")}</small></span></label>
        <Problem error={error} />
        <div className="actions">
          {template.id && <button type="button" disabled={busy} onClick={() => run(async () => { await api(`/emails/templates/${template.id}`, { method: "DELETE" }); onSaved(t("Modèle supprimé", "Template deleted")); })}>{t("Supprimer", "Delete")}</button>}
          <button className="primary" disabled={busy}>{t("Enregistrer", "Save")}</button>
        </div>
      </form>
    </Dialog>
  );
}

// ---------- Envois ----------

function Queue({ ready }) {
  const { t, dayTime, plural } = useLang();
  const toast = useToast();
  const [filter, setFilter] = useState("");
  const { busy, error, run } = useAction();
  const queue = useApi("/emails/queue", { email_status: filter, limit: 100 });
  const states = { pending: t("En attente", "Waiting"), sent: t("Envoyé", "Sent"), failed: t("Échec", "Failed"), cancelled: t("Annulé", "Cancelled") };
  const runNow = () => run(async () => {
    const r = await post("/emails/run");
    toast(r.sent || r.failed ? t(`${plural(r.sent, "e-mail envoyé", "e-mails envoyés", "", "")}${r.failed ? `, ${r.failed} en échec` : ""}`, `${plural(r.sent, "", "", "email sent", "emails sent")}${r.failed ? `, ${r.failed} failed` : ""}`)
      : t("Rien à envoyer aujourd'hui", "Nothing to send today"));
    queue.reload();
  });
  const cancel = async (email) => {
    try { await post(`/emails/queue/${email.id}/cancel`); toast(t("Envoi annulé", "Email cancelled")); } catch (e) { toast(e.message, true); }
    queue.reload();
  };
  return (
    <>
      <div className="filters">
        <select aria-label={t("État", "Status")} value={filter} onChange={(e) => setFilter(e.target.value)}>
          <option value="">{t("Tous les états", "All statuses")}</option>
          {Object.entries(states).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
        </select>
        <button type="button" disabled={busy || !ready} onClick={runNow}>{t("Lancer les relances du jour", "Run today's follow-ups")}</button>
      </div>
      <Problem error={error || queue.error} />
      {!queue.data && queue.loading && <Loading />}
      {queue.data && !queue.data.total && <p className="empty">{t("Aucun envoi ici.", "Nothing here.")}</p>}
      {queue.data?.total > 0 && (
        <div className="table-wrap"><table className="list">
          <thead><tr><th>{t("Client", "Customer")}</th><th>{t("Modèle", "Template")}</th><th>{t("État", "Status")}</th><th>{t("Date", "Date")}</th><th /></tr></thead>
          <tbody>{queue.data.items.map((e) => (
            <tr key={e.id}>
              <td><Link to={`/clients/${e.contact_id}`}>{e.contact_name}</Link></td>
              <td>{e.template_name}<small>{e.rule_name ? t("Relance automatique", "Automatic") : t("Envoyé à la main", "Sent by hand")}</small></td>
              <td><span className={`state ${e.status}`}>{states[e.status]}</span>{e.last_error && <small>{e.last_error}</small>}</td>
              <td>{dayTime(e.sent_at ?? e.send_at)}</td>
              <td>{e.status === "pending" && <button type="button" className="quiet" onClick={() => cancel(e)}>{t("Annuler", "Cancel")}</button>}</td>
            </tr>
          ))}</tbody>
        </table></div>
      )}
    </>
  );
}
