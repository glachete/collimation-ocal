"""Envoi du diagnostic par le bouton « Signaler un problème » (20/12), seulement sur clic, et des bilans automatiques
acceptes par l'utilisateur (bilan.py, 29/12).

Le rapport part dans un formulaire Google, sans compte, sans adresse ni mot de passe dans le programme.
FORMULAIRE vide : rien ne part, le bouton cree seulement le fichier, comme avant."""
import urllib.error
import urllib.parse
import urllib.request

FORMULAIRE = 'https://docs.google.com/forms/d/e/1FAIpQLScivuX8Ft6hPOUwt7Uln7rRrBa2S_ZzB3W_QtRiNnJ75Khfzg/formResponse'
CHAMP = 'entry.1478817374'
MAXI = 30000                    # caracteres ; un rapport en fait environ 3000


def actif():
    return bool(FORMULAIRE and CHAMP)


def envoyer(texte):
    """'envoye', 'hors_ligne' (pas d'Internet) ou 'refuse' (le formulaire ne l'a pas pris)."""
    corps = urllib.parse.urlencode({CHAMP: texte[:MAXI]}).encode()
    try:
        with urllib.request.urlopen(urllib.request.Request(FORMULAIRE, corps), timeout=12) as r:
            return 'envoye' if r.status == 200 and '/formResponse' in r.url else 'refuse'
    except urllib.error.HTTPError:
        return 'refuse'
    except (OSError, ValueError):
        return 'hors_ligne'
