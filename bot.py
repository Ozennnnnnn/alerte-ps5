"""Bot d'alerte PS5 -> Telegram. 100 % gratuit, aucune clé API de site requise.

Principe : on lit les données structurées (JSON-LD schema.org) que la plupart
des sites marchands mettent dans leurs pages produit (prix + disponibilité).
Pas besoin de sélecteurs CSS propres à chaque site.

Usage :
    python bot.py            # une vérification (pour GitHub Actions)
    python bot.py --boucle   # tourne en continu sur ton PC (toutes les 5 min)
"""
import json
import os
import re
import sys
import time

import requests

BUDGET_MAX = 549.0  # en euros

# Colle ici les pages produit à surveiller : "Nom": "URL"
PRODUITS = {
    "Fnac - PS5 Slim Digital": "https://www.fnac.com/Console-Sony-PS5-Slim-Edition-Digital-Blanc/a21985466/w-4",
    "Fnac - PS5 Slim Standard": "https://www.fnac.com/Console-Sony-PS5-Slim-Edition-Standard-Blanc-et-Noir/a22038413/w-4",
    "Leclerc - PS5 Slim Digital": "https://www.e.leclerc/fp/console-playstation-5-edition-numerique-modele-slim-ps5-0711719020837",
    "PlayStation Direct - Bundle Astro Bot": "https://www.playstation.com/fr-fr/ps5/playstation-digital-edition-console-model-group-slim/product/astro-bot-bundle/",
}
}

TOKEN = os.environ.get("9089020097:AAHnjwFqETo_Q5tql5ZQQojW-9xcHCrJ-ok", "")
CHAT_ID = os.environ.get("5765678240", "")
STATE_FILE = "state.json"
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    ),
    "Accept-Language": "fr-FR,fr;q=0.9",
}


def telegram(message):
    if not TOKEN or not CHAT_ID:
        print("[Telegram non configuré]", message)
        return
    requests.post(
        f"https://api.telegram.org/bot{TOKEN}/sendMessage",
        data={"chat_id": CHAT_ID, "text": message},
        timeout=15,
    )


def charger_etat():
    try:
        with open(STATE_FILE, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def sauver_etat(etat):
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(etat, f)


def parcourir(obj):
    """Retourne toutes les 'Offer' trouvées dans un JSON-LD."""
    if isinstance(obj, dict):
        type_ = str(obj.get("@type", ""))
        if "Offer" in type_:
            yield obj
        for v in obj.values():
            yield from parcourir(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from parcourir(v)


def lire_prix(valeur):
    try:
        return float(str(valeur).replace("\xa0", "").replace(",", "."))
    except ValueError:
        return None


def verifier(url):
    """Retourne (prix, en_stock) de la meilleure offre en stock, ou None."""
    r = requests.get(url, headers=HEADERS, timeout=20)
    r.raise_for_status()
    blocs = re.findall(
        r'<script[^>]*application/ld\+json[^>]*>(.*?)</script>',
        r.text,
        flags=re.S | re.I,
    )
    meilleur = None
    for bloc in blocs:
        try:
            data = json.loads(bloc)
        except ValueError:
            continue
        for offre in parcourir(data):
            prix = lire_prix(offre.get("price") or offre.get("lowPrice"))
            en_stock = "InStock" in str(offre.get("availability", ""))
            if prix is None or not en_stock:
                continue
            if meilleur is None or prix < meilleur:
                meilleur = prix
    return meilleur


def une_passe():
    etat = charger_etat()
    for nom, url in PRODUITS.items():
        try:
            prix = verifier(url)
        except Exception as e:  # site down, bloqué, etc.
            print(f"[{nom}] erreur : {e}")
            continue

        dans_le_budget = prix is not None and prix <= BUDGET_MAX
        if dans_le_budget and not etat.get(url):
            telegram(f"🎮 PS5 DISPO !\n{nom}\nPrix : {prix:.2f} €\n{url}")
        etat[url] = dans_le_budget  # on se ré-arme quand ce n'est plus dispo
        print(f"[{nom}] prix={prix} dans_le_budget={dans_le_budget}")
    sauver_etat(etat)


if __name__ == "__main__":
    if "--boucle" in sys.argv:
        while True:
            une_passe()
            time.sleep(300)
    else:
        une_passe()
