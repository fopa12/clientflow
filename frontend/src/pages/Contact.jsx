import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api, useApi } from "../api";
import { useAuth } from "../auth";
import ContactForm from "../components/ContactForm";
import { DealForm } from "../components/DealForms";
import Dialog from "../components/Dialog";
import TaskList, { TaskForm } from "../components/TaskList";
import { useToast } from "../components/Toast";
import { Field, Loading, post, Problem, useAction } from "../components/ui";
import { ACTIVITIES, SOURCES, STAGES, STATUSES, useLang } from "../lang";

export default function Contact() {
  const { id } = useParams();
  const { t, money, day } = useLang();
  const { isManager } = useAuth();
  const toast = useToast();
  const navigate = useNavigate();
  const [dialog, setDialog] = useState(null);
  const contact = useApi(`/contacts/${id}`);
  const timeline = useApi(`/contacts/${id}/timeline`, { limit: 100 });
  const deals = useApi("/deals", { contact_id: id });
  const tasks = useApi("/tasks", { contact_id: id });
  const c = contact.data;

  const reload = () => { contact.reload(); timeline.reload(); deals.reload(); tasks.reload(); };
  const saved = (message) => () => { setDialog(null); toast(message); reload(); };
  if (!c) return contact.error ? <Problem error={contact.error} retry={contact.reload} /> : <Loading />;

  const openDeals = deals.data?.items.filter((d) => !d.closed_at) ?? [];
  return (
    <>
      <p><Link to="/clients">{t("Tous les clients", "All customers")}</Link></p>
      <div className="page-head">
        <div>
          <h1>{c.full_name}</h1>
          <p className="lead">{[t(...STATUSES[c.status]), c.company_name, [c.city, c.province].filter(Boolean).join(" ")].filter(Boolean).join(", ")}</p>
        </div>
        <div className="actions">
          <button type="button" onClick={() => setDialog("edit")}>{t("Modifier", "Edit")}</button>
          <button type="button" onClick={() => setDialog("email")} disabled={!c.email}>{t("Envoyer un e-mail", "Send an email")}</button>
        </div>
      </div>

      <div className="record">
        <aside>
          <dl>
            <dt>{t("E-mail", "Email")}</dt><dd>{c.email ? <a href={`mailto:${c.email}`}>{c.email}</a> : t("Non renseigné", "Not provided")}</dd>
            <dt>{t("Téléphone", "Phone")}</dt><dd>{c.phone ? <a href={`tel:${c.phone.replace(/[^+\d]/g, "")}`}>{c.phone}</a> : t("Non renseigné", "Not provided")}</dd>
            <dt>{t("Achats", "Purchases")}</dt><dd>{c.purchase_count ? `${money(c.total_spent)} (${c.purchase_count})` : t("Aucun", "None")}</dd>
            <dt>{t("Langue des e-mails", "Email language")}</dt><dd>{c.language === "en" ? "English" : "Français"}</dd>
            <dt>{t("Origine", "Source")}</dt><dd>{t(...SOURCES[c.source])}, {day(c.created_at)}</dd>
            <dt>{t("Responsable", "Owner")}</dt><dd>{c.owner_name ?? t("Personne", "Nobody")}</dd>
          </dl>

          <section>
            <h2>{t("E-mails publicitaires", "Marketing emails")}</h2>
            <p className={`consent ${c.can_receive_marketing ? "yes" : "no"}`}>{consentText(c, t, day)}</p>
            <button type="button" className="quiet" onClick={() => setDialog("consent")}>{t("Noter un accord ou un refus", "Record a yes or a no")}</button>
          </section>

          <section>
            <h2>{t("Ventes en cours", "Open deals")}</h2>
            <ul className="plain">
              {openDeals.map((d) => <li key={d.id}><Link to="/ventes">{d.title}</Link><span>{money(d.amount)}<br />{t(...STAGES[d.stage])}</span></li>)}
            </ul>
            <button type="button" className="quiet" onClick={() => setDialog("deal")}>{t("Ajouter une vente", "Add a deal")}</button>
          </section>

          <section>
            <h2>{t("À faire", "To do")}</h2>
            {tasks.data && <TaskList tasks={tasks.data.items} onChanged={reload} showContact={false} />}
            <button type="button" className="quiet" onClick={() => setDialog("task")}>{t("Ajouter une tâche", "Add a task")}</button>
          </section>

          {isManager && <section><button type="button" className="quiet danger" onClick={() => setDialog("delete")}>{t("Supprimer ce client", "Delete this customer")}</button></section>}
        </aside>

        <section>
          <ActivityForm contactId={id} onSaved={timeline.reload} />
          <h2>{t("Historique", "History")}</h2>
          <Problem error={timeline.error} retry={timeline.reload} />
          {timeline.data && <Timeline items={timeline.data} />}
        </section>
      </div>

      {dialog === "edit" && <ContactForm contact={c} onClose={() => setDialog(null)} onSaved={saved(t("Fiche enregistrée", "Customer saved"))} />}
      {dialog === "deal" && <DealForm contact={c} onClose={() => setDialog(null)} onSaved={saved(t("Vente créée", "Deal created"))} />}
      {dialog === "task" && <TaskForm contact={c} onClose={() => setDialog(null)} onSaved={saved(t("Tâche créée", "Task created"))} />}
      {dialog === "consent" && <ConsentForm contact={c} onClose={() => setDialog(null)} onSaved={saved(t("Réponse notée", "Answer recorded"))} />}
      {dialog === "email" && <EmailForm contact={c} onClose={() => setDialog(null)} onSaved={saved(t("E-mail envoyé", "Email sent"))} />}
      {dialog === "delete" && (
        <DeleteDialog contact={c} onClose={() => setDialog(null)}
                      onDeleted={() => { toast(t("Client supprimé", "Customer deleted")); navigate("/clients"); }} />
      )}
    </>
  );
}

