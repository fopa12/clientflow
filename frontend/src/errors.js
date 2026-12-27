// L'API répond en français. En anglais, on traduit ses messages ; un message inconnu reste compréhensible.
const EN = {
  "Serveur injoignable": "The server is not responding. Check that it is running, then try again.",
  "Session invalide ou expirée, reconnecte-toi": "Your session has expired. Sign in again.",
  "Ton rôle ne permet pas cette action": "Your role does not allow this action.",
  "E-mail ou mot de passe incorrect": "Incorrect email or password.",
  "Compte désactivé": "This account is disabled.",
  "Contact introuvable": "Contact not found.",
  "Entreprise introuvable": "Company not found.",
  "Une entreprise porte déjà ce nom": "A company already has this name.",
  "Responsable introuvable ou désactivé": "This owner does not exist or is disabled.",
  "Une fiche existe déjà avec cet e-mail. Vois avec ton gérant si tu ne la trouves pas":
    "A contact already uses this email. Ask your manager if you cannot find it.",
  "Il faut au moins un e-mail ou un téléphone": "Enter at least an email or a phone number.",
  "Seul un gérant peut changer le responsable": "Only a manager can change the owner.",
  "Ce contact a déjà acheté : il ne peut pas redevenir prospect": "This contact has already bought, so it cannot go back to prospect.",
  "Sans effet : ce contact s'est désabonné, ou a déjà un consentement plus fort":
    "No change: this contact has unsubscribed or already gave stronger consent.",
  "Ce contact n'a pas d'adresse e-mail": "This contact has no email address.",
  "Vente en cours introuvable": "Deal not found.",
  "Indique pourquoi la vente est perdue : c'est utile pour progresser": "Say why the deal was lost.",
  "Tâche introuvable": "Task not found.",
  "Seul un gérant peut confier une tâche à quelqu'un d'autre": "Only a manager can assign a task to someone else.",
  "Utilisateur introuvable ou désactivé": "This user does not exist or is disabled.",
  "Modèle introuvable": "Template not found.",
  "Désactivé dans la démo : les comptes sont partagés par tous les visiteurs": "Disabled in the demo: accounts are shared by all visitors.",
  "Règle introuvable": "Follow-up not found.",
  "Un modèle porte déjà ce nom": "A template already has this name.",
  "Une règle porte déjà ce nom": "A follow-up already has this name.",
  "Ce modèle sert à une règle ou à des e-mails déjà envoyés : il ne peut pas être supprimé":
    "This template is used by a follow-up or by emails already sent, so it cannot be deleted.",
  "Cet e-mail n'est plus en attente": "This email is no longer waiting.",
  "Ce message n'est pas à relier": "This sale is already linked.",
  "Cet e-mail est déjà utilisé": "This email is already in use.",
  "Mot de passe actuel incorrect": "The current password is incorrect.",
  "Tu ne peux pas retirer tes propres droits d'admin": "You cannot remove your own admin rights.",
  "L'envoi d'e-mails est désactivé (EMAIL_MODE=off)": "Email sending is turned off for now.",
};
const EN_REASONS = {
  "pas d'adresse e-mail": "no email address",
  "contact inactif": "inactive contact",
  "pas de consentement valide": "no valid consent",
};
const FR = {
  "Serveur injoignable": "Le serveur ne répond pas. Vérifie qu'il est démarré, puis réessaie.",
  "L'envoi d'e-mails est désactivé (EMAIL_MODE=off)": "L'envoi d'e-mails est désactivé pour l'instant.",
};
const FIELDS = {
  full_name: ["Nom", "Name"], email: ["E-mail", "Email"], phone: ["Téléphone", "Phone"], title: ["Titre", "Title"],
  amount: ["Montant", "Amount"], due_at: ["Échéance", "Due date"], province: ["Province", "Province"],
  password: ["Mot de passe", "Password"], new_password: ["Nouveau mot de passe", "New password"], name: ["Nom", "Name"],
  reason: ["Preuve", "Proof"], content: ["Texte", "Text"], city: ["Ville", "City"], contact_id: ["Contact", "Contact"],
};

export function translateError(detail, lang) {
  const en = lang === "en";
  if (Array.isArray(detail)) {
    // Un modèle avec une variable inconnue : on dit laquelle
    const unknown = detail.map((d) => d.msg?.match(/Variable inconnue : (.*)$/)?.[1]).find(Boolean);
    if (unknown) return en ? `Unknown variable: ${unknown}` : `Variable inconnue : ${unknown}`;
    // Erreurs de validation : on nomme les champs à corriger
    const names = [...new Set(detail.map((d) => d.loc?.at(-1)).map((f) => FIELDS[f]?.[en ? 1 : 0] ?? f))];
    return `${en ? "Check this field" : "Vérifie ce champ"} : ${names.join(", ")}`.replace(en ? " :" : "", en ? ":" : "");
  }
  if (typeof detail !== "string") return en ? "Something went wrong. Try again." : "L'opération a échoué. Réessaie.";
  if (!en) return FR[detail] ?? detail;
  if (EN[detail]) return EN[detail];
  let m = detail.match(/^Trop de tentatives de connexion\. Réessaie dans (\d+) minute/);
  if (m) return `Too many sign-in attempts. Try again in ${m[1]} minute${m[1] === "1" ? "" : "s"}.`;
  m = detail.match(/^Envoi impossible : (.*)$/);
  if (m) return `Cannot send: ${EN_REASONS[m[1]] ?? m[1]}.`;
  return detail;
}
