"""
ClientFlow - Modèle de données (étape 1)
CRM de Kamershoes Canada : clients, prospects, relances et conversion.
SQLAlchemy 2.0 (async compatible) + PostgreSQL

Liens avec les autres projets :
- Kamershoes  -> ClientFlow : chaque commande payée crée ou met à jour une fiche client.
- StockMaster -> ClientFlow : chaque vente directe (hors site) est ajoutée à l'historique du client.
- ClientFlow  -> DataVision : les clients, achats et opportunités seront exportés pour l'analyse.
"""
import enum
import secrets
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    JSON, Boolean, CheckConstraint, DateTime, Enum, ForeignKey, Index, Integer,
    Numeric, String, Text, UniqueConstraint, func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


def text_enum(enum_cls):
    """Enum enregistré en texte simple (« won », « lost »...) : ajouter une valeur ne demande pas de migration."""
    return Enum(enum_cls, native_enum=False, length=30, values_callable=lambda e: [m.value for m in e])


# ---------- Énumérations ----------

class Role(str, enum.Enum):
    ADMIN = "admin"      # tout, y compris les utilisateurs
    MANAGER = "manager"  # toutes les fiches, modèles d'e-mails, règles, statistiques
    SALES = "sales"      # ses fiches, ses opportunités, ses tâches


class ContactStatus(str, enum.Enum):
    PROSPECT = "prospect"  # n'a encore rien acheté
    CUSTOMER = "customer"  # au moins un achat
    INACTIVE = "inactive"  # ne plus relancer


class Source(str, enum.Enum):
    KAMERSHOES = "kamershoes"    # boutique en ligne
    STOCKMASTER = "stockmaster"  # vente directe
    MANUAL = "manual"            # saisi à la main


class Consent(str, enum.Enum):
    """Loi canadienne anti-pourriel (LCAP) : pas d'e-mail publicitaire sans consentement."""
    NONE = "none"
    IMPLIED = "implied"      # tacite, ex. après un achat : il expire
    EXPRESS = "express"      # le client a dit oui
    WITHDRAWN = "withdrawn"  # désabonné : plus aucun e-mail publicitaire


class DealStage(str, enum.Enum):
    NEW = "new"
    CONTACTED = "contacted"
    PROPOSAL = "proposal"
    NEGOTIATION = "negotiation"
    WON = "won"
    LOST = "lost"


class ActivityType(str, enum.Enum):
    NOTE = "note"
    CALL = "call"
    EMAIL = "email"
    WHATSAPP = "whatsapp"
    MEETING = "meeting"


class Trigger(str, enum.Enum):
    """Événement qui déclenche une relance automatique."""
    CONTACT_CREATED = "contact_created"
    PURCHASE = "purchase"        # ex. 7 jours après un achat : demander un avis
    DEAL_STALE = "deal_stale"    # ex. opportunité sans nouvelle depuis 5 jours
    NO_PURCHASE = "no_purchase"  # ex. client sans achat depuis 90 jours


class EmailStatus(str, enum.Enum):
    PENDING = "pending"
    SENT = "sent"
    FAILED = "failed"
    CANCELLED = "cancelled"


# ---------- Utilisateurs et sécurité ----------

class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    hashed_password: Mapped[str] = mapped_column(String(255))
    full_name: Mapped[str] = mapped_column(String(150))
    role: Mapped[Role] = mapped_column(text_enum(Role), default=Role.SALES)
    language: Mapped[str] = mapped_column(String(2), default="fr")  # fr | en
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class LoginAttempt(Base):
    """Une ligne par échec de connexion. Sert à bloquer les essais de mots de passe à répétition."""
    __tablename__ = "login_attempts"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(255), index=True)
    ip: Mapped[str] = mapped_column(String(64), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)


# ---------- Entreprises et contacts ----------

class Company(Base):
    """Un client professionnel, ex. une boutique qui revend les chaussures."""
    __tablename__ = "companies"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200), index=True)
    website: Mapped[str | None] = mapped_column(String(255))
    phone: Mapped[str | None] = mapped_column(String(40))
    city: Mapped[str | None] = mapped_column(String(100))
    province: Mapped[str | None] = mapped_column(String(2))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    contacts: Mapped[list["Contact"]] = relationship(back_populates="company")


