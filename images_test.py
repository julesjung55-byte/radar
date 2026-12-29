"""Essai : quelles images de cartes (30 € et plus) ne se chargent pas ? Résultat dans images_test.json."""
import collections, concurrent.futures, glob, gzip, json, urllib.error, urllib.request

series = json.load(gzip.open("historique/catalogue.gz", "rt", encoding="utf-8"))[0]
prix = json.load(gzip.open(sorted(glob.glob("historique/2*.json.gz"))[-1], "rt", encoding="utf-8"))

def adresses(origine, image):
    """Mêmes adresses que dans l'application."""
    if not image:
        return []
    if image.startswith("http"):
        return [image]
    u = "https://assets.tcgdex.net/" + image
    l = [u.replace("/en/", "/fr/") + "/low.webp"] if origine == "i" else []
    return l + [u + "/low.webp"]

def essayer(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X)",
                                               "Referer": "https://julesjung55-byte.github.io/", "Accept": "image/*"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            genre = r.headers.get("Content-Type") or ""
            return "ok" if genre.startswith("image/") else "pas une image"
    except urllib.error.HTTPError as e:
        return f"erreur {e.code}"
    except Exception as e:
        return type(e).__name__

cartes = {}
for cle, p in prix.items():
    ident = cle.split("|")[0]
    s = series.get(ident)
    if p >= 30 and s and s[1] in ("i", "j"):
        cartes[ident] = s

def verifier(ident):
    s = cartes[ident]
    etats = []
    for url in adresses(s[1], s[2]):
        etat = essayer(url)
        if etat == "ok":
            return ident, None
        etats.append((url, etat))
    return ident, etats

with concurrent.futures.ThreadPoolExecutor(8) as ex:
    resultats = list(ex.map(verifier, cartes))

total, echecs, erreurs, exemples = collections.Counter(), collections.Counter(), collections.Counter(), {}
manquantes = []
for ident, etats in resultats:
    s = cartes[ident]
    hote = "aucune adresse" if not s[2] else (s[2].split("/")[2] if s[2].startswith("http") else "assets.tcgdex.net")
    total[hote] += 1
    if etats is None:
        continue
    echecs[hote] += 1
    manquantes.append(ident)
    for url, etat in etats[-1:]:
        erreurs[f"{hote} : {etat}"] += 1
    exemples.setdefault(hote, [])
    if len(exemples[hote]) < 8:
        exemples[hote].append({"id": ident, "serie": s[0], "numero": s[6], "essais": etats})

resume = {"cartes": len(cartes), "sans_image": len(manquantes), "par_site": dict(total), "echecs_par_site": dict(echecs),
          "erreurs": dict(erreurs), "exemples": exemples, "ids": manquantes}
with open("images_test.json", "w", encoding="utf-8") as f:
    json.dump(resume, f, ensure_ascii=False, indent=1)
print(json.dumps({k: v for k, v in resume.items() if k not in ("ids", "exemples")}, ensure_ascii=False, indent=1))
