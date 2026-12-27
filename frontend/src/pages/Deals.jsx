import { useState } from "react";
import { Link } from "react-router-dom";
import { useApi } from "../api";
import { DealForm, LostForm } from "../components/DealForms";
import { useToast } from "../components/Toast";
import { Loading, post, Problem } from "../components/ui";
import { STAGES, useLang } from "../lang";

export default function Deals() {
  const { t, money, moneyShort, plural } = useLang();
  const toast = useToast();
  const board = useApi("/deals/board");
  const [dialog, setDialog] = useState(null); // { type: "new" | "edit" | "lost", deal }
  const [dragged, setDragged] = useState(null);
  const [over, setOver] = useState(null);

  const move = async (deal, stage) => {
    if (deal.stage === stage) return;
    if (stage === "lost") return setDialog({ type: "lost", deal });
    try {
      await post(`/deals/${deal.id}/move`, { stage });
      toast(t(`${deal.title} : ${STAGES[stage][0].toLowerCase()}`, `${deal.title}: ${STAGES[stage][1].toLowerCase()}`));
    } catch (e) {
      toast(e.message, true);
    }
    board.reload();
  };
  const saved = (message) => () => { setDialog(null); toast(message); board.reload(); };
  const empty = board.data?.every((column) => !column.count);

  return (
    <>
      <div className="page-head">
        <h1>{t("Ventes en cours", "Deals")}</h1>
        <button type="button" className="primary" onClick={() => setDialog({ type: "new" })}>{t("Ajouter une vente", "Add a deal")}</button>
      </div>
      <Problem error={board.error} retry={board.reload} />
      {!board.data && board.loading && <Loading />}
      {empty && <p className="empty">{t("Aucune vente en cours. Ajoute une commande en discussion, par exemple 20 paires pour une boutique, et suis-la jusqu'à la signature.",
                                         "No deals yet. Add an order you are discussing, such as 20 pairs for a store, and follow it until it closes.")}</p>}
      {board.data && !empty && (
        <div className="board">
          {board.data.map((column) => (
            <section key={column.stage} className={`${column.stage} ${over === column.stage && dragged?.stage !== column.stage ? "over" : ""}`}
                     onDragOver={(e) => { e.preventDefault(); setOver(column.stage); }}
                     onDragLeave={(e) => !e.currentTarget.contains(e.relatedTarget) && setOver(null)}
                     onDrop={(e) => { e.preventDefault(); setOver(null); if (dragged) move(dragged, column.stage); setDragged(null); }}>
              <header>
                <h2>{t(...STAGES[column.stage])}</h2>
                <p>{column.count ? `${moneyShort(column.amount)} (${column.count})` : t("Vide", "Empty")}</p>
              </header>
              {column.items.map((deal) => (
                <article key={deal.id} draggable className={dragged?.id === deal.id ? "dragged" : ""}
                         onDragStart={(e) => { e.dataTransfer.effectAllowed = "move"; e.dataTransfer.setData("text/plain", deal.title); setDragged(deal); }}
                         onDragEnd={() => { setDragged(null); setOver(null); }}>
                  <button type="button" className="card-title" onClick={() => setDialog({ type: "edit", deal })}>{deal.title}</button>
                  <Link to={`/clients/${deal.contact_id}`} draggable={false}>{deal.contact_name}</Link>
                  <p><strong>{money(deal.amount)}</strong></p>
                  {deal.lost_reason && <p className="hint">{deal.lost_reason}</p>}
                  {!deal.closed_at && deal.days_in_stage > 0 && (
                    <p className={deal.days_in_stage >= 5 ? "stale" : "hint"}>{t("Ici depuis", "Here for")} {plural(deal.days_in_stage, "jour", "jours", "day", "days")}</p>
                  )}
                  <select value={deal.stage} aria-label={t(`Étape de ${deal.title}`, `Stage of ${deal.title}`)} onChange={(e) => move(deal, e.target.value)}>
                    {Object.entries(STAGES).map(([k, v]) => <option key={k} value={k}>{t(...v)}</option>)}
                  </select>
                </article>
              ))}
            </section>
          ))}
        </div>
      )}
      {board.data && !empty && <p className="hint">{t("Glisse une vente vers une autre colonne, ou change son étape dans le menu de la carte. Les ventes fermées restent affichées 30 jours.",
                                                     "Drag a deal to another column, or change its stage from the card's menu. Closed deals stay visible for 30 days.")}</p>}
      {dialog?.type === "new" && <DealForm onClose={() => setDialog(null)} onSaved={saved(t("Vente créée", "Deal created"))} />}
      {dialog?.type === "edit" && <DealForm deal={dialog.deal} onClose={() => setDialog(null)} onSaved={saved(t("Vente enregistrée", "Deal saved"))} />}
      {dialog?.type === "lost" && <LostForm deal={dialog.deal} onClose={() => setDialog(null)} onSaved={saved(t("Vente marquée comme perdue", "Deal marked as lost"))} />}
    </>
  );
}