class Contact(Base):
    """Une personne : prospect ou client. L'e-mail est la clé commune avec Kamershoes et StockMaster."""
    __tablename__ = "contacts"

    id: Mapped[int] = mapped_column(primary_key=True)
    full_name: Mapped[str] = mapped_column(String(150), index=True)
    email: Mapped[str | None] = mapped_column(String(255))
    phone: Mapped[str | None] = mapped_column(String(40))
    city: Mapped[str | None] = mapped_column(String(100))
    province: Mapped[str | None] = mapped_column(String(2))  # QC, ON, MB...
    language: Mapped[str] = mapped_column(String(2), default="fr")  # langue des e-mails envoyés
    status: Mapped[ContactStatus] = mapped_column(text_enum(ContactStatus), default=ContactStatus.PROSPECT, index=True)
    source: Mapped[Source] = mapped_column(text_enum(Source), default=Source.MANUAL)
    company_id: Mapped[int | None] = mapped_column(ForeignKey("companies.id", ondelete="SET NULL"), index=True)
    owner_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)

    consent: Mapped[Consent] = mapped_column(text_enum(Consent), default=Consent.NONE)
    consent_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # consentement tacite
    unsubscribe_token: Mapped[str] = mapped_column(String(64), unique=True, default=lambda: secrets.token_urlsafe(32))

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    company: Mapped[Company | None] = relationship(back_populates="contacts")
    owner: Mapped[User | None] = relationship()
    purchases: Mapped[list["Purchase"]] = relationship(back_populates="contact", passive_deletes=True)
    deals: Mapped[list["Deal"]] = relationship(back_populates="contact", passive_deletes=True)


# Une seule fiche par e-mail, sans tenir compte des majuscules (Jean@x.ca = jean@x.ca)
Index("uq_contacts_email_lower", func.lower(Contact.email), unique=True)


class ConsentEvent(Base):
    """Journal du consentement : la preuve de qui a dit oui ou non, quand et comment."""
    __tablename__ = "consent_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    contact_id: Mapped[int] = mapped_column(ForeignKey("contacts.id", ondelete="CASCADE"), index=True)
    consent: Mapped[Consent] = mapped_column(text_enum(Consent))
    reason: Mapped[str] = mapped_column(String(200))  # ex. « achat ATK-0042 », « lien de désabonnement »
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


# ---------- Achats reçus de Kamershoes et de StockMaster ----------

class Purchase(Base):
    __tablename__ = "purchases"
    __table_args__ = (
        UniqueConstraint("source", "external_ref"),  # même commande reçue 2x = 1 seul achat
        CheckConstraint("subtotal >= 0", name="ck_purchase_subtotal"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    contact_id: Mapped[int] = mapped_column(ForeignKey("contacts.id", ondelete="CASCADE"), index=True)
    source: Mapped[Source] = mapped_column(text_enum(Source))
    external_ref: Mapped[str] = mapped_column(String(50))  # ex. ATK-0042 ou SM-2026-00002
    subtotal: Mapped[Decimal] = mapped_column(Numeric(10, 2))  # avant taxes et livraison
    province: Mapped[str | None] = mapped_column(String(2))
    lines: Mapped[list] = mapped_column(JSON, default=list)  # articles tels que reçus
    purchased_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)

    contact: Mapped[Contact] = relationship(back_populates="purchases")


# ---------- Opportunités (pipeline de vente) ----------

class Deal(Base):
    """Une vente possible, ex. « 20 paires pour une boutique de Montréal »."""
    __tablename__ = "deals"
    __table_args__ = (
        CheckConstraint("amount >= 0", name="ck_deal_amount"),
        # Une opportunité est fermée si, et seulement si, elle a une date de fermeture
        CheckConstraint("(stage IN ('won', 'lost')) = (closed_at IS NOT NULL)", name="ck_deal_closed"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(200))
    contact_id: Mapped[int] = mapped_column(ForeignKey("contacts.id", ondelete="CASCADE"), index=True)
    owner_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    stage: Mapped[DealStage] = mapped_column(text_enum(DealStage), default=DealStage.NEW, index=True)
    amount: Mapped[Decimal] = mapped_column(Numeric(10, 2), default=0)
    expected_close: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    lost_reason: Mapped[str | None] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    contact: Mapped[Contact] = relationship(back_populates="deals")
    owner: Mapped[User | None] = relationship()
    history: Mapped[list["DealStageChange"]] = relationship(cascade="all, delete-orphan", order_by="DealStageChange.id")


class DealStageChange(Base):
    """Chaque changement d'étape : la base des statistiques de conversion."""
    __tablename__ = "deal_stage_changes"

    id: Mapped[int] = mapped_column(primary_key=True)
    deal_id: Mapped[int] = mapped_column(ForeignKey("deals.id", ondelete="CASCADE"), index=True)
    from_stage: Mapped[DealStage | None] = mapped_column(text_enum(DealStage))
    to_stage: Mapped[DealStage] = mapped_column(text_enum(DealStage))
    changed_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)


# ---------- Suivi quotidien ----------

class Activity(Base):
    """Ce qui a été fait avec un contact : appel, note, message WhatsApp..."""
    __tablename__ = "activities"

    id: Mapped[int] = mapped_column(primary_key=True)
    contact_id: Mapped[int] = mapped_column(ForeignKey("contacts.id", ondelete="CASCADE"), index=True)
    deal_id: Mapped[int | None] = mapped_column(ForeignKey("deals.id", ondelete="SET NULL"))
    type: Mapped[ActivityType] = mapped_column(text_enum(ActivityType))
    content: Mapped[str] = mapped_column(Text)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)


