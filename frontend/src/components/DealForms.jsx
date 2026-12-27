import { useState } from "react";
import { useLang } from "../lang";
import Dialog from "./Dialog";
import { ContactPicker, Field, patch, post, Problem, useAction } from "./ui";

export function DealForm({ deal, contact: fixed, onClose, onSaved }) {
  const { t } = useLang();
  const { busy, error, run } = useAction();
  const [contact, setContact] = useState(fixed ?? null);
  const [title, setTitle] = useState(deal?.title ?? "");
  const [amount, setAmount] = useState(deal?.amount ?? "");
  const submit = (e) => {
    e.preventDefault();
    run(async () => {
      const body = { title, amount: amount || "0" };
      onSaved(deal ? await patch(`/deals/${deal.id}`, body) : await post("/deals", { ...body, contact_id: contact.id }));
    });
  };
  return (
    <Dialog title={deal ? t("Modifier la vente en cours", "Edit deal") : t("Nouvelle vente en cours", "New deal")} onClose={onClose}>
      <form onSubmit={submit}>
        {!deal && !fixed && <ContactPicker value={contact} onChange={setContact} />}
        <Field label={t("De quoi s'agit-il ?", "What is it about?")}>
          <input required minLength={2} maxLength={200} value={title} onChange={(e) => setTitle(e.target.value)}
                 placeholder={t("20 paires de mocassins pour la boutique", "20 pairs of loafers for the store")} />
        </Field>
        <Field label={t("Montant estimé, avant taxes ($)", "Estimated amount, before tax ($)")}>
          <input type="number" min="0" max="99999999" step="0.01" value={amount} onChange={(e) => setAmount(e.target.value)} />
        </Field>
        <Problem error={error} />
        <div className="actions"><button className="primary" disabled={busy || (!deal && !contact)}>{deal ? t("Enregistrer", "Save") : t("Créer la vente", "Create deal")}</button></div>
      </form>
    </Dialog>
  );
}

export function LostForm({ deal, onClose, onSaved }) {
  const { t } = useLang();
  const { busy, error, run } = useAction();
  const [reason, setReason] = useState("");
  const ideas = [t("Prix trop élevé", "Price too high"), t("Délai trop long", "Delivery too slow"),
                 t("Pointure indisponible", "Size unavailable"), t("Sans réponse", "No answer")];
  const submit = (e) => {
    e.preventDefault();
    run(async () => onSaved(await post(`/deals/${deal.id}/move`, { stage: "lost", lost_reason: reason })));
  };
  return (
    <Dialog title={t("Pourquoi cette vente est-elle perdue ?", "Why was this deal lost?")} onClose={onClose}>
      <form onSubmit={submit}>
        <p className="hint">{deal.title}, {deal.contact_name}</p>
        <div className="choices">
          {ideas.map((idea) => <button type="button" key={idea} aria-pressed={reason === idea} onClick={() => setReason(idea)}>{idea}</button>)}
        </div>
        <Field label={t("Raison", "Reason")}><input required minLength={2} maxLength={200} value={reason} onChange={(e) => setReason(e.target.value)} /></Field>
        <Problem error={error} />
        <div className="actions"><button className="primary" disabled={busy}>{t("Marquer comme perdue", "Mark as lost")}</button></div>
      </form>
    </Dialog>
  );
}
