import { useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { useApi } from "../api";
import ContactForm from "../components/ContactForm";
import { useToast } from "../components/Toast";
import { Loading, Problem, useDebounced } from "../components/ui";
import { PROVINCES, SOURCES, STATUSES, useLang } from "../lang";

const PAGE = 25;

export default function Contacts() {
  const { t, money, day, plural } = useLang();
  const toast = useToast();
  const navigate = useNavigate();
  const [adding, setAdding] = useState(false);
  // Les filtres sont dans l'adresse : le bouton « Retour » du navigateur les retrouve
  const [search, setSearch] = useSearchParams();
  const [q, setQ] = useState(search.get("q") ?? "");
  const slow = useDebounced(q.trim());
  const filters = { status: search.get("status") ?? "", source: search.get("source") ?? "", province: search.get("province") ?? "" };
  const page = Math.max(Number(search.get("page")) || 1, 1);

  const change = (values) => {
    const next = { q, ...filters, page: "", ...values };
    setSearch(Object.entries(next).filter(([, v]) => v), { replace: true });
  };
  const { data, error, loading, reload } = useApi("/contacts", { q: slow, ...filters, limit: PAGE, offset: (page - 1) * PAGE });
  const filtered = slow || Object.values(filters).some(Boolean);
  const pages = data ? Math.max(Math.ceil(data.total / PAGE), 1) : 1;

  const filter = (name, label, options) => (
    <select aria-label={label} value={filters[name]} onChange={(e) => change({ [name]: e.target.value })}>
      <option value="">{label}</option>
      {options.map(([k, v]) => <option key={k} value={k}>{v}</option>)}
    </select>
  );

  return (
    <>
      <div className="page-head">
        <h1>{t("Clients", "Customers")}</h1>
        <button type="button" className="primary" onClick={() => setAdding(true)}>{t("Ajouter un client", "Add a customer")}</button>
      </div>
      <div className="filters">
        <input type="search" value={q} onChange={(e) => { setQ(e.target.value); change({ q: e.target.value.trim() }); }}
               aria-label={t("Chercher un client", "Search customers")} placeholder={t("Nom, e-mail, téléphone, ville ou entreprise", "Name, email, phone, city or company")} />
        {filter("status", t("Tous les statuts", "All statuses"), Object.entries(STATUSES).map(([k, v]) => [k, t(...v)]))}
        {filter("source", t("Toutes les origines", "All sources"), Object.entries(SOURCES).map(([k, v]) => [k, t(...v)]))}
        {filter("province", t("Toutes les provinces", "All provinces"), PROVINCES.map((p) => [p, p]))}
      </div>
      <Problem error={error} retry={reload} />
      {!data && loading && <Loading />}
      {data && !data.total && (
        <p className="empty">{filtered ? t("Aucun client ne correspond. Essaie avec moins de filtres.", "No customer matches. Try fewer filters.")
          : t("Aucun client pour l'instant. Ajoute le premier, ou attends la prochaine commande de la boutique : sa fiche se créera toute seule.",
              "No customers yet. Add the first one, or wait for the next store order: it will create one for you.")}</p>
      )}
      {data?.total > 0 && (
        <>
          <p className="hint">{plural(data.total, "client", "clients", "customer", "customers")}</p>
          <div className="table-wrap" aria-busy={loading}>
            <table className="list">
              <thead><tr>
                <th>{t("Nom", "Name")}</th><th>{t("Statut", "Status")}</th><th>{t("Origine", "Source")}</th>
                <th>{t("Responsable", "Owner")}</th><th className="num">{t("Achats", "Purchases")}</th><th className="num">{t("Total avant taxes", "Total before tax")}</th><th>{t("Dernier achat", "Last purchase")}</th>
              </tr></thead>
              <tbody>
                {data.items.map((c) => (
                  <tr key={c.id}>
                    <td><Link to={`/clients/${c.id}`}>{c.full_name}</Link><small>{[c.company_name, c.email || c.phone].filter(Boolean).join(", ")}</small></td>
                    <td><span className={`status ${c.status}`}>{t(...STATUSES[c.status])}</span></td>
                    <td>{t(...SOURCES[c.source])}</td>
                    <td>{c.owner_name ?? <span className="hint">{t("Personne", "Nobody")}</span>}</td>
                    <td className="num">{c.purchase_count}</td>
                    <td className="num">{c.purchase_count ? money(c.total_spent) : ""}</td>
                    <td>{c.last_purchase_at ? day(c.last_purchase_at) : ""}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {pages > 1 && (
            <nav className="pager" aria-label={t("Pages", "Pages")}>
              <button type="button" disabled={page <= 1} onClick={() => change({ page: String(page - 1) })}>{t("Précédente", "Previous")}</button>
              <span>{t(`Page ${page} sur ${pages}`, `Page ${page} of ${pages}`)}</span>
              <button type="button" disabled={page >= pages} onClick={() => change({ page: String(page + 1) })}>{t("Suivante", "Next")}</button>
            </nav>
          )}
        </>
      )}
      {adding && <ContactForm onClose={() => setAdding(false)} onSaved={(c) => { toast(t("Fiche créée", "Customer created")); navigate(`/clients/${c.id}`); }} />}
    </>
  );
}
