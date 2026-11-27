"""Bot d'alerte PS5 -> Telegram. 100 % gratuit, aucune clé API de site requise."""
import json
import os
import re
import sys
import time

import requests

BUDGET_MAX = 549.0  # en euros

# Sites lus via leurs données de prix (JSON-LD)
PRODUITS = {
    "Leclerc - PS5 Slim Digital": "https://www.e.leclerc/fp/console-playstation-5-edition-numerique-modele-slim-ps5-0711719020837",
    "Leclerc - PS5 Slim Standard + manette": "https://www.e.leclerc/fp/offre-exclu-web-console-playstation-5-edition-standard-modele-slim-manette-sans-fil-dualsense-midnight-black-eur-ps5-3701439607637",
}

# Pages lues via leur texte
PAGES_TEXTE = {
    "PlayStation Direct - Bundle Astro Bot": "https://www.playstation.com/fr-fr/ps5/playstation-digital-edition-console-model-group-slim/product/astro-bot-bundle/",
}
MOTS_DISPO = ["ajouter au panier"]
MOTS_RUPTURE = ["épuisé", "rupture de stock", "bientôt disponible", "sold out"]
TERMES_DIAG = [
    "épuisé", "rupture de stock", "bientôt disponible", "ajouter au panier",
    "out_of_stock", "outofstock", "instock", "in_stock", "availability",
    "stockstatus", "sold out",
]

TOKEN = os.environ.get("TELEGRAM_TOKEN", "")
CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "")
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
    r = requests.post(
        f"https://api.telegram.org/bot{TOKEN}/sendMessage",
        data={"chat_id": CHAT_ID, "text": message},
        timeout=15,
    )
    print("Telegram :", r.status_code, r.text)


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
    """Retourne le prix de la moins chère des offres en stock, ou None."""
    r = requests.get(url, headers=HEADERS, timeout=20)
    r.raise_for_status()
    blocs = re.findall(
        r'<script[^>]*application/ld\+json[^>]*>(.*?)</script>',
        r.text,
        flags=re.S | re.I,
    )
    print(f"   diag : {len(r.text)} octets, {len(blocs)} bloc(s) JSON-LD")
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


def extraits(texte, terme, n=3, rayon=90):
    """Quelques morceaux de texte autour d'un mot, pour le diagnostic."""
    res = []
    debut = 0
    while len(res) < n:
        i = texte.find(terme, debut)
        if i == -1:
            break
        morceau = texte[max(0, i - rayon): i + len(terme) + rayon]
        res.append(morceau.replace("\n", " "))
        debut = i + len(terme)
    return res


def verifier_texte(url):
    """True si 'Ajouter au panier' est présent sans mot de rupture."""
    r = requests.get(url, headers=HEADERS, timeout=20)
    r.raise_for_status()
    texte = r.text.lower()
    dispo = [m for m in MOTS_DISPO if m in texte]
    rupture = [m for m in MOTS_RUPTURE if m in texte]
    print(f"   diag : {len(r.text)} octets, dispo={dispo}, rupture={rupture}")
    for terme in TERMES_DIAG:
        n = texte.count(terme)
        if n:
            print(f"   [{terme}] x{n}")
            for e in extraits(texte, terme):
                print("      ...", e)
    return bool(dispo) and not rupture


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

    for nom, url in PAGES_TEXTE.items():
        try:
            dispo = verifier_texte(url)
        except Exception as e:
            print(f"[{nom}] erreur : {e}")
            continue
        if dispo and not etat.get(url):
            telegram(
                f"🎮 Retour en stock probable !\n{nom}\n"
                f"Vérifie le prix (budget {BUDGET_MAX:.0f} €)\n{url}"
            )
        etat[url] = dispo
        print(f"[{nom}] dispo={dispo}")

    sauver_etat(etat)


if __name__ == "__main__":
    if "--boucle" in sys.argv:
        while True:
            une_passe()
            time.sleep(300)
    else:
        une_passe()
