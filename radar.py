import hashlib
import csv, datetime as dt, gzip, io, json, os, pathlib, re, time, unicodedata, urllib.error, urllib.parse, urllib.request
from zoneinfo import ZoneInfo

BASE = "https://downloads.s3.cardmarket.com/productCatalog/"
GUIDE = BASE + "priceGuide/price_guide_6.json"
CARTES = BASE + "productList/products_singles_6.json"
HIST = pathlib.Path("historique"); HIST.mkdir(exist_ok=True)

def charger(url):
    # Nouvel essai si le serveur est surchargé ou injoignable
    for essai in range(5):
        try:
            with urllib.request.urlopen(url, timeout=120) as r:
                return json.load(r)
        except (urllib.error.URLError, TimeoutError) as e:
            code = getattr(e, "code", None)
            if essai == 4 or (code and code < 500 and code != 429):
                raise
            time.sleep(15 * (essai + 1))

def seuil(prix):
    for mini, s in [(500, 10), (100, 12), (50, 15), (30, 20), (25, 25)]:
        if prix >= mini:
            return s

def huit_heures(maintenant):
    """Heure d'envoi (timestamp) si 8 h n'est pas encore passé, sinon None (envoi immédiat)."""
    huit = maintenant.replace(hour=8, minute=0, second=0, microsecond=0)
    return int(huit.timestamp()) if (huit - maintenant).total_seconds() > 60 else None

def en_baisse(p, m):
    """Même règle que enBaisse() dans page.html : m = [mini, moyenne 1 j, 7 j, 30 j]."""
    _, _, a7, a30 = m or [None] * 4
    return bool(p >= 30 and a30 and p <= a30 * 0.9 and not (a7 and abs(p / a7 - 1) > 0.35))

def baisses_favoris(liste, prix, moyennes, nom):
    """Favoris « carte:0:s » (Premium+) au moins 10 % sous leur moyenne 30 jours."""
    lignes = []
    for morceau in (liste or "").split(","):
        try:
            carte, _, sens = morceau.strip().split(":")
            holo = carte.endswith("h")
            ident = str(int(carte.rstrip("h")))
        except ValueError:
            continue
        cle = ident + "|" + (" (holo/reverse)" if holo else "")
        p = prix.get(cle)
        if sens == "s" and p and en_baisse(p, moyennes.get(cle)):
            lignes.append(f"{nom(ident)}{' (holo/reverse)' if holo else ''} : {p:.2f} € (moyenne 30 j {moyennes[cle][3]:.2f} €)")
    return lignes

def alertes_atteintes(liste, prix, nom):
    """Lignes à notifier pour la liste « carte:prix:a|v » copiée depuis l'application."""
    lignes = []
    for morceau in (liste or "").split(","):
        try:
            carte, seuil_voulu, sens = morceau.strip().split(":")
            if sens == "s":
                continue
            seuil_voulu = float(seuil_voulu)
            holo = carte.endswith("h")
            ident = str(int(carte.rstrip("h")))
        except ValueError:
            continue
        p = prix.get(ident + "|" + (" (holo/reverse)" if holo else ""))
        if p and (p <= seuil_voulu if sens == "a" else p >= seuil_voulu):
            action = "à acheter" if sens == "a" else "à vendre"
            lignes.append(f"{nom(ident)}{' (holo/reverse)' if holo else ''} : {p:.2f} €, {action} (cible {seuil_voulu:.2f} €)")
    return lignes

A_ENVOYER = []  # repris par push.py pour les notifications de l'application

def notifier(titre, texte, immediat=False):
    A_ENVOYER.append([titre, texte])
    sujet = os.environ.get("NTFY_TOPIC")
    if not sujet:
        return
    entetes = {"Title": titre, "Click": "https://julesjung55-byte.github.io/radar/"}
    heure = None if immediat else huit_heures(dt.datetime.now(ZoneInfo("Europe/Paris")))
    if heure:
        entetes["At"] = str(heure)  # ntfy garde le message jusqu'à 8 h, heure de Paris
    req = urllib.request.Request("https://ntfy.sh/" + sujet, data=texte.encode(), headers=entetes)
    urllib.request.urlopen(req, timeout=30)

