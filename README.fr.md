# Collimation OCAL

*[English version](README.md)*

Un assistant gratuit pour collimater un télescope de Newton avec le collimateur électronique OCAL, sous Windows. Une version Ubuntu est à l'essai.
C'est toi qui tournes les vis. Le programme règle la mise au point et l'exposition, mesure l'image de l'OCAL en direct et affiche l'écart pour chaque vis.

**Version 0.1.0-beta.55 · bêta publique**

| Vue dans l'OCAL | Le programme |
|---|---|
| <img src="images/view.jpg" width="420" alt="Vue de l'OCAL avec les cercles vert, rouge et bleu"> | <img src="images/window.png" width="320" alt="Fenêtre du programme, prête"> |

## Ce qu'il fait

- Il trouve la mise au point du porte-oculaire, du secondaire et du primaire, et s'adapte à la lumière.
- Il contrôle le centrage sur le porte-oculaire à chaque lancement. X/Y ne change qu'avec ton accord.
- Il te guide pour le secondaire, le disque, la hauteur du secondaire, puis le primaire.
- Il apprend l'effet de chaque vis sur ton télescope (A B C, puis 1 2 3).
- Il lit le Center Code dans OcalQt sans jamais le modifier.
- Il montre deux tutoriels animés, préparation puis collimation (version directe et Android).
- Il dit en direct ce qu'il mesure, ce qu'il voit et ses doutes (version directe et Android).
- Il reprend tes réglages quand tu installes une nouvelle version dans un autre dossier.
- Il fonctionne en français et en anglais : bouton FR | EN en haut de la fenêtre.

## Télécharger

1. Clique sur **Code**, puis **Download ZIP**, en haut de cette page.
2. Décompresse tout dans un dossier accessible en écriture, et garde-le à cet endroit.
3. Double-clique sur **Installer Collimation.bat**. Internet est nécessaire pour télécharger les modules.

Il faut Windows 10 ou 11, Python 64 bits 3.11 ou plus récent (l'installateur propose de l'ajouter) et OcalQt, le logiciel de l'OCAL, installé séparément.

**Sans OcalQt, sous Windows, Linux ou Mac :** une version directe est à l'essai dans le dossier [direct](direct). Un réglage complet a été réussi sous Windows avec un OCAL 4.1 sur un Newton 356/1650. Elle n'a jamais été essayée sous Linux ni Mac. Lis [direct/LISEZ-MOI.txt](direct/LISEZ-MOI.txt).

**Sous Ubuntu :** même téléchargement. Dans le dossier, lance `bash installer-linux.sh`, puis `./lancer-collimation.sh`. OcalQt n'est pas nécessaire. Lis [LISEZ-MOI-UBUNTU.txt](LISEZ-MOI-UBUNTU.txt) : elle a seulement tourné avec une caméra simulée, jamais avec un vrai OCAL.

**Sur téléphone Android :** installe [l'application 0.9.40](android/Collimation-OCAL-Android-0.9.40.apk) (bouton de téléchargement à droite de la page). Il faut Android 10 ou plus récent et un câble USB qui transmet les données. Cette version est à l'essai : elle a tourné en simulation, et la précédente a été essayée sur un seul téléphone. Lis [android/README.md](android/README.md).

Lis [LISEZ-MOI.txt](LISEZ-MOI.txt) avant le premier essai.

## À savoir

- Seul l'OCAL 4.1 sur un Newton 356/1650 a été essayé au télescope. Les tailles de 130 à 400 mm et les rapports f/4 à f/8 ont seulement été simulés.
- Si un contour te paraît faux, ne tourne aucune vis.
- Ne vise jamais le Soleil.
- Contrôle toujours le résultat final sur une étoile.

## Retours

Dans le programme, clique sur **i**, puis **Signaler un problème** : le rapport part directement si tu es en ligne. Il contient ton modèle d'OCAL, ton télescope, les mesures et l'endroit de l'erreur, sans nom ni adresse. La version PC directe te montre jusqu'à trois images de l'OCAL : elles ne partent que si tu choisis « Envoyer avec les images ». Ce rapport ne part que sur ce clic. Tu peux aussi ouvrir une [« issue »](../../issues) en disant quelle étape a posé problème. N'envoie ni le dossier `donnees` ni le journal brut.

Tu peux aussi participer aux **bilans automatiques** : une contribution volontaire à l'amélioration du programme, activée si tu l'acceptes. Au premier lancement, une question te le propose, et tu changes d'avis quand tu veux dans la page **i** ; dans la version directe, la case est déjà cochée et tu peux la décocher. Rien ne part avant ta réponse. Si tu acceptes, un bilan part à la fin de chaque séance, réussie ou non, car les échecs comme les réussites nous sont utiles : version, système, modèle d'OCAL, F et D, durée des étapes, recherches des bords, lumière, écarts, alertes « même bord », résultat du test de rotation, raison si l'OCAL n'est pas vu, boutons utilisés et résultat. Dans la version directe, si un bord est mal lu, si la mesure saute ou si tu dois montrer un bord, les images de l'OCAL concernées partent avec le bilan, après la fermeture : on y voit l'intérieur du télescope, avec ses reflets. Jamais de nom ni d'adresse, et jamais d'image dans les autres versions. Sans Internet, il est abandonné. Il arrive dans un formulaire Google et ne porte aucun nom : un bilan déjà envoyé ne peut donc pas être retrouvé pour être effacé.

Projet indépendant, sans lien avec le fabricant de l'OCAL.

Gratuit pour tout usage non commercial, sous [licence PolyForm Noncommercial 1.0.0](LICENSE). La vente et tout usage commercial demandent l'accord de l'auteur : ouvre une [« issue »](../../issues). Les versions publiées jusqu'au 25 décembre 2026 (commit f8f2173) restent sous licence MIT.
