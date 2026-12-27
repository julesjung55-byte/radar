"""Envoie les notifications de CardRise à l'iPhone abonné (Web Push, RFC 8291 et 8292)."""
import base64, datetime as dt, hashlib, hmac, json, os, pathlib, time, urllib.error, urllib.parse, urllib.request
from zoneinfo import ZoneInfo
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, utils
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

def b64(octets): return base64.urlsafe_b64encode(octets).rstrip(b"=").decode()
def deb64(texte): return base64.urlsafe_b64decode(texte + "=" * (-len(texte) % 4))
def mac(cle, texte): return hmac.new(cle, texte, hashlib.sha256).digest()
def point(cle): return cle.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)

def chiffrer(message, p256dh, auth):
    destinataire = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), p256dh)
    ephemere = ec.generate_private_key(ec.SECP256R1())
    public = point(ephemere.public_key())
    partage = ephemere.exchange(ec.ECDH(), destinataire)
    ikm = mac(mac(auth, partage), b"WebPush: info\0" + p256dh + public + b"\1")
    sel = os.urandom(16)
    prk = mac(sel, ikm)
    cle = mac(prk, b"Content-Encoding: aes128gcm\0\1")[:16]
    nonce = mac(prk, b"Content-Encoding: nonce\0\1")[:12]
    return sel + (4096).to_bytes(4, "big") + bytes([len(public)]) + public + AESGCM(cle).encrypt(nonce, message + b"\2", None)

def jeton(adresse, secrete):
    u = urllib.parse.urlsplit(adresse)
    corps = b64(b'{"typ":"JWT","alg":"ES256"}') + "." + b64(json.dumps(
        {"aud": f"{u.scheme}://{u.netloc}", "exp": int(time.time()) + 12 * 3600,
         "sub": "https://julesjung55-byte.github.io/radar/"}).encode())
    cle = ec.derive_private_key(int.from_bytes(deb64(secrete), "big"), ec.SECP256R1())
    r, s = utils.decode_dss_signature(cle.sign(corps.encode(), ec.ECDSA(hashes.SHA256())))
    return corps + "." + b64(r.to_bytes(32, "big") + s.to_bytes(32, "big"))

def envoyer(code, titre, texte):
    abo = code["abonnement"]
    # un message Web Push est limité à environ 4 Ko
    texte = texte.encode()[:2500].decode(errors="ignore")
    message = json.dumps({"titre": titre, "texte": texte}, ensure_ascii=False).encode()
    req = urllib.request.Request(abo["endpoint"], data=chiffrer(message, deb64(abo["keys"]["p256dh"]), deb64(abo["keys"]["auth"])), headers={
        "Authorization": f"vapid t={jeton(abo['endpoint'], code['cle'])}, k={code['pub']}",
        "Content-Encoding": "aes128gcm", "Content-Type": "application/octet-stream", "TTL": "86400", "Urgency": "high"})
    urllib.request.urlopen(req, timeout=30)

def main():
    fichier = pathlib.Path("notifications.json")
    messages = json.loads(fichier.read_text(encoding="utf-8")) if fichier.exists() else []
    brut = os.environ.get("PUSH", "").strip()
    if not brut:
        if os.environ.get("TEST_NOTIF") == "true":
            print("::warning::Secret PUSH absent : activez les notifications dans CardRise.")
        return
    if not messages:
        return
    try:
        code = json.loads(brut)
        # le relevé du matin part à 8 h, heure de Paris
        maintenant = dt.datetime.now(ZoneInfo("Europe/Paris"))
        attente = (maintenant.replace(hour=8, minute=0, second=0, microsecond=0) - maintenant).total_seconds()
        if os.environ.get("GITHUB_EVENT_NAME") == "schedule" and attente > 0:
            time.sleep(attente)
        for titre, texte in messages:
            envoyer(code, titre, texte)
            print("Notification envoyée à CardRise.")
    except urllib.error.HTTPError as e:
        raise SystemExit(f"::error::Envoi refusé ({e.code}). Réactivez les notifications dans CardRise et remplacez le secret PUSH.")
    except (ValueError, KeyError, TypeError):
        raise SystemExit("::error::Secret PUSH illisible : recopiez le code en entier depuis CardRise.")

if __name__ == "__main__":
    main()