guide = charger(GUIDE)
jour = dt.date.fromisoformat(guide["createdAt"][:10])
prix, moyennes = {}, {}
for p in guide["priceGuides"]:
    for suffixe, variante in [("", ""), ("-holo", " (holo/reverse)")]:
        v = p.get("trend" + suffixe)
        if v:
            prix[f'{p["idProduct"]}|{variante}'] = v
            moyennes[f'{p["idProduct"]}|{variante}'] = [p.get(k + suffixe) for k in ("low", "avg1", "avg7", "avg30")]

fichier = HIST / f"{jour}.json.gz"
deja = fichier.exists()
if not deja or json.load(gzip.open(fichier, "rt")) != prix:
    with gzip.open(fichier, "wt") as f:
        json.dump(prix, f)

# Import unique de l'historique public (dépôt tiers, non officiel)
marque = HIST / "importe.txt"
if not marque.exists():
    miroir = "https://raw.githubusercontent.com/ZyzyThePizi/pokemon-price-data/main/history/"
    passe, rates = {}, 0
    for i in range(1000):
        try:
            lot = charger(f"{miroir}{i}.json")
        except Exception:
            rates += 1
            if rates > 20:
                break
            continue
        for idp, lignes in lot.items():
            for l in lignes:
                if l[0] >= str(jour):
                    continue
                for col, variante in [(2, ""), (7, " (holo/reverse)")]:
                    if l[col]:
                        passe.setdefault(l[0], {})[f"{idp}|{variante}"] = l[col]
    for d, valeurs in passe.items():
        cible = HIST / f"{d}.json.gz"
        if not cible.exists():
            with gzip.open(cible, "wt") as f:
                json.dump(valeurs, f)
    if passe and rates <= 20:
        marque.write_text("ok")
    print("Historique importé :", len(passe), "jours,", rates, "fichiers manquants")

fichiers = sorted(HIST.glob("*.json.gz"))[-180:]
releves = []
for x in fichiers:
    with gzip.open(x, "rt") as f:
        releves.append(json.load(f))
jours = [x.name[:10] for x in fichiers]
limite = str(jour - dt.timedelta(days=30))
anciens = [i for i, d in enumerate(jours) if d <= limite]
ref = anciens[-1] if anciens else 0
noms = {c["idProduct"]: c["name"] for c in charger(CARTES)["products"]}

def categorie_scelle(texte, nom=""):
    """Rayon français d'un produit scellé d'après sa catégorie Cardmarket, ou None pour l'écarter."""
    t = (texte or "").lower()
    if "coin" in t or "lot" in t.split():
        return None
    # Cardmarket ne range pas forcément les coffrets dresseur d’élite à part : on les reconnaît à leur nom
    n = (nom or "").lower()
    if "elite trainer box" in n and "sleeve" not in n:
        return "Coffrets dresseur d’élite"
    for mot, rayon in [("elite trainer", "Coffrets dresseur d’élite"), ("display", "Displays"), ("booster box", "Displays"),
                       ("blister", "Blisters"), ("booster", "Boosters"), ("tin", "Pokébox"), ("trainer kit", "Kits du dresseur"),
                       ("deck", "Decks"), ("box", "Coffrets")]:
        if mot in t:
            return rayon
    return "Autres produits"

# Produits scellés : un échec ne doit pas bloquer les cartes
scelles = {}
try:
    for p in charger(BASE + "productList/products_nonsingles_6.json")["products"]:
        rayon = categorie_scelle(p.get("categoryName"), p.get("name"))
        if rayon:
            scelles[p["idProduct"]] = (p["name"], rayon)
except Exception as e:
    print("Produits scellés indisponibles :", repr(e))

# Séries et origine de chaque carte (catalogue tiers, non officiel)
series, extensions, traductions = {}, {}, {}
ASSETS = "https://assets.tcgdex.net/"

def logo(u):
    if not u:
        return ""
    u = u if u.startswith("http") else ASSETS + u
    return u if u.lower().endswith((".png", ".jpg", ".webp", ".svg")) else u + ".webp"