function consentText(c, t, day) {
  if (c.consent === "withdrawn") return t("Désabonné. Aucun e-mail publicitaire ne partira.", "Unsubscribed. No marketing email will be sent.");
  if (!c.email) return t("Pas d'adresse e-mail.", "No email address.");
  if (c.consent === "express") return t("A dit oui.", "Said yes.");
  if (c.can_receive_marketing) return t(`Permis jusqu'au ${day(c.consent_expires_at)}, grâce à un achat ou une demande.`, `Allowed until ${day(c.consent_expires_at)}, thanks to a purchase or an inquiry.`);
  if (c.consent === "implied") return t(`Accord expiré le ${day(c.consent_expires_at)}.`, `Consent expired on ${day(c.consent_expires_at)}.`);
  return t("Pas encore d'accord.", "No consent yet.");
}

function ActivityForm({ contactId, onSaved }) {
  const { t } = useLang();
  const toast = useToast();
  const { busy, error, run } = useAction();
  const [type, setType] = useState("note");
  const [content, setContent] = useState("");
  const submit = async (e) => {
    e.preventDefault();
    if (await run(() => post(`/contacts/${contactId}/activities`, { type, content }))) {
      setContent("");
      toast(t("Ajouté à l'historique", "Added to history"));
      onSaved();
    }
  };
  return (
    <form className="composer" onSubmit={submit}>
      <div className="choices" role="group" aria-label={t("Type d'échange", "Type of contact")}>
        {Object.entries(ACTIVITIES).map(([k, v]) => <button type="button" key={k} aria-pressed={type === k} onClick={() => setType(k)}>{t(...v)}</button>)}
      </div>
      <textarea required rows={3} maxLength={5000} value={content} onChange={(e) => setContent(e.target.value)}
                aria-label={t("Ce qui s'est dit", "What was said")} placeholder={t("Ce qui s'est dit, ce qui a été promis", "What was said, what was promised")} />
      <Problem error={error} />
      <button className="primary" disabled={busy || !content.trim()}>{t("Ajouter à l'historique", "Add to history")}</button>
    </form>
  );
}

function Timeline({ items }) {
  const { t, money, dayTime } = useLang();
  if (!items.length) return <p className="hint">{t("Rien pour l'instant. Note ton premier échange avec ce client.", "Nothing yet. Write down your first exchange with this customer.")}</p>;
  const title = (i) => {
    if (i.kind === "activity") return t(...ACTIVITIES[i.title]);
    if (i.kind === "purchase") return t(`Achat ${i.title}`, `Purchase ${i.title}`);
    if (i.kind === "deal") return t(`Vente en cours : ${STAGES[i.title][0].toLowerCase()}`, `Deal: ${STAGES[i.title][1].toLowerCase()}`);
    return { express: t("A accepté les e-mails", "Agreed to emails"), implied: t("E-mails permis pour un temps", "Emails allowed for a while"),
             withdrawn: t("S'est désabonné des e-mails", "Unsubscribed from emails"), none: t("Accord pour les e-mails remis à zéro", "Email consent reset") }[i.title];
  };
  return (
    <ol className="seam">
      {items.map((i, n) => (
        <li key={`${i.kind}-${i.at}-${n}`} className={`${i.kind} ${i.title}`}>
          <p><strong>{title(i)}</strong>{i.kind === "purchase" && <b>{money(i.amount)}</b>}</p>
          {i.detail && <p className="detail">{i.detail}</p>}
          <small><time dateTime={i.at}>{dayTime(i.at)}</time>{i.author && `, ${i.author}`}</small>
        </li>
      ))}
    </ol>
  );
}

