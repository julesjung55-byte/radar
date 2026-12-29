"""Essai : cartes de 30 € et plus absentes du catalogue. Que sait PokéWallet d'elles ? Résultat dans cartes_test.json."""
import glob, gzip, json, os, time, urllib.parse, urllib.request

def lire(url, entetes=None):
    req = urllib.request.Request(url, headers={"User-Agent": "CardRise/1.0", **(entetes or {})})
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.load(r)

series = json.load(gzip.open("historique/catalogue.gz", "rt", encoding="utf-8"))[0]
prix = json.load(gzip.open(sorted(glob.glob("historique/2*.json.gz"))[-1], "rt", encoding="utf-8"))
produits = lire("https://downloads.s3.cardmarket.com/productCatalog/productList/products_singles_6.json")["products"]
meilleur = {}
for k, v in prix.items():
    i = k.split("|")[0]
    meilleur[i] = max(v, meilleur.get(i, 0))
manquantes = []
for p in produits:
    i = str(p["idProduct"])
    valeur = meilleur.get(i, 0)
    if valeur >= 30 and i not in series:
        manquantes.append([p["idProduct"], p["name"], p.get("idExpansion"), valeur])
manquantes.sort(key=lambda x: -x[3])

cle = os.environ["POKEWALLET_KEY"].strip()
entetes = {"X-API-Key": cle}
resultat = {"manquantes": manquantes, "sets": [], "exemples": []}
try:
    resultat["sets"] = lire("https://api.pokewallet.io/sets", entetes).get("data") or []
    voulus = {275628, 564053, 288538}
    echantillon = [x for x in manquantes if x[0] in voulus] + manquantes[::max(1, len(manquantes) // 25)]
    for ident, nom, extension, _ in echantillon[:28]:
        time.sleep(1)
        mot = nom.split(" [")[0]
        corps = lire("https://api.pokewallet.io/search?" + urllib.parse.urlencode({"q": mot, "limit": 100}), entetes)
        trouves = []
        for x in corps.get("results") or []:
            info, cm = x.get("card_info") or {}, x.get("cardmarket") or {}
            trouves.append({"id": x.get("id"), "nom": info.get("name"), "set": info.get("set_name"), "set_id": info.get("set_id"),
                            "numero": info.get("card_number"), "images": x.get("images"),
                            "cm_nom": cm.get("product_name"), "cm_url": cm.get("product_url"),
                            "cm_prix": [[v.get("variant_type"), v.get("trend"), v.get("avg30")] for v in cm.get("prices") or []]})
        resultat["exemples"].append({"id": ident, "nom": nom, "extension": extension,
                                     "total": (corps.get("pagination") or {}).get("total"), "trouves": trouves})
except Exception as e:  # quota atteint ou panne : on garde ce qui a été trouvé
    resultat["arret"] = repr(e).replace(cle, "***")
    print("Arrêt :", resultat["arret"])

with open("cartes_test.json", "w", encoding="utf-8") as f:
    json.dump(resultat, f, ensure_ascii=False, separators=(",", ":"))
print("Cartes manquantes :", len(manquantes), "- extensions :", len(resultat["sets"]), "- exemples :", len(resultat["exemples"]))
