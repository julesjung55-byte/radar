"""Essai des produits scellés de Valo.Data : la clé y donne-t-elle accès, et y a-t-il des photos ?"""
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

resultat = {"cle_presente": bool(CLE)}
if CLE:
    code, trouve = appel("/sealed?" + urllib.parse.urlencode({"game": "pokemon", "q": "display", "language": "fr", "page_size": 20}))
    liste = []
    if code == 200:
        liste = next((v for v in [trouve.get(k) for k in ("data", "items", "results", "sealed")] if isinstance(v, list)), [])
    resultat["recherche"] = {"http": code, "champs": sorted(trouve) if code == 200 else erreur(trouve), "nombre": len(liste),
                             "champs_produit": sorted(liste[0]) if liste else [],
                             "avec_photo": sum(1 for p in liste if p.get("image_url"))}
    if liste:
        ident = liste[0].get("sealed_id") or liste[0].get("id")
        code, fiche = appel(f"/sealed/{ident}")
        f = fiche.get("data", fiche) if code == 200 else {}
        resultat["fiche"] = {"http": code, "champs": sorted(f) if code == 200 else erreur(fiche), "photo": f.get("image_url")}
pathlib.Path("valo_test.json").write_text(json.dumps(resultat, ensure_ascii=False, indent=1), encoding="utf-8")
print("Essai terminé :", {k: v.get("http") for k, v in resultat.items() if isinstance(v, dict)} or "clé absente")
