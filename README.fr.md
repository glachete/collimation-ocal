# Collimation OCAL

*[English version](README.md)*

Un assistant gratuit pour collimater un télescope de Newton avec le collimateur électronique OCAL, sous Windows.
C'est toi qui tournes les vis. Le programme règle la mise au point et l'exposition, mesure l'image de l'OCAL en direct et affiche l'écart pour chaque vis.

**Version 0.1.0-beta.10 · bêta publique**

| Vue dans l'OCAL | Le programme |
|---|---|
| <img src="images/view.jpg" width="420" alt="Vue de l'OCAL avec les cercles vert, rouge et bleu"> | <img src="images/window.png" width="320" alt="Fenêtre du programme, prête"> |

## Ce qu'il fait

- Il trouve la mise au point du porte-oculaire, du secondaire et du primaire, et s'adapte à la lumière.
- Il contrôle le centrage sur le porte-oculaire à chaque lancement. X/Y ne change qu'avec ton accord.
- Il te guide pour le secondaire, le disque, la hauteur du secondaire, puis le primaire.
- Il apprend l'effet de chaque vis sur ton télescope (A B C, puis 1 2 3).
- Il lit le Center Code dans OcalQt sans jamais le modifier.
- Il fonctionne en français et en anglais : bouton FR | EN en haut de la fenêtre.

## Télécharger

1. Clique sur **Code**, puis **Download ZIP**, en haut de cette page.
2. Décompresse tout dans un dossier accessible en écriture, et garde-le à cet endroit.
3. Double-clique sur **Installer Collimation.bat**. Internet est nécessaire pour télécharger les modules.

Il faut Windows 10 ou 11, Python 64 bits 3.11 ou plus récent (l'installateur propose de l'ajouter) et OcalQt, le logiciel de l'OCAL, installé séparément.

Lis [LISEZ-MOI.txt](LISEZ-MOI.txt) avant le premier essai.

## À savoir

- Seul l'OCAL 4.1 sur un Newton 356/1650 a été essayé au télescope. Les tailles de 130 à 400 mm et les rapports f/4 à f/8 ont seulement été simulés.
- Si un contour te paraît faux, ne tourne aucune vis.
- Ne vise jamais le Soleil.
- Contrôle toujours le résultat final sur une étoile.

## Retours

Ouvre une [« issue »](../../issues) avec ton télescope, ton modèle d'OCAL et l'étape qui a posé problème. Tu peux joindre `Diagnostic-OCAL.json`, fabriqué par **Exporter le diagnostic.bat** ; relis-le avant. N'envoie ni le dossier `donnees` ni le journal brut.

Projet indépendant, sans lien avec le fabricant de l'OCAL.

Publié sous [licence MIT](LICENSE).