class Task(Base):
    """Ce qui reste à faire, ex. « Rappeler Mme Tremblay mardi »."""
    __tablename__ = "tasks"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(200))
    contact_id: Mapped[int | None] = mapped_column(ForeignKey("contacts.id", ondelete="CASCADE"), index=True)
    deal_id: Mapped[int | None] = mapped_column(ForeignKey("deals.id", ondelete="SET NULL"))
    assigned_to: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    done_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # vide = à faire
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


# ---------- E-mails et relances automatiques ----------

class EmailTemplate(Base):
    """Un modèle d'e-mail, toujours en deux langues."""
    __tablename__ = "email_templates"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True)
    subject_fr: Mapped[str] = mapped_column(String(200))
    body_fr: Mapped[str] = mapped_column(Text)
    subject_en: Mapped[str] = mapped_column(String(200))
    body_en: Mapped[str] = mapped_column(Text)
    is_marketing: Mapped[bool] = mapped_column(Boolean, default=True)  # publicitaire = consentement obligatoire


class AutomationRule(Base):
    """Ex. « 7 jours après un achat, envoyer le modèle Demande d'avis »."""
    __tablename__ = "automation_rules"
    __table_args__ = (CheckConstraint("delay_days >= 0", name="ck_rule_delay"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True)
    trigger: Mapped[Trigger] = mapped_column(text_enum(Trigger), index=True)
    delay_days: Mapped[int] = mapped_column(Integer)
    template_id: Mapped[int] = mapped_column(ForeignKey("email_templates.id"))
    is_active: Mapped[bool] = mapped_column(Boolean, default=False)  # éteinte tant qu'on ne l'active pas

    template: Mapped[EmailTemplate] = relationship()


class ScheduledEmail(Base):
    """La file d'attente : un e-mail à envoyer, envoyé ou en échec."""
    __tablename__ = "scheduled_emails"
    __table_args__ = (Index("ix_scheduled_emails_queue", "status", "send_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    dedupe_key: Mapped[str] = mapped_column(String(150), unique=True)  # ex. « rule:3:purchase:42 » : jamais 2 envois
    contact_id: Mapped[int] = mapped_column(ForeignKey("contacts.id", ondelete="CASCADE"), index=True)
    template_id: Mapped[int] = mapped_column(ForeignKey("email_templates.id"))
    rule_id: Mapped[int | None] = mapped_column(ForeignKey("automation_rules.id", ondelete="SET NULL"))
    status: Mapped[EmailStatus] = mapped_column(text_enum(EmailStatus), default=EmailStatus.PENDING)
    send_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    last_error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    contact: Mapped[Contact] = relationship()
    template: Mapped[EmailTemplate] = relationship()


# ---------- Intégration avec Kamershoes et StockMaster ----------

class IntegrationEvent(Base):
    """Un message reçu d'une autre application : son contenu brut, et ce que ClientFlow en a fait."""
    __tablename__ = "integration_events"
    __table_args__ = (UniqueConstraint("source", "external_ref"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    source: Mapped[Source] = mapped_column(text_enum(Source))
    external_ref: Mapped[str] = mapped_column(String(50))        # ex. ATK-0042
    status: Mapped[str] = mapped_column(String(20), index=True)  # received | applied | failed
    payload: Mapped[dict] = mapped_column(JSON)
    message: Mapped[str | None] = mapped_column(Text)
    purchase_id: Mapped[int | None] = mapped_column(ForeignKey("purchases.id", ondelete="SET NULL"))
    attempts: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