# Noms et logos français des extensions (TCGdex)
francais = {}
try:
    demande = urllib.request.Request("https://api.tcgdex.net/v2/fr/sets", headers={"User-Agent": "radar"})
    francais = {e["id"]: e for e in charger(demande)}
except Exception as e:
    print("Noms français indisponibles :", repr(e))

# Noms français des séries (Écarlate et Violet, Épée et Bouclier…)
series_fr = {}
try:
    demande = urllib.request.Request("https://api.tcgdex.net/v2/fr/series", headers={"User-Agent": "radar"})
    series_fr = {e["id"].lower(): e["name"] for e in charger(demande)}
except Exception as e:
    print("Noms français des séries indisponibles :", repr(e))

# Noms français des cartes, pour les recherches eBay
noms_fr = {}
try:
    demande = urllib.request.Request("https://api.tcgdex.net/v2/fr/cards", headers={"User-Agent": "radar"})
    noms_fr = {e["id"]: e["name"] for e in charger(demande)}
except Exception as e:
    print("Noms français des cartes indisponibles :", repr(e))

logos_en = {}  # nom anglais de l’extension -> logo, pour illustrer les produits scellés
CATALOGUE = "https://raw.githubusercontent.com/ZyzyThePizi/pokemon-price-data/main/catalog/v2/"
try:
    t = charger(CATALOGUE + "sets.json")
    f = t["fields"].index
    sets = {}
    for l in t["rows"]:
        langue, ident = l[f("lang")], l[f("id")]
        nom_set = l[f("nameEn")] or l[f("name")]
        image_set, date = l[f("logo")], l[f("releaseDate")]
        if langue == "en" and image_set and len(nom_set or "") > 2:
            logos_en[(l[f("nameEn")] or l[f("name")]).lower()] = logo(image_set)
        if langue == "en" and ident in francais:
            nom_set = francais[ident].get("name") or nom_set
            image_set = francais[ident].get("logo") or image_set
        groupe = series_fr.get(str(l[f("serieId")] or "").lower()) or l[f("serieName")] or ""
        sets[(langue, ident)] = (nom_set, logo(image_set), date or "", groupe, l[f("official")], l[f("nameEn")] or l[f("name")] or "")
    for langue, origine in [("en", "i"), ("ja", "j")]:
        t = charger(CATALOGUE + f"cards-{langue}.json")
        f = t["fields"].index
        for l in t["rows"]:
            cle_set = f'{origine}:{l[f("setId")]}'
            infos = sets.get((langue, l[f("setId")]))
            if infos:
                extensions[cle_set] = {"n": infos[0], "logo": infos[1], "d": infos[2], "g": infos[3], "t": infos[4], "en": infos[5]}
            image = l[f("image")] or ""
            recherche, nom_fr, numero = "", "", l[f("localId")]
            if origine == "i" and l[f("id")] in noms_fr:
                nom_fr = noms_fr[l[f("id")]]
                recherche = f'{nom_fr} {numero}'
                traductions.setdefault(l[f("name")], nom_fr)
            for v in l[f("variants")] or []:
                if len(v) > 1 and v[1]:
                    series[str(v[1])] = (infos[0] if infos else "", origine, image, cle_set if infos else "", recherche, nom_fr, numero)
    # Copie de secours pour les jours où le catalogue ne répond pas
    with gzip.open(HIST / "catalogue.gz", "wt") as fc:
        json.dump([series, extensions, traductions], fc)
except Exception as e:
    print("Séries indisponibles :", repr(e))
    secours = HIST / "catalogue.gz"
    if secours.exists():
        with gzip.open(secours, "rt") as fc:
            series, extensions, *reste = json.load(fc)
            traductions = reste[0] if reste else {}
        print("Copie de secours utilisée")

# Noms japonais des extensions (TCGdex), affichés dans la partie japonaise de l'application
try:
    demande = urllib.request.Request("https://api.tcgdex.net/v2/ja/sets", headers={"User-Agent": "radar"})
    japonais = {e["id"].lower(): e.get("name") or "" for e in charger(demande)}
    n = 0
    for cle_set, e in extensions.items():
        if not cle_set.startswith("j:"):
            continue
        ident = cle_set[2:].lower()
        nom_ja = japonais.get(ident) or japonais.get(ident.removeprefix("ja-")) or ""
        if re.search(r"[\u3040-\u30ff\u4e00-\u9fff]", nom_ja):  # seulement s'il est bien écrit en japonais
            e["ja"] = nom_ja
            n += 1
    print("Extensions avec nom japonais :", n)
