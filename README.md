# ClientFlow

[![CI](https://github.com/fopa12/clientflow/actions/workflows/ci.yml/badge.svg)](https://github.com/fopa12/clientflow/actions/workflows/ci.yml)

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

## Technologies

FastAPI, SQLAlchemy 2 (async), PostgreSQL, Alembic, pytest, React 19, Vite, GitHub Actions.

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
