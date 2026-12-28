"""Pourquoi aucune photo de produit scellé n’est reliée ? Compare Valo.Data et la liste Cardmarket."""
import json, os, pathlib, re, urllib.error, urllib.parse, urllib.request

API = "https://api.valotcg.com/data/v1"
CLE = os.environ.get("VALO_KEY", "").strip()
# seules valeurs recopiées : nombres de ventes, durées et états
UTILES = re.compile(r"sales|count|window|confidence|status|source|metric|language|market|code")

def appel(chemin):
    req = urllib.request.Request(API + chemin, headers={"Authorization": "Bearer " + CLE, "User-Agent": "CardRise/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read())
        except ValueError:
            return e.code, None
    except (urllib.error.URLError, ValueError) as e:
        return 0, {"message": str(e)[:200]}

def forme(x, nom=""):
    if isinstance(x, dict):
        return {k: forme(v, k) for k, v in x.items()}
    if isinstance(x, list):
        return [forme(v, nom) for v in x[:6]]
    return x if UTILES.search(nom) or nom == "card_id" else type(x).__name__

def erreur(corps):
    return json.dumps(corps, ensure_ascii=False)[:600].replace(CLE or "\0", "***")

def cardmarket():
    url = "https://downloads.s3.cardmarket.com/productCatalog/productList/products_nonsingles_6.json"
    with urllib.request.urlopen(url, timeout=60) as r:
        return {p["idProduct"]: p["name"] for p in json.load(r)["products"]}

def simple(t):
    return re.sub(r"[^a-z0-9]", "", str(t or "").lower())

resultat = {"cle_presente": bool(CLE)}
if CLE:
    produits = cardmarket()
    noms = {simple(n) for n in produits.values()}
    resultat["cardmarket"] = {"produits": len(produits), "exemples": list(produits.items())[-5:]}
    for langue in ("fr", "en"):
        suite = None
        for page in (1, 2, 3):
            args = {"game": "pokemon", "language": langue, "page_size": 100}
            if suite:
                args["cursor"] = suite
            code, corps = appel("/sealed?" + urllib.parse.urlencode(args))
            if code != 200:
                resultat[f"{langue}{page}"] = {"http": code, "erreur": erreur(corps)}
                break
            liste = corps.get("items", [])
            resultat[f"{langue}{page}"] = {
                "http": code, "nombre": len(liste),
                "avec_numero": sum(1 for p in liste if p.get("cardmarket_product_id")),
                "numero_reconnu": sum(1 for p in liste if p.get("cardmarket_product_id") in produits),
                "nom_reconnu": sum(1 for p in liste if simple(p.get("name")) in noms),
                "avec_photo": sum(1 for p in liste if p.get("image_url")),
                "exemples": [[p.get("name"), p.get("cardmarket_product_id")] for p in liste[:5]]}
            suite = corps.get("next_cursor")
            if not suite:
                break
pathlib.Path("valo_test.json").write_text(json.dumps(resultat, ensure_ascii=False, indent=1), encoding="utf-8")
print("Essai terminé")