except Exception as ex:
    print("Noms japonais indisponibles :", repr(ex))

def instable(historique):
    """Prix qui bondit d'au moins 25 % et chute aussi d'au moins 20 % d'un relevé à l'autre."""
    v = [x for x in historique if x]
    r = [b / a for a, b in zip(v, v[1:])]
    return any(x >= 1.25 for x in r) and any(x <= 0.8 for x in r)

def logo_scelle(nom):
    """Logo de l’extension dont le nom (le plus long) figure dans celui du produit."""
    trouves = [e for e in logos_en if re.search(rf"(?<!\w){re.escape(e)}(?!\w)", nom.lower())]
    return logos_en[max(trouves, key=len)] if trouves else ""

# Photos des produits scellés (PokéWallet, crédit affiché dans l’application).
# La formule gratuite permet 100 demandes par heure : les photos arrivent en plusieurs relevés.
DOSSIER_PHOTOS = HIST / "photos"
POKEWALLET = "https://api.pokewallet.io"

def mots_produit(t):
    """Même produit si les deux noms ont exactement les mêmes mots."""
    t = str(t or "").lower().replace("é", "e")
    return "".join(sorted(m for m in re.findall(r"[a-z0-9]+", t) if m not in ("pokemon", "the", "and", "tcg")))

def photos_scelles(voulus, cle_api, maximum=90):
    """voulus : {numéro Cardmarket: nom}, les plus importants d’abord. Rend les numéros qui ont une photo."""
    DOSSIER_PHOTOS.mkdir(exist_ok=True)
    fichier = HIST / "photos.json"
    memo = json.loads(fichier.read_text(encoding="utf-8")) if fichier.exists() else {}
    memo.setdefault("ids", {}); memo.setdefault("absents", [])
    demandes = 0

    def appel(chemin):
        nonlocal demandes
        demandes += 1
        req = urllib.request.Request(POKEWALLET + chemin, headers={"X-API-Key": cle_api, "User-Agent": "CardRise/1.0"})
        with urllib.request.urlopen(req, timeout=60) as rep:
            return rep.headers.get("Content-Type") or "", rep.read()

    try:
        aujourdhui = dt.date.today()
        if cle_api and (not memo.get("le") or (aujourdhui - dt.date.fromisoformat(memo["le"])).days >= 7):
            trouves = {}
            for mot in ("booster box", "elite trainer box", "booster bundle", "booster", "blister",
                        "collection", "tin", "deck", "box", "pack"):
                page = 1
                while demandes < 55:
                    _, corps = appel("/search?" + urllib.parse.urlencode({"q": mot, "limit": 100, "page": page}))
                    corps = json.loads(corps)
                    for x in corps.get("results") or []:
                        info = x.get("card_info") or {}
                        if info.get("product_type") == "sealed" and x.get("id"):
                            trouves[mots_produit(info.get("name"))] = x["id"]
                    if page >= min((corps.get("pagination") or {}).get("total_pages") or 1, 10):
                        break
                    page += 1
                    time.sleep(1)
            for ident, nom in voulus.items():
                if mots_produit(nom) in trouves:
                    memo["ids"][str(ident)] = trouves[mots_produit(nom)]
            memo["le"] = str(aujourdhui)
        for ident in voulus:
            k = str(ident)
            if not cle_api or demandes >= maximum:
                break
            image = DOSSIER_PHOTOS / f"{k}.jpg"
            if k not in memo["ids"] or k in memo["absents"] or image.exists():
                continue
            try:
                genre, contenu = appel(f"/images/{urllib.parse.quote(str(memo['ids'][k]))}?size=low")
                if genre.startswith("image/") and contenu:
                    image.write_bytes(contenu)
            except urllib.error.HTTPError as e:
                if e.code != 404:
                    raise
                memo["absents"].append(k)
            time.sleep(1)
    except Exception as ex:  # quota atteint, panne : les prix restent, sans les nouvelles photos
        print("Photos indisponibles :", repr(ex).replace(cle_api or "\0", "***"))
    fichier.write_text(json.dumps(memo, separators=(",", ":")), encoding="utf-8")
    avec = {i for i in voulus if (DOSSIER_PHOTOS / f"{i}.jpg").exists()}
    print("Photos de produits scellés :", len(avec), "- demandes :", demandes)
    return avec

