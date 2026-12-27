import { useState } from "react";
import { useApi } from "../api";
import { useAuth } from "../auth";
import { PROVINCES, STATUSES, useLang } from "../lang";
import Dialog from "./Dialog";
import { Field, patch, post, Problem, useAction } from "./ui";

// Sert à créer une fiche (sans « contact ») et à la modifier
export default function ContactForm({ contact, name = "", onClose, onSaved }) {
  const { t, lang } = useLang();
  const { user, isManager } = useAuth();
  const companies = useApi("/companies");
  const team = useApi(isManager ? "/team" : null);
  const { busy, error, run } = useAction();
  const [f, setF] = useState({
    full_name: contact?.full_name ?? name, email: contact?.email ?? "", phone: contact?.phone ?? "",
    city: contact?.city ?? "", province: contact?.province ?? "", language: contact?.language ?? lang,
    company_id: contact?.company_id ?? "", owner_id: contact ? contact.owner_id ?? "" : user.id, ...(contact && { status: contact.status }),
  });
  const set = (name) => (e) => setF({ ...f, [name]: e.target.value });

  const submit = (e) => {
    e.preventDefault();
    run(async () => {
      const body = { ...f, company_id: f.company_id ? Number(f.company_id) : null, owner_id: f.owner_id ? Number(f.owner_id) : null };
      if (!isManager) delete body.owner_id;
      onSaved(contact ? await patch(`/contacts/${contact.id}`, body) : await post("/contacts", body));
    });
  };

  return (
    <Dialog title={contact ? t("Modifier la fiche", "Edit customer") : t("Nouveau client", "New customer")} onClose={onClose}>
      <form onSubmit={submit}>
        <Field label={t("Nom complet", "Full name")}><input required minLength={2} maxLength={150} value={f.full_name} onChange={set("full_name")} autoFocus /></Field>
        <div className="pair">
          <Field label={t("E-mail", "Email")}><input type="email" value={f.email} onChange={set("email")} /></Field>
          <Field label={t("Téléphone", "Phone")}><input type="tel" value={f.phone} onChange={set("phone")} /></Field>
        </div>
        <p className="hint">{t("Au moins l'un des deux.", "At least one of the two.")}</p>
        <div className="pair">
          <Field label={t("Ville", "City")}><input maxLength={100} value={f.city} onChange={set("city")} /></Field>
          <Field label={t("Province", "Province")}>
            <select value={f.province} onChange={set("province")}>
              <option value="">{t("Hors Canada ou inconnue", "Outside Canada or unknown")}</option>
              {PROVINCES.map((p) => <option key={p}>{p}</option>)}
            </select>
          </Field>
        </div>
        <div className="pair">
          <Field label={t("Langue des e-mails", "Email language")}>
            <select value={f.language} onChange={set("language")}><option value="fr">Français</option><option value="en">English</option></select>
          </Field>
          <Field label={t("Entreprise", "Company")}>
            <select value={f.company_id} onChange={set("company_id")}>
              <option value="">{t("Aucune", "None")}</option>
              {companies.data?.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
            </select>
          </Field>
        </div>
        {(contact || isManager) && (
          <div className="pair">
            {contact && (
              <Field label={t("Statut", "Status")}>
                <select value={f.status} onChange={set("status")}>
                  {Object.entries(STATUSES).map(([k, v]) => <option key={k} value={k}>{t(...v)}</option>)}
                </select>
              </Field>
            )}
            {isManager && (
              <Field label={t("Responsable", "Owner")}>
                <select value={f.owner_id} onChange={set("owner_id")}>
                  <option value="">{t("Personne", "Nobody")}</option>
                  {team.data?.map((m) => <option key={m.id} value={m.id}>{m.full_name}</option>)}
                </select>
              </Field>
            )}
          </div>
        )}
        <Problem error={error} />
        <div className="actions"><button className="primary" disabled={busy}>{contact ? t("Enregistrer", "Save") : t("Créer la fiche", "Create customer")}</button></div>
      </form>
    </Dialog>
  );
}
