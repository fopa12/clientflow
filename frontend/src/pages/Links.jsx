import { useState } from "react";
import { useApi } from "../api";
import ContactForm from "../components/ContactForm";
import Dialog from "../components/Dialog";
import { useToast } from "../components/Toast";
import { ContactPicker, Loading, post, Problem, useAction } from "../components/ui";
import { useLang } from "../lang";

const APPS = { kamershoes: "Kamershoes", stockmaster: "StockMaster" };

export default function Links() {
  const { t, dayTime, money, plural } = useLang();
  const toast = useToast();
  const [filter, setFilter] = useState("needs_contact");
  const [linking, setLinking] = useState(null);
  const status = useApi("/integrations/status");
  const events = useApi("/integrations/events", { event_status: filter, limit: 100 });
  const reload = () => { status.reload(); events.reload(); };
  const states = {
    needs_contact: t("À relier", "To link"), failed: t("Illisible", "Unreadable"), applied: t("Sur une fiche", "On a record"),
    anonymous: t("Client de passage", "Walk-in customer"), cancelled: t("Vente annulée", "Sale cancelled"), erased: t("Client effacé", "Customer erased"),
  };
  const retry = async (event) => {
    try {
      const r = await post(`/integrations/events/${event.id}/retry`);
      toast(states[r.status] ?? r.status, r.status === "failed");
    } catch (e) { toast(e.message, true); }
    reload();
  };
  const total = (p) => (p.lines ?? []).reduce((sum, l) => sum + Number(l.unit_price || 0) * Number(l.quantity || 0), 0);

  return (
    <>
      <div className="page-head"><div>
        <h1>{t("Achats reçus", "Incoming purchases")}</h1>
        <p className="lead">{t("Kamershoes et StockMaster envoient ici chaque vente.", "Kamershoes and StockMaster send every sale here.")}</p>
      </div></div>
      <Problem error={status.error || events.error} retry={reload} />
      {status.data && (
        <dl className="apps">
          {Object.entries(APPS).map(([key, name]) => {
            const app = status.data[key];
            const count = Object.values(app.counts).reduce((a, b) => a + b, 0);
            return (
              <div key={key}>
                <dt>{name}</dt>
                <dd className={app.configured ? "yes" : "no"}>{app.configured ? t("Relié", "Connected") : t("Pas encore relié", "Not connected yet")}</dd>
                <dd className="hint">{count ? <>{plural(count, "vente reçue", "ventes reçues", "sale received", "sales received")}, {t("la dernière", "last one")} {dayTime(app.last_event_at)}</> : t("Aucune vente reçue", "No sales received")}</dd>
              </div>
            );
          })}
        </dl>
      )}
      <div className="filters">
        <select aria-label={t("État", "Status")} value={filter} onChange={(e) => setFilter(e.target.value)}>
          <option value="">{t("Tous les états", "All statuses")}</option>
          {Object.entries(states).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
        </select>
      </div>
      {!events.data && events.loading && <Loading />}
      {events.data && !events.data.total && <p className="empty">{filter === "needs_contact" ? t("Tout est relié. Les ventes sans e-mail apparaîtront ici.", "Everything is linked. Sales without an email will show up here.") : t("Aucune vente dans cet état.", "No sales with this status.")}</p>}
      {events.data?.total > 0 && (
        <div className="table-wrap"><table className="list">
          <thead><tr><th>{t("Vente", "Sale")}</th><th>{t("Client indiqué", "Customer given")}</th><th>{t("Articles", "Items")}</th><th className="num">{t("Total avant taxes", "Total before tax")}</th><th>{t("État", "Status")}</th><th /></tr></thead>
          <tbody>{events.data.items.map((e) => (
            <tr key={e.id}>
              <td><strong>{e.external_ref}</strong><small>{APPS[e.source]}, {dayTime(e.created_at)}</small></td>
              <td>{e.payload.customer_name ?? ""}<small>{e.payload.customer_email}</small></td>
              <td>{(e.payload.lines ?? []).map((l, i) => <div key={i}>{l.quantity} × {l.label}</div>)}</td>
              <td className="num">{e.payload.lines ? money(total(e.payload)) : ""}</td>
              <td>{states[e.status] ?? e.status}{e.status === "failed" && <small>{e.message}</small>}</td>
              <td>
                {["needs_contact", "anonymous"].includes(e.status) && <button type="button" onClick={() => setLinking(e)}>{t("Relier à une fiche", "Link to a customer")}</button>}
                {e.status === "failed" && <button type="button" onClick={() => retry(e)}>{t("Réessayer", "Try again")}</button>}
              </td>
            </tr>
          ))}</tbody>
        </table></div>
      )}
      {linking && <LinkDialog event={linking} onClose={() => setLinking(null)} onSaved={(c) => {
        setLinking(null); reload();
        toast(t(`Achat ajouté à la fiche de ${c.full_name}`, `Purchase added to ${c.full_name}`));
      }} />}
    </>
  );
}

function LinkDialog({ event, onClose, onSaved }) {
  const { t } = useLang();
  const { busy, error, run } = useAction();
  const [contact, setContact] = useState(null);
  const [creating, setCreating] = useState(false);
  if (creating) return <ContactForm name={event.payload.customer_name ?? ""} onClose={() => setCreating(false)} onSaved={(c) => { setContact(c); setCreating(false); }} />;
  return (
    <Dialog title={t(`Relier la vente ${event.external_ref}`, `Link sale ${event.external_ref}`)} onClose={onClose}>
      <form onSubmit={(e) => { e.preventDefault(); run(async () => {
        await post(`/integrations/events/${event.id}/link`, { contact_id: contact.id });
        onSaved(contact);
      }); }}>
        <p>{event.payload.customer_name ? t(`Nom donné à la vente : ${event.payload.customer_name}.`, `Name given at the sale: ${event.payload.customer_name}.`) : t("Aucun nom n'a été donné à la vente.", "No name was given at the sale.")}</p>
        <ContactPicker value={contact} onChange={setContact} />
        {!contact && <p><button type="button" className="quiet" onClick={() => setCreating(true)}>{t("Créer une nouvelle fiche", "Create a new customer")}</button></p>}
        <Problem error={error} />
        <div className="actions"><button className="primary" disabled={busy || !contact}>{t("Relier à cette fiche", "Link to this customer")}</button></div>
      </form>
    </Dialog>
  );
}
