"""
Joue le rôle de Kamershoes et de StockMaster : python simulate_order.py
Envoie à ClientFlow, sur ce PC seulement, de faux achats signés comme les vrais.
"""
import json
import time
import urllib.error
import urllib.request

from app.config import settings
from app.models import Source
from app.services.integration import secret_for, sign

BASE = "http://127.0.0.1:8001/api/integrations"


def send(title: str, source: str, payload: dict, secret: str | None = None) -> None:
    body = json.dumps(payload).encode()
    timestamp = str(int(time.time()))
    request = urllib.request.Request(f"{BASE}/{source}/orders", data=body, method="POST", headers={
        "Content-Type": "application/json",
        "X-ClientFlow-Timestamp": timestamp,
        "X-ClientFlow-Signature": sign(secret or secret_for(Source(source)), timestamp, body),
    })
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            answer = json.loads(response.read())
            print(f"{title}\n   -> {answer['status']} : {answer['message']}\n")
    except urllib.error.HTTPError as err:
        print(f"{title}\n   -> refusé ({err.code}) : {json.loads(err.read())['detail']}\n")
    except urllib.error.URLError:
        raise SystemExit("ClientFlow ne répond pas : démarre-le dans un autre terminal (port 8001).")


if not settings.kamershoes_webhook_secret or not settings.stockmaster_webhook_secret:
    raise SystemExit("Secrets absents : lance d'abord  python setup_links.py")

web = {"external_ref": "ATK-009001", "province": "MB", "language": "en",
       "customer_name": "Marc Dubois (test)", "customer_email": "marc.dubois@example.com",
       "lines": [{"label": "Bonanjo · 42 · Noir", "quantity": 1, "unit_price": "124.99"}]}
store = {"external_ref": "SM-2026-90001", "province": "MB", "customer_name": "Marc Dubois (test)",
         "customer_email": "Marc.Dubois@example.com",
         "lines": [{"label": "Babouche · 42", "quantity": 2, "unit_price": "60.00"}]}
no_email = {"external_ref": "SM-2026-90002", "customer_name": "Client sans e-mail (test)",
            "lines": [{"label": "Ceinture", "quantity": 1, "unit_price": "45.00"}]}

send("1. Commande payée sur Kamershoes", "kamershoes", web)
send("2. La même commande, envoyée une 2e fois", "kamershoes", web)
send("3. Vente directe dans StockMaster, même client", "stockmaster", store)
send("4. Vente directe sans e-mail", "stockmaster", no_email)
send("5. Faux message, signé avec un mauvais secret", "kamershoes", web, secret="pirate")
