"""Inclinaison du primaire. Mesures du primaire en pixels, droite et haut positifs."""
import numpy as np


class Vis:
    def __init__(self, directions):
        # Le fichier historique utilise le bas positif.
        self.axes = {}
        for vis in 'ABC':
            x, y = directions[vis]
            self.actualiser(vis, np.array([x, -y], float))
        self.derniere = None
        self.solde = 0
        self.confirmees = set()

    def actualiser(self, vis, axe):
        norme = np.linalg.norm(axe)
        if not np.isfinite(norme) or norme < .01:
            raise ValueError('Direction de vis invalide')
        self.axes[vis] = axe / norme

    def projection(self, xy, vis):
        return float(self.axes[vis] @ xy)

    def choisir(self, xy, tol=1.):
        if max(map(abs, xy)) <= tol:
            return None
        candidats = []
        for vis in 'ABC':
            v = self.projection(xy, vis)
            sens = -1 if v > 0 else 1
            # A efficacite proche, preferer desserrer puis compenser sur une autre vis.
            score = abs(v)
            if (self.solde >= 0 and sens > 0) or (self.solde < 0 and sens < 0):
                score *= .78
            if vis == self.derniere:
                score *= .85
            candidats.append((score, vis, sens, v))
        score, vis, sens, v = max(candidats)
        if score < .4:
            raise ValueError('Axes des vis insuffisamment independants')
        return vis, sens, v

    def observer(self, vis, sens, avant, apres):
        delta = (np.asarray(apres) - avant) * sens
        distance = np.linalg.norm(delta)
        if distance < .8:
            return 'faible'
        axe = delta / distance
        alignement = self.projection(axe, vis)
        if alignement < .5:
            return 'incoherent'
        self.actualiser(vis, self.axes[vis] + axe)
        self.confirmees.add(vis)
        self.derniere = vis
        self.solde += sens
        return 'ok'

