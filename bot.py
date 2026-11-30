"""Bot d'alerte PS5 -> Telegram. 100 % gratuit, aucune clé API de site requise."""
import json
import os
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import requests

BUDGET_MAX = 680.0  # en euros
PAUSE = 60          # secondes entre deux passes (mode --boucle)
THREADS = 4         # nombre de pages lues en parallèle

PS = "https://www.playstation.com/fr-fr/ps5/"

# Classées de la plus à la moins susceptible d'être réapprovisionnée (estimation).
# Après la 1re passe, le bot les réordonne tout seul : celles dont le prix est
# dans le budget d'abord, puis par prix croissant.
PRODUITS = {
    # --- Consoles "standard" (réassort le plus fréquent) ---
    "PS Direct - Digital Slim (console seule)": PS + "playstation-digital-edition-console-model-group-slim/product/PSD001-PSDE01834_87-PS5DIGITAL3PVB7E/",
    "PS Direct - Digital 825 Go (console seule)": PS + "digital-edition-825-gb/product/PSD001-PSDE01916_79-PS5DIGITALKKBAEE/",
    "PS Direct - Digital Slim (page modele)": PS + "playstation-digital-edition-console-model-group-slim/",
    "PS Direct - Slim 1 To lecteur (console seule)": PS + "1-tb-disc/product/PSD001-PSDE01929_59-PS5CONSOLEHB2OYE/",
    "PS Direct - Slim (page Ghost of Yotei)": PS + "ghost-of-yotei-limited-edition-bundle-black/product/playstation-5-console-model-group-slim/",
    # --- Reconditionnées (petits lots qui reviennent au hasard) ---
    "PS Direct - Reconditionnee Slim Digital": PS + "certified-refurbished-ps5-slim-digital-edition/product/PSD001-PSDE00234_23-PS5GRADEDDMBTOTE/",
    "PS Direct - Reconditionnee Slim": PS + "certified-refurbished-ps5-slim/product/PSD001-PSDE00233_59-PS5GRADEDCLIZSLE/",
    "PS Direct - Reconditionnee PS5": PS + "certified-refurbished/product/PSD001-PSDE01840_63-PS5GRADEDCEC7XZE/",
    # --- Packs avec jeu ---
    "PS Direct - Astro Bot (Slim Digital)": PS + "playstation-digital-edition-console-model-group-slim/product/astro-bot-bundle/",
    "PS Direct - Astro Bot (groupe Ghost)": PS + "ghost-of-yotei-limited-edition-bundle-black/product/astro-bot-bundle/",
    "PS Direct - Fortnite Cobalt Star (Slim Digital)": PS + "playstation-digital-edition-console-model-group-slim/product/fortnite-cobalt-star-bundle/",
    "PS Direct - Fortnite Cobalt Star (groupe Ghost)": PS + "ghost-of-yotei-limited-edition-bundle-black/product/fortnite-cobalt-star-bundle/",
    "PS Direct - Call of Duty BO6 (Slim Digital)": PS + "playstation-digital-edition-console-model-group-slim/product/call-of-duty-black-ops-6-bundle/",
    "PS Direct - Call of Duty BO6 (groupe Ghost)": PS + "ghost-of-yotei-limited-edition-bundle-black/product/call-of-duty-black-ops-6-bundle/",
    "PS Direct - Fortnite Flowering Chaos (1 To)": PS + "1-tb-disc/product/fortnite-flowering-chaos-bundle/",
    "PS Direct - Fortnite Flowering Chaos (825 Go)": PS + "digital-edition-825-gb/product/fortnite-flowering-chaos-bundle/",
    "PS Direct - EA Sports FC 26 (1 To)": PS + "1-tb-disc/product/ea-sports-fc-26-bundle/",
    "PS Direct - EA Sports FC 26 (825 Go)": PS + "digital-edition-825-gb/product/ea-sports-fc-26-bundle/",
    # --- Packs 2 manettes ---
    "PS Direct - 2 manettes (Slim Digital)": PS + "playstation-digital-edition-console-model-group-slim/product/playstation-5-digital-edition-two-dualsense-wireless-controllers-bundle/",
    "PS Direct - 2 manettes (825 Go)": PS + "digital-edition-825-gb/product/digital-edition-825-gb-two-dualsense-bundle/",
    "PS Direct - 2 manettes (groupe Ghost)": PS + "ghost-of-yotei-limited-edition-bundle-black/product/playstation-5-console-two-dualsense-wireless-controllers-bundle/",
    "PS Direct - 2 manettes (1 To)": PS + "1-tb-disc/product/two-dualsense-wireless-controllers-bundle/",
    # --- Éditions limitées (rarement réapprovisionnées) ---
    "PS Direct - 30e anniversaire": PS + "playstation-digital-edition-console-model-group-slim/product/30th-anniversary-limited-edition-bundle/",
    "PS Direct - Ghost of Yotei edition limitee": PS + "ghost-of-yotei-limited-edition-bundle-black/product/ghost-of-yotei-limited-edition-bundle-gold/",
    "PS Direct - Wolverine edition limitee": PS + "digital-edition-825-gb/product/marvels-wolverine-battle-yellow-limited-edition-bundle/",
    "PS Direct - Call of Duty MW II (ancien pack)": PS + "playStation5-digital-edition-call-of-duty-modern-warfare-II-bundle/product/call-of-duty-modern-warfare-ii-bundle/",
    # --- PS5 Pro (probablement au-dessus du budget) ---
    "PS Direct - PS5 Pro": PS + "playstation-5-pro-console/product/PSD001-PSDE01847_03-PS5PROBASEB2ZIVE/",
    "PS Direct - PS5 Pro (buy-now)": PS + "ps5-pro/buy-now/product/PSD001-PSDE01942_39-PS5PROCHASASIRSE/",
    "PS Direct - PS5 Pro reconditionnee": PS + "certified-refurbished-playstation-5-pro-console/product/PSD001-PSDE00356_47-RECERTIFIE3YQNSE/",
    # --- Leclerc ---
    "Leclerc - PS5 Slim Digital": "https://www.e.leclerc/fp/console-playstation-5-edition-numerique-modele-slim-ps5-0711719020837",
    "Leclerc - PS5 Slim Standard + manette": "https://www.e.leclerc/fp/offre-exclu-web-console-playstation-5-edition-standard-modele-slim-manette-sans-fil-dualsense-midnight-black-eur-ps5-3701439607637",
}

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
            etat = json.load(f)
    except (OSError, ValueError):
        etat = {}
    if not isinstance(etat, dict):
        etat = {}
    if "alertes" not in etat:  # ancien format : {url: bool}
        etat = {"alertes": {k: v for k, v in etat.items() if isinstance(v, bool)}}
    etat.setdefault("prix", {})
    return etat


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
    """Retourne le prix affiché (même épuisé) et le prix de l'offre en stock."""
    r = requests.get(url, headers=HEADERS, timeout=20)
    r.raise_for_status()
    blocs = re.findall(
        r'<script[^>]*application/ld\+json[^>]*>(.*?)</script>',
        r.text,
        flags=re.S | re.I,
    )
    prix_tous, prix_stock = [], []
    for bloc in blocs:
        try:
            data = json.loads(bloc)
        except ValueError:
            continue
        for offre in parcourir(data):
            prix = lire_prix(offre.get("price") or offre.get("lowPrice"))
            if prix is None:
                continue
            dispo = str(offre.get("availability", ""))
            prix_tous.append(prix)
            if "InStock" in dispo or "LimitedAvailability" in dispo:
                prix_stock.append(prix)
    return {
        "prix": min(prix_tous) if prix_tous else None,
        "prix_stock": min(prix_stock) if prix_stock else None,
    }