# Les coffrets dresseur d’élite reçoivent leur photo en premier, puis les produits les plus chers
en_vente = sorted((i for i in scelles if f"{i}|" in prix),
                  key=lambda i: (scelles[i][1] != "Coffrets dresseur d’élite", -prix[f"{i}|"]))
avec_photo = photos_scelles({i: scelles[i][0] for i in en_vente}, os.environ.get("POKEWALLET_KEY", "").strip())

# Les produits scellés suivent le même chemin que les cartes, avec « s » comme origine
for ident, (nom, rayon) in scelles.items():
    noms[ident] = nom
    series[str(ident)] = [rayon, "s", f"photos/{ident}.jpg" if ident in avec_photo else logo_scelle(nom), "s:" + rayon, "", nom, ""]
    extensions["s:" + rayon] = {"n": rayon, "logo": "", "d": "", "g": "Catégories"}
    cle = f"{ident}|"
    if cle in prix:
        # Cardmarket ne donne pas toujours leurs moyennes : on les calcule sur l'historique
        m = list(moyennes.get(cle) or [None] * 4)
        for i, duree in [(2, 7), (3, 30)]:
            v = [r[cle] for r in releves[-duree:] if r.get(cle)]
            if not m[i] and len(v) >= duree * 2 // 3:
                m[i] = round(sum(v) / len(v), 2)
        moyennes[cle] = m
print("Produits scellés :", sum(1 for i in scelles if f"{i}|" in prix))

# Noms japonais des Pokémon (PokeAPI), pour l’application en japonais
especes = []
try:
    demande = urllib.request.Request("https://raw.githubusercontent.com/PokeAPI/pokeapi/master/data/v2/csv/pokemon_species_names.csv",
                                     headers={"User-Agent": "radar"})
    with urllib.request.urlopen(demande, timeout=60) as rep:
        lignes = list(csv.DictReader(io.TextIOWrapper(rep, encoding="utf-8")))
    par_langue = {}
    for l in lignes:
        par_langue.setdefault(l["pokemon_species_id"], {})[l["local_language_id"]] = l["name"]
    especes = {d["9"]: d.get("11") or d.get("1") for d in par_langue.values() if d.get("9") and (d.get("11") or d.get("1"))}
    motif_especes = re.compile(r"(?<!\w)(" + "|".join(re.escape(n) for n in sorted(especes, key=len, reverse=True)) + r")(?!\w)")
    print("Noms japonais de Pokémon :", len(especes))
except Exception as ex:
    print("Noms japonais de Pokémon indisponibles :", repr(ex))

def nom_japonais(anglais):
    """Nom de la carte avec le Pokémon écrit en japonais ; vide s’il n’y en a pas."""
    if not especes:
        return ""
    ja, n = motif_especes.subn(lambda m: especes[m.group(1)], anglais)
    return ja if n else ""

cartes, hausses, baisses = [], [], []
for cle, v in prix.items():
    a = releves[ref].get(cle) or v
    if max(a, v) < 25:
        continue
    idp, variante = cle.split("|")
    nom = noms.get(int(idp), idp) + variante
    pct = (v / a - 1) * 100
    base = noms.get(int(idp), idp).split(" [")[0]
    s, o, img, x, r, nom_fr, numero = (list(series.get(idp, [])) + [""] * 7)[:7]
    cartes.append({"id": idp, "n": nom, "p": v, "c": round(pct, 1), "s": s, "o": o, "img": img, "x": x, "r": r, "m": moyennes[cle],
                   "nf": nom_fr or traductions.get(base, base), "num": numero, "nj": nom_japonais(base),
                   "h": [r.get(cle) for r in releves]})
    if anciens and not (o == "s" and abs(pct) > 50) and not instable(cartes[-1]["h"][ref:]) and abs(pct) >= seuil(max(a, v) if pct < 0 else max(v, 25)):
        (hausses if pct > 0 else baisses).append(
            (abs(v - a), f"{nom} : {a:.2f} € → {v:.2f} € ({pct:+.0f} %)"))

