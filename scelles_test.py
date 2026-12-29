"""Essai : quels produits scellés n'ont pas de photo, et que propose PokéWallet ? Résultat dans scelles_test.json."""
import glob, gzip, json, os, pathlib, time, urllib.parse, urllib.request

def lire(url, entetes=None):
    req = urllib.request.Request(url, headers={"User-Agent": "CardRise/1.0", **(entetes or {})})
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.load(r)

prix = json.load(gzip.open(sorted(glob.glob("historique/2*.json.gz"))[-1], "rt", encoding="utf-8"))
produits = lire("https://downloads.s3.cardmarket.com/productCatalog/productList/products_nonsingles_6.json")["products"]
sans_photo = [[p["idProduct"], p["name"], p.get("categoryName"), prix[f"{p['idProduct']}|"]]
              for p in produits
              if f"{p['idProduct']}|" in prix and not pathlib.Path(f"historique/photos/{p['idProduct']}.jpg").exists()]

cle = os.environ["POKEWALLET_KEY"].strip()
trouves, demandes = {}, 0
try:
    for mot in ("booster box", "elite trainer box", "booster bundle", "booster", "blister",
                "collection", "tin", "deck", "box", "pack"):
        page = 1
        while demandes < 90:
            demandes += 1
            corps = lire("https://api.pokewallet.io/search?" + urllib.parse.urlencode({"q": mot, "limit": 100, "page": page}),
                         {"X-API-Key": cle})
            for x in corps.get("results") or []:
                info = x.get("card_info") or {}
                if info.get("product_type") == "sealed" and x.get("id"):
                    trouves[x["id"]] = [info.get("name"), info.get("set_name")]
            if page >= min((corps.get("pagination") or {}).get("total_pages") or 1, 20):
                break
            page += 1
            time.sleep(1)
except Exception as e:  # quota atteint ou panne : on garde ce qui a été trouvé
    print("Arrêt :", repr(e).replace(cle, "***"))

with open("scelles_test.json", "w", encoding="utf-8") as f:
    json.dump({"sans_photo": sans_photo, "pokewallet": trouves}, f, ensure_ascii=False, separators=(",", ":"))
print("Sans photo :", len(sans_photo), "- produits PokéWallet :", len(trouves), "- demandes :", demandes)