def une_passe():
    etat = charger_etat()
    noms = list(PRODUITS)

    def cle(nom):
        p = etat["prix"].get(PRODUITS[nom])
        if p is None:
            return (1, 10 ** 6, noms.index(nom))  # prix inconnu : ordre de départ
        return (0 if p <= BUDGET_MAX else 1, p, noms.index(nom))

    ordre = sorted(noms, key=cle)

    def lire(nom):
        try:
            return nom, verifier(PRODUITS[nom]), None
        except Exception as e:  # site down, bloqué, etc.
            return nom, None, e

    with ThreadPoolExecutor(max_workers=THREADS) as ex:
        resultats = list(ex.map(lire, ordre))

    nb_alertes = 0
    for nom, info, err in resultats:
        url = PRODUITS[nom]
        if err:
            print(f"[{nom}] erreur : {err}")
            continue
        if info["prix"] is not None:
            etat["prix"][url] = info["prix"]
        prix_stock = info["prix_stock"]
        dans_le_budget = prix_stock is not None and prix_stock <= BUDGET_MAX
        if dans_le_budget and not etat["alertes"].get(url):
            telegram(f"🎮 PS5 DISPO !\n{nom}\nPrix : {prix_stock:.2f} €\n{url}")
            nb_alertes += 1
        etat["alertes"][url] = dans_le_budget  # on se ré-arme quand ce n'est plus dispo

        if prix_stock is not None:
            statut = "EN STOCK"
        elif info["prix"] is not None:
            statut = "epuise"
        else:
            statut = "illisible"
        prix_txt = f"{(prix_stock or info['prix']):.2f}" if (prix_stock or info["prix"]) else "?"
        marque = "budget OK" if (info["prix"] is not None and info["prix"] <= BUDGET_MAX) else "hors budget"
        print(f"[{nom}] {prix_txt} EUR | {statut} | {marque}")

    sauver_etat(etat)
    print(f"--- {len(resultats)} pages, {nb_alertes} alerte(s) envoyee(s), budget {BUDGET_MAX:.0f} EUR ---")


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except AttributeError:
        pass
    if "--boucle" in sys.argv:
        while True:
            une_passe()
            time.sleep(PAUSE)
    else:
        une_passe()
