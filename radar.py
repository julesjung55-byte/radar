import datetime as dt, gzip, json, os, pathlib, urllib.request

BASE = "https://downloads.s3.cardmarket.com/productCatalog/"
GUIDE = BASE + "priceGuide/price_guide_6.json"
CARTES = BASE + "productList/products_singles_6.json"
HIST = pathlib.Path("historique"); HIST.mkdir(exist_ok=True)

def charger(url):
    with urllib.request.urlopen(url, timeout=120) as r:
        return json.load(r)

def seuil(prix):
    for mini, s in [(500, 10), (100, 12), (50, 15), (30, 20), (25, 25)]:
        if prix >= mini:
            return s

def notifier(titre, texte):
    sujet = os.environ.get("NTFY_TOPIC")
    if not sujet:
        return
    req = urllib.request.Request("https://ntfy.sh/" + sujet,
        data=texte.encode(), headers={"Title": titre})
    urllib.request.urlopen(req, timeout=30)

guide = charger(GUIDE)
jour = dt.date.fromisoformat(guide["createdAt"][:10])
prix = {}
for p in guide["priceGuides"]:
    for suffixe, variante in [("", ""), ("-holo", " (holo/reverse)")]:
        v = p.get("trend" + suffixe)
        if v:
            prix[f'{p["idProduct"]}|{variante}'] = v

fichier = HIST / f"{jour}.json.gz"
deja = fichier.exists()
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
limite = str(jour - dt.timedelta(days=10))
anciens = [i for i, d in enumerate(jours) if d <= limite]
ref = anciens[-1] if anciens else 0
noms = {c["idProduct"]: c["name"] for c in charger(CARTES)["products"]}

# Séries et origine de chaque carte (catalogue tiers, non officiel)
series = {}
CATALOGUE = "https://raw.githubusercontent.com/ZyzyThePizi/pokemon-price-data/main/catalog/v2/"
try:
    t = charger(CATALOGUE + "sets.json")
    f = t["fields"].index
    sets = {(l[f("lang")], l[f("id")]): l[f("nameEn")] or l[f("name")] for l in t["rows"]}
    for langue, origine in [("en", "i"), ("ja", "j")]:
        t = charger(CATALOGUE + f"cards-{langue}.json")
        f = t["fields"].index
        for l in t["rows"]:
            nom_serie = sets.get((langue, l[f("setId")]))
            if nom_serie and origine == "j":
                nom_serie += " (JP)"
            image = l[f("image")] or ""
            for v in l[f("variants")] or []:
                if len(v) > 1 and v[1]:
                    series[str(v[1])] = (nom_serie or "", origine, image)
except Exception as e:
    print("Séries indisponibles :", repr(e))

cartes, hausses, baisses = [], [], []
for cle, v in prix.items():
    a = releves[ref].get(cle) or v
    if max(a, v) < 25:
        continue
    idp, variante = cle.split("|")
    nom = noms.get(int(idp), idp) + variante
    pct = (v / a - 1) * 100
    s, o, img = series.get(idp, ("", "", ""))
    cartes.append({"id": idp, "n": nom, "p": v, "c": round(pct, 1), "s": s, "o": o, "img": img,
                   "h": [r.get(cle) for r in releves]})
    if anciens and abs(pct) >= seuil(max(a, v) if pct < 0 else max(v, 25)):
        (hausses if pct > 0 else baisses).append(
            (abs(v - a), f"{nom} : {a:.2f} € → {v:.2f} € ({pct:+.0f} %)"))

print("Cartes avec série :", sum(1 for c in cartes if c["s"]), "sur", len(cartes))

site = pathlib.Path("site"); site.mkdir(exist_ok=True)
(site / "data.json").write_text(json.dumps(
    {"jours": jours, "depuis": jours[ref], "cartes": cartes}), encoding="utf-8")
(site / "index.html").write_text(
    pathlib.Path("page.html").read_text(encoding="utf-8"), encoding="utf-8")

if not deja:
    if anciens:
        hausses.sort(reverse=True); baisses.sort(reverse=True)
        texte = "\n".join([f"{len(hausses)} hausses"] + [t for _, t in hausses[:7]]
                          + [f"{len(baisses)} baisses"] + [t for _, t in baisses[:7]])
    else:
        texte = f"Collecte du {jour} OK ({len(jours)} jour(s)). Alertes après 10 jours."
    notifier("Radar", texte[:3500])