function ConsentForm({ contact, onClose, onSaved }) {
  const { t } = useLang();
  const { busy, error, run } = useAction();
  const [kind, setKind] = useState("express");
  const [reason, setReason] = useState("");
  const kinds = [
    ["express", t("Il ou elle a dit oui", "They said yes"), t("Valable jusqu'à un désabonnement.", "Valid until they unsubscribe.")],
    ["inquiry", t("A demandé des renseignements", "They made an inquiry"), t("Valable 6 mois.", "Valid for 6 months.")],
    ["withdrawn", t("Ne veut plus d'e-mails", "They want no more emails"), t("Prend effet tout de suite.", "Takes effect right away.")],
  ];
  return (
    <Dialog title={t("Accord ou refus", "Yes or no")} onClose={onClose}>
      <form onSubmit={(e) => { e.preventDefault(); run(async () => onSaved(await post(`/contacts/${contact.id}/consent`, { kind, reason }))); }}>
        <fieldset className="radios">
          <legend>{t("Que s'est-il passé ?", "What happened?")}</legend>
          {kinds.map(([k, label, hint]) => (
            <label key={k}><input type="radio" name="kind" checked={kind === k} onChange={() => setKind(k)} /><span>{label}<small>{hint}</small></span></label>
          ))}
        </fieldset>
        <Field label={t("Quand et comment ?", "When and how?")} hint={t("Garde une preuve : la loi canadienne peut la demander.", "Keep proof: Canadian law can require it.")}>
          <input required minLength={3} maxLength={200} value={reason} onChange={(e) => setReason(e.target.value)} placeholder={t("Par WhatsApp, le 27 décembre", "By WhatsApp, December 27")} />
        </Field>
        <Problem error={error} />
        <div className="actions"><button className="primary" disabled={busy}>{t("Noter la réponse", "Record the answer")}</button></div>
      </form>
    </Dialog>
  );
}

function EmailForm({ contact, onClose, onSaved }) {
  const { t } = useLang();
  const { busy, error, run } = useAction();
  const templates = useApi("/emails/templates");
  const [chosen, setChosen] = useState("");
  const preview = useApi(chosen ? `/emails/templates/${chosen}/preview` : null, { language: contact.language });
  return (
    <Dialog title={t(`E-mail à ${contact.full_name}`, `Email to ${contact.full_name}`)} onClose={onClose}>
      <form onSubmit={(e) => { e.preventDefault(); run(async () => {
        const sent = await post(`/emails/send/${contact.id}`, { template_id: Number(chosen) });
        if (sent.status !== "sent") throw new Error(t("L'envoi a échoué. Un nouvel essai aura lieu automatiquement.", "Sending failed. It will be retried automatically."));
        onSaved();
      }); }}>
        <Field label={t("Modèle", "Template")}>
          <select required value={chosen} onChange={(e) => setChosen(e.target.value)}>
            <option value="">{t("Choisir un modèle", "Choose a template")}</option>
            {templates.data?.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}
          </select>
        </Field>
        {chosen && preview.data && (
          <div className="mail-preview">
            <p className="hint">{t("Exemple avec un nom fictif. Le vrai e-mail utilisera le nom du client.", "Example with a made-up name. The real email will use the customer's name.")}</p>
            <strong>{preview.data.subject}</strong>
            <pre>{preview.data.text}</pre>
          </div>
        )}
        <Problem error={error} />
        <div className="actions"><button className="primary" disabled={busy || !chosen}>{t("Envoyer l'e-mail", "Send email")}</button></div>
      </form>
    </Dialog>
  );
}

function DeleteDialog({ contact, onClose, onDeleted }) {
  const { t } = useLang();
  const { busy, error, run } = useAction();
  return (
    <Dialog title={t(`Supprimer ${contact.full_name} ?`, `Delete ${contact.full_name}?`)} onClose={onClose}>
      <p>{t("Sa fiche, son historique, ses ventes en cours et ses tâches seront effacés définitivement. Ses commandes restent dans Kamershoes et StockMaster.",
            "The record, its history, deals and tasks will be permanently erased. Orders stay in Kamershoes and StockMaster.")}</p>
      <Problem error={error} />
      <div className="actions">
        <button type="button" onClick={onClose}>{t("Garder la fiche", "Keep the record")}</button>
        <button type="button" className="primary" disabled={busy} onClick={() => run(async () => { await api(`/contacts/${contact.id}`, { method: "DELETE" }); onDeleted(); })}>
          {t("Supprimer définitivement", "Delete permanently")}
        </button>
      </div>
    </Dialog>
  );
}
