"""Essai PokéWallet : combien de produits scellés Cardmarket ont une photo ? Aucune image n’est enregistrée."""
import json, os, pathlib, re, time, urllib.error, urllib.parse, urllib.request

API = "https://api.pokewallet.io"
CLE = os.environ.get("POKEWALLET_KEY", "").strip()
MAX_REQUETES = 80  # la formule gratuite en permet 100 par heure
RECHERCHES = ["booster box", "elite trainer box", "booster bundle", "booster", "blister", "collection", "tin", "deck"]
requetes = 0

def appel(chemin, brut=False):
    global requetes
    requetes += 1
    req = urllib.request.Request(API + chemin, headers={"X-API-Key": CLE, "User-Agent": "CardRise/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            if brut:
                return r.status, {"type": r.headers.get("Content-Type"), "octets": len(r.read())}
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        return e.code, {"erreur": e.read(400).decode("utf-8", "replace").replace(CLE, "***")}
    except (urllib.error.URLError, ValueError, TimeoutError) as e:
        return 0, {"erreur": str(e)[:200]}

def simple(t):
    t = str(t or "").lower().replace("é", "e")
    return "".join(sorted(m for m in re.findall(r"[a-z0-9]+", t) if m not in ("pokemon", "the", "and", "tcg")))

def cardmarket():
    url = "https://downloads.s3.cardmarket.com/productCatalog/productList/products_nonsingles_6.json"
    with urllib.request.urlopen(url, timeout=120) as r:
        return [p["name"] for p in json.load(r)["products"]]

resultat = {"cle_presente": bool(CLE)}
if CLE:
    scelles = {}
    for mot in RECHERCHES:
        page = 1
        while requetes < MAX_REQUETES:
            code, corps = appel("/search?" + urllib.parse.urlencode({"q": mot, "limit": 100, "page": page}))
            if code != 200:
                resultat.setdefault("erreurs", []).append([mot, page, code, corps.get("erreur")])
                break
            for x in corps.get("results") or []:
                info = x.get("card_info") or {}
                if info.get("product_type") == "sealed":
                    scelles[x.get("id")] = info.get("name") or info.get("clean_name")
            fin = (corps.get("pagination") or {}).get("total_pages") or 1
            if page >= min(fin, 10):
                break
            page += 1
            time.sleep(1)
    noms = cardmarket()
    cles = {simple(n): i for i, n in scelles.items()}
    reconnus = [n for n in noms if simple(n) in cles]
    resultat.update({"requetes": requetes, "produits_pokewallet": len(scelles), "produits_cardmarket": len(noms),
                     "reconnus": len(reconnus), "exemples_reconnus": reconnus[:8],
                     "exemples_non_reconnus": [n for n in noms if simple(n) not in cles][-12:],
                     "exemples_pokewallet": list(scelles.values())[:12]})
    if reconnus:  # une seule image demandée, pour vérifier qu’elle existe ; elle n’est pas gardée
        code, info = appel(f"/images/{urllib.parse.quote(str(cles[simple(reconnus[0])]))}?size=low", brut=True)
        resultat["image"] = {"http": code, **info}
pathlib.Path("pokewallet_test.json").write_text(json.dumps(resultat, ensure_ascii=False, indent=1), encoding="utf-8")
print("Essai terminé")
