"""Recherche des trois bords par trois méthodes, dans un ordre propre à chaque bord (utilisateur, 25/12/2026).

La première est celle qui réussit le plus souvent sur ce bord ; une des deux autres doit donner le même cercle.
Sans confirmation le bord n'est pas retenu : le programme montre le cercle de la première méthode qui en voit un,
et utilisateur le valide ou clique le bord à la main (sa décision, 25/12).
Ordres tirés des envois reçus (15 balayages, 8 télescopes) ; à revoir avec d'autres envois.
Méthodes et garde-fous : methodes.py, le même fichier que dans la version diagnostic."""
import cv2
import numpy as np

import methodes as M

ORDRE = {'po': ('vote_partiel', 'chemin', 'vote'),
         'secondaire': ('vote', 'arcs', 'vote_partiel'),
         'primaire': ('vote', 'arcs', 'chemin')}


DECALAGE = 4, -3        # px, depart du second essai ; assez pour changer les lectures, essaye sur les 15 balayages


def accord(a, b):
    """Même cercle, au flou près."""
    return bool(a and b and abs(a[2] - b[2]) < .025 * max(a[2], b[2]) + 2 and np.hypot(a[0] - b[0], a[1] - b[1]) < 26)


class Recherche:
    """pile : images d'un balayage. Une méthode n'est calculée que si on en a besoin, et une seule fois."""

    def __init__(self, pile, stop=lambda: None, log=lambda *a: None, progression=lambda fait: None, decale=False):
        self.pile, self.stop, self.log, self.progression = pile, stop, log, progression
        self.centre, self.avis, self.proposes, self.doute = pile.depart(), {}, {}, False
        if decale:                              # second essai : les memes calculs, vus d'un autre depart
            self.centre = self.centre[0] + DECALAGE[0], self.centre[1] + DECALAGE[1]

    def methode(self, nom):
        if nom not in self.avis:
            vus = []
            for f in self.pile.focus:
                self.stop()
                try:
                    vus += M.METHODES[nom](self.pile, f, self.centre)
                except (ArithmeticError, ValueError, TypeError, LookupError, cv2.error) as exc:
                    self.log('Méthode', nom, 'focus', f, exc)
            self.avis[nom] = M.choisir_seule(self.pile, vus)
            self.progression(min(1., len(self.avis) / 4))
        return self.avis[nom]

    def bord(self, cible):
        """[x, y, rayon, focus] confirmé par deux méthodes, ou None."""
        vus = []
        for nom in ORDRE[cible]:
            b = self.methode(nom).get(cible)
            self.log('Bord', cible, nom, b)
            for avant in vus:
                if accord(avant, b):
                    return avant
            vus.append(b)
        self.proposes[cible] = next((b for b in vus if b), None)
        return None

    def nets(self):
        """{cible: focus} ou les methodes voient chaque bord net, meme sans se confirmer : l'image a montrer pour cliquer."""
        v = {c: [t[c][3] for t in self.avis.values() if t.get(c)] for c in ORDRE}
        return {c: int(np.median(f)) for c, f in v.items() if f}

    def trois(self, po=None):
        """{cible: bord ou None}. po : porte-oculaire montré à la main, gardé tel quel."""
        return self.garder({c: po if c == 'po' and po else self.bord(c) for c in ORDRE}, po)

    def completer(self, t, avant, po=None):
        """Second essai (utilisateur, 25/12) : seuls les bords manquants de t sont recherches. avant : la premiere Recherche."""
        t = {c: t[c] or self.bord(c) for c in ORDRE}
        self.proposes = {c: self.proposes.get(c) or avant.proposes.get(c) for c in ORDRE if not t[c]}
        return self.garder(t, po)

    def garder(self, t, po=None):
        """Garde-fous entre les trois bords : un bord incoherent est ecarte, jamais corrige."""
        p, s, o = t['primaire'], t['secondaire'], t['po']
        if p and o and p[2] > .9 * o[2]:
            self.log('Primaire aussi grand que le porte-oculaire : écarté', p, o)
            t['primaire'] = p = None
        if s and (o and s[2] > .93 * o[2] or p and s[2] < 1.01 * p[2]):
            self.log('Secondaire pas entre les deux autres bords : écarté', s, p, o)
            t['secondaire'] = None
        s = t['secondaire']
        if not po and o and o[3] and max((b[3] for b in (p, s) if b), default=0) >= o[3]:
            # Le plus proche, donc net au focus le plus haut (essai réel du 28/12 : 636 px au focus 255, vrai bord 674 px à 535).
            self.log('Porte-oculaire net plus bas que les miroirs : écarté', o, p, s)
            t['po'] = o = None
            self.proposes.pop('po', None)
        petit = p or self.proposes.get('primaire')
        if not po and s and o and petit and s[2] > M.SEPARATION * petit[2]:     # OCAL 2 sur un 150/600 : anneau exterieur pris pour le bord
            self.log('Secondaire trop grand pour ce primaire : c’est peut-être le porte-oculaire, à montrer', petit, s, o)
            self.proposes['po'], t['po'], t['secondaire'], self.doute = s, None, None, True
            o = None
        for c in [c for c, b in self.proposes.items() if not b or t[c] or c != 'po' and o and b[2] > .93 * o[2]]:
            del self.proposes[c]
        return t