print("Cartes avec série :", sum(1 for c in cartes if c["s"]), "sur", len(cartes))

def ventes_valo(cartes, cle_api, aujourdhui):
    """Ajoute « v » (ventes eBay France sur 30 jours, Valo.Data) aux cartes suivies dans ALERTES.

    Clé gratuite limitée : au plus 16 requêtes par jour, chaque carte rafraîchie une fois par semaine."""
    fichier = HIST / "valo.json"
    memo = json.loads(fichier.read_text(encoding="utf-8")) if fichier.exists() else {}
    memo.setdefault("cartes", {})
    if memo.get("jour") != str(aujourdhui):
        memo["jour"], memo["requetes"] = str(aujourdhui), 0
    voulues = {m.split(":")[0].strip() for m in os.environ.get("ALERTES", "").split(",") if m.strip()}
    suivies = [c for c in cartes if c["id"] in voulues and c["o"] == "i" and "(holo/reverse)" not in c["n"]]

    def simple(t):
        t = unicodedata.normalize("NFD", str(t or "").lower())
        return "".join(x for x in t if x.isalnum())

    def appel(chemin):
        memo["requetes"] += 1
        req = urllib.request.Request("https://api.valotcg.com/data/v1" + chemin,
                                     headers={"Authorization": "Bearer " + cle_api, "User-Agent": "CardRise/1.0"})
        with urllib.request.urlopen(req, timeout=30) as r:
            d = json.load(r)
        return d.get("data", d)

    def age(e):
        return (aujourdhui - dt.date.fromisoformat(e["le"])).days if e.get("le") else 999

    try:
        for c in sorted(suivies, key=lambda c: -age(memo["cartes"].get(c["id"], {}))):
            e = memo["cartes"].get(c["id"], {})
            if not cle_api or age(e) < (30 if "ref" in e and e["ref"] is None else 7):
                continue
            if memo["requetes"] > 14:
                break
            if not e.get("ref"):
                q = f'{c["nf"]} {c["num"]} {c["s"]} fr'
                trouve = appel("/analysis/identify?" + urllib.parse.urlencode({"q": q, "game": "pokemon"}))
                e["ref"] = None
                for x in trouve.get("candidates", []):
                    k = x.get("card", {})
                    # nom, numéro et extension doivent tous correspondre : mieux vaut rien qu'une autre carte
                    if (k.get("language") == "fr" and simple(k.get("name")) == simple(c["nf"])
                            and str(k.get("number", "")).split("/")[0].lstrip("0") == str(c["num"]).lstrip("0")
                            and simple((k.get("edition") or {}).get("name")) == simple(c["s"])):
                        e["ref"] = int(k["card_id"])
                        break
            e.pop("v", None)
            if e["ref"]:
                prix_valo = appel(f'/analysis/cards/{e["ref"]}/summary').get("valotcg_price") or {}
                base = prix_valo.get("based_on") or {}
                if (base.get("source") == "ebay" and base.get("market_language") == "fr"
                        and isinstance(base.get("sales_count"), int) and prix_valo.get("currency") == "EUR"
                        and prix_valo.get("amount")):
                    e["v"] = {"n": base["sales_count"], "p": prix_valo["amount"]}
            e["le"] = str(aujourdhui)
            memo["cartes"][c["id"]] = e
    except Exception as ex:  # quota atteint, panne : les cartes restent, sans les ventes
        print("Ventes Valo indisponibles :", repr(ex))
    for c in suivies:
        e = memo["cartes"].get(c["id"], {})
        if e.get("v") and age(e) <= 14:
            c["v"] = dict(e["v"], le=e["le"])
    fichier.write_text(json.dumps(memo, separators=(",", ":")), encoding="utf-8")
    print("Ventes Valo :", len(suivies), "cartes suivies,", sum(1 for c in suivies if "v" in c), "avec ventes")

