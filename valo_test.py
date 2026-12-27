"""Essai unique de la clé VALO_KEY : note la forme des réponses de Valo.Data (pas les prix)."""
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
    code, trouve = appel("/analysis/identify?" + urllib.parse.urlencode({"q": "dracaufeu ex 199 151 fr", "game": "pokemon"}))
    resultat["identify"] = {"http": code, "reponse": forme(trouve) if code == 200 else erreur(trouve)}
    try:
        ident = int(trouve.get("data", trouve)["candidates"][0]["card"]["card_id"])
    except (KeyError, IndexError, TypeError, ValueError):
        ident = None
    if ident:
        code, resume = appel(f"/analysis/cards/{ident}/summary")
        resultat["summary"] = {"http": code, "reponse": forme(resume) if code == 200 else erreur(resume)}
pathlib.Path("valo_test.json").write_text(json.dumps(resultat, ensure_ascii=False, indent=1), encoding="utf-8")
print("Essai terminé :", {k: v.get("http") for k, v in resultat.items() if isinstance(v, dict)} or "clé absente")
