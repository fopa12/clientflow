# ClientFlow

[![CI](https://github.com/fopa12/clientflow/actions/workflows/ci.yml/badge.svg)](https://github.com/fopa12/clientflow/actions/workflows/ci.yml)

**[Essayer la démo / Try the demo](https://kamershoes-clientflow-demo.vercel.app)** : un clic, sans inscription / one click, no sign-up.

![Écran Aujourd'hui](docs/screenshots/aujourdhui.png)

**FR.** CRM bilingue de Kamershoes Canada, une marque de maroquinerie faite à la main à Douala et expédiée depuis Winnipeg. Chaque achat de la boutique en ligne ou du magasin crée ou complète la fiche du client, et l'équipe voit chaque jour ce qu'il reste à faire.

**EN.** Bilingual CRM for Kamershoes Canada, a leather goods brand handmade in Douala and shipped from Winnipeg. Every purchase, online or in store, creates or updates a customer record, and the team sees what to do next each day.

## Trois applications reliées / Three connected apps

```mermaid
flowchart LR
  K[Kamershoes<br/>boutique / store] -- commande payée / paid order --> S[StockMaster<br/>stock]
  S -- stock disponible / available stock --> K
  K -- commande payée / paid order --> C[ClientFlow<br/>CRM]
  S -- vente directe / direct sale --> C
```

Les messages sont signés (HMAC-SHA256), horodatés et traités une seule fois. / Messages are HMAC-signed, timestamped and processed exactly once.

- [StockMaster](https://github.com/fopa12/stockmaster)
- [Kamershoes, site](https://github.com/fopa12/kamershoes-web) et/and [API](https://github.com/fopa12/kamershoes-api)

## Ce que fait ClientFlow / What it does

| Français | English |
|---|---|
| Fiches clients, recherche sans accents, historique complet | Customer records, accent-insensitive search, full history |
| Ventes en cours par glisser-déposer, taux de réussite | Drag-and-drop deal pipeline, win rate |
| Tâches et retards, à l'heure de Winnipeg | Tasks and late items, in Winnipeg time |
| Relances automatiques en français et en anglais | Automatic follow-ups in French and English |
| Consentement daté et désabonnement en un clic (LCAP) | Dated consent and one-click unsubscribe (CASL) |
| Rôles vérifiés côté serveur, blocage après 5 échecs | Server-side roles, lockout after 5 failed sign-ins |

## En images / Screenshots

| Fiche client / Customer record | Ventes en cours / Deals |
|---|---|
| ![Fiche client](docs/screenshots/fiche.png) | ![Deals](docs/screenshots/deals-en.png) |
| **Relances / Follow-ups** | **Achats reçus / Incoming purchases** |
| ![Follow-ups](docs/screenshots/follow-ups-en.png) | ![Purchases](docs/screenshots/purchases-en.png) |

## Choix techniques / Engineering decisions

- **Un achat reçu dix fois ne compte qu'une fois.** Contrainte unique et verrou en base, avec un test qui envoie la même commande cinq fois en même temps. / *A purchase received ten times counts once: unique constraint and row lock, with a test sending the same order five times at once.*
- **Mieux vaut un e-mail perdu qu'un e-mail en double.** Il est marqué « envoyé » avant de partir. / *Better a lost email than a duplicate: it is marked as sent before it leaves.*
- **Le consentement est vérifié deux fois**, à la planification puis juste avant l'envoi. / *Consent is checked twice, when planning and right before sending.*
- **Une panne du CRM ne bloque jamais une vente** dans la boutique ou le magasin. / *A CRM outage never blocks a sale.*
- **Changer de mot de passe ferme les autres sessions**, sans table de sessions. / *Changing a password closes other sessions, without a session table.*
- **La démo refuse une base qui contient un vrai compte.** / *The demo refuses to touch a database holding a real account.*

## En ligne / Hosting

| | Interface | API | Base / Database |
|---|---|---|---|
| Production | Vercel | Vercel | Neon |
| Démo | Vercel | Vercel, remise à zéro chaque nuit / nightly reset | Neon, base séparée / separate database |

## Technologies

FastAPI, SQLAlchemy 2 (async), PostgreSQL, Alembic, pytest (141 tests), React 19, Vite, GitHub Actions, Vercel, Neon.

## Lancer le projet / Run it locally

PostgreSQL, Python 3.13+ et/and Node 22+.

```bash
# API : http://localhost:8001/docs
cd backend
python -m venv venv
venv\Scripts\activate            # macOS, Linux : source venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt
# créer la base « clientflow » / create the "clientflow" database
python setup_env.py
alembic upgrade head
python -m app.create_admin
uvicorn app.main:app --reload --port 8001

# Interface : http://localhost:5174
cd frontend
npm install
npm run dev
```

Tests : `python setup_tests.py`, puis/then `pytest`.

---

Conçu et développé par / Designed and built by **Jordan Fopa** ([GitHub](https://github.com/fopa12))
