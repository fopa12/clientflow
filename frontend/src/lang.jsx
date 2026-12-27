import { createContext, useContext, useEffect, useMemo, useState } from "react";
import { LANG_KEY } from "./api";

const LangContext = createContext(null);

function firstLang() {
  const saved = localStorage.getItem(LANG_KEY);
  if (saved === "fr" || saved === "en") return saved;
  return navigator.language?.startsWith("en") ? "en" : "fr";
}

// Usage : const { t } = useLang();  t("Enregistrer", "Save")
export function LangProvider({ children }) {
  const [lang, setLang] = useState(firstLang);
  useEffect(() => {
    localStorage.setItem(LANG_KEY, lang);
    document.documentElement.lang = lang;
  }, [lang]);

  const value = useMemo(() => {
    const locale = `${lang}-CA`;
    const cad = new Intl.NumberFormat(locale, { style: "currency", currency: "CAD" });
    const round = new Intl.NumberFormat(locale, { style: "currency", currency: "CAD", maximumFractionDigits: 0 });
    const t = (fr, en) => (lang === "en" ? en : fr);
    return {
      lang, setLang, t,
      money: (v) => cad.format(Number(v || 0)),
      moneyShort: (v) => round.format(Number(v || 0)),
      percent: (v) => new Intl.NumberFormat(locale, { style: "percent", maximumFractionDigits: 1 }).format(Number(v) / 100),
      day: (v) => new Date(v).toLocaleDateString(locale, { day: "numeric", month: "short", year: "numeric" }),
      dayTime: (v) => new Date(v).toLocaleString(locale, { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }),
      plural: (n, fr1, frN, en1, enN) => `${n} ${lang === "en" ? (n === 1 ? en1 : enN) : n > 1 ? frN : fr1}`,
    };
  }, [lang]);
  return <LangContext.Provider value={value}>{children}</LangContext.Provider>;
}

export const useLang = () => useContext(LangContext);

// Libellés [français, anglais]
export const STAGES = {
  new: ["Nouveau", "New"], contacted: ["Contacté", "Contacted"], proposal: ["Proposition", "Proposal"],
  negotiation: ["Négociation", "Negotiation"], won: ["Gagné", "Won"], lost: ["Perdu", "Lost"],
};
export const STATUSES = { prospect: ["Prospect", "Prospect"], customer: ["Client", "Customer"], inactive: ["Inactif", "Inactive"] };
export const SOURCES = { kamershoes: ["Boutique en ligne", "Online store"], stockmaster: ["Vente directe", "Direct sale"], manual: ["Saisi à la main", "Entered by hand"] };
export const ACTIVITIES = {
  note: ["Note", "Note"], call: ["Appel", "Call"], whatsapp: ["WhatsApp", "WhatsApp"], email: ["E-mail", "Email"], meeting: ["Rencontre", "Meeting"],
};
export const ROLES = { admin: ["Administrateur", "Administrator"], manager: ["Gérant", "Manager"], sales: ["Vendeur", "Sales"] };
export const PROVINCES = ["AB", "BC", "MB", "NB", "NL", "NS", "NT", "NU", "ON", "PE", "QC", "SK", "YT"];