ventes_valo(cartes, os.environ.get("VALO_KEY", "").strip(), dt.datetime.now(ZoneInfo("Europe/Paris")).date())

site = pathlib.Path("site"); site.mkdir(exist_ok=True)

# Toutes les autres cartes connues (sans courbe), pour la recherche et la collection
suivies = {(c["id"], "(holo/reverse)" in c["n"]) for c in cartes}
autres, cles_autres, paquets = [], set(), {}
for cle, v in prix.items():
    idp, variante = cle.split("|")
    if (idp, bool(variante)) in suivies or idp not in series:
        continue
    s, o, img, x, r, nom_fr, numero = (list(series[idp]) + [""] * 7)[:7]
    base = noms.get(int(idp), idp).split(" [")[0]
    autres.append([idp, 1 if variante else 0, v, nom_fr or traductions.get(base, base), x, numero, img, o, s, base, nom_japonais(base)])
    cles_autres.add(x)
    paquets.setdefault(int(idp) % 100, {})[cle] = [r.get(cle) for r in releves]
(site / "h").mkdir(exist_ok=True)
for n, lot in paquets.items():
    (site / "h" / f"{n}.json").write_text(json.dumps(lot, separators=(",", ":")), encoding="utf-8")
(site / "tous.json").write_text(json.dumps(autres, separators=(",", ":")), encoding="utf-8")
(site / "data.json").write_text(json.dumps(
    {"jours": jours, "depuis": jours[ref], "cartes": cartes,
     "extensions": {x: extensions[x] for x in {c["x"] for c in cartes} | cles_autres if x in extensions}}), encoding="utf-8")
# Numéro de version de la page, pour que l'application se recharge après un changement
page = pathlib.Path("page.html").read_text(encoding="utf-8")
version = hashlib.sha256(page.encode("utf-8")).hexdigest()[:12]
(site / "index.html").write_text(page.replace("__VERSION__", version), encoding="utf-8")
(site / "version.txt").write_text(version, encoding="utf-8")

# Case « test » cochée dans « Run workflow » : message envoyé tout de suite, pour vérifier ntfy
if os.environ.get("TEST_NOTIF") == "true":
    notifier("CardRise : test", "Les notifications fonctionnent.", immediat=True)

if not deja:
    if anciens:
        hausses.sort(reverse=True); baisses.sort(reverse=True)
        texte = "\n".join([f"{len(hausses)} hausses"] + [t for _, t in hausses[:7]]
                          + [f"{len(baisses)} baisses"] + [t for _, t in baisses[:7]])
    else:
        texte = f"Collecte du {jour} OK ({len(jours)} jour(s)). Alertes après 30 jours."
    notifier("CardRise", texte[:3500])

    def nom_carte(ident):
        infos = (list(series.get(ident, [])) + [""] * 7)[:7]
        base = noms.get(int(ident), ident).split(" [")[0]
        nom_fr = infos[5] or traductions.get(base, base)
        return f"{nom_fr} {infos[6]}".strip()

    atteintes = alertes_atteintes(os.environ.get("ALERTES"), prix, nom_carte)
    if atteintes:
        notifier("CardRise : prix atteint", "\n".join(atteintes)[:3500])
    bons = baisses_favoris(os.environ.get("ALERTES"), prix, moyennes, nom_carte)
    if bons:
        notifier("CardRise : carte en baisse de 10 %", "\n".join(bons)[:3500])
# Logo affiché sur l’écran d’accueil
for nom_fichier in ("icone.png", "icone-noel.png", "sw.js", "manifest.json", "confidentialite.html"):
    (site / nom_fichier).write_bytes(pathlib.Path(nom_fichier).read_bytes())
# Photos des produits scellés déjà récupérées
(site / "photos").mkdir(exist_ok=True)
for f in DOSSIER_PHOTOS.glob("*.jpg"):
    (site / "photos" / f.name).write_bytes(f.read_bytes())
# Police de l’application
(site / "polices").mkdir(exist_ok=True)
for f in pathlib.Path("polices").iterdir():
    (site / "polices" / f.name).write_bytes(f.read_bytes())
pathlib.Path("notifications.json").write_text(json.dumps(A_ENVOYER, ensure_ascii=False), encoding="utf-8")
