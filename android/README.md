# Collimation OCAL · Android 0.9.41 · bêta

[English below](#english)

## Français

Au démarrage, si une version plus récente est en ligne, « Télécharger » ouvre le ZIP partagé et « Plus tard » masque le bandeau pour la séance. Hors connexion, la collimation reste disponible.

Android 10 ou plus récent, processeur ARM, USB hôte et câble de données. Interface en français et en anglais (bouton FR | EN). La 0.9.16 a été essayée sur un Pixel 8 avec un OCAL 4.1 et un Newton 356/1650, jusqu’à la rotation du secondaire. La 0.9.41 reste à valider sur téléphone.

Nouveau, comme sur PC :

- Secondaire dans la tolérance : le bouton s’appelle « Continuer » et passe directement à la suite.
- Mesure qui saute d’un bord à son voisin sans rien toucher : corrigé, même quand le secondaire coupe le reflet du primaire.
- Porte-oculaire : si l’application a d’abord pris un miroir pour lui, elle reconnaît le bord plus grand autour et se corrige.
- Netteté : toute la plage de la caméra est cherchée pour les trois bords, porte-oculaire très proche compris.
- Primaire à montrer à la main : la netteté est faite avant de te demander les points.
- Contrôle final annoncé comme automatique, en deux temps : l’image peut s’assombrir, il n’y a rien à faire. La hauteur du secondaire est toujours donnée à la fin.
- Trois lignes en direct pendant la séance : ce que l’application mesure, ce qu’elle voit et ses doutes, en orange.
- Porte-oculaire : toutes les mises au point sont comparées avant de choisir. Le cercle trouvé t’est montré une fois par télescope : **C’est bon** s’il suit le bord, sinon touche quatre points.
- Deux tutoriels animés, **Préparation** puis **Collimation**, au premier lancement et dans la page « i » : le tube à gauche, l’écran du programme à droite, dans l’ordre du manuel OCAL. Plein écran, téléphone à l’horizontale. **Suivant**, **Précédent**, ou touche un bord de l’image. Pas encore essayés sur un vrai téléphone.
- Test de rotation : si le bord n’est plus lisible après un quart de tour, l’application refait la netteté et la lumière avant de refuser la mesure.
- Caméra débranchée ou OCAL qui a bougé : la séance recommence toute seule, avec la raison à l’écran.
- Un arrêt imprévu dit la cause si elle est connue, quoi essayer avant **Relancer**, et rappelle **Signaler un problème**.
- Même bord lu pour le secondaire et le primaire, trouvé seul ou montré : l’application le dit avant de toucher aux vis et montre une image de chacun ; touche la petite pour l’agrandir. Tu montres de nouveau les deux bords, ou tu valides quand même. Dans les deux cas, ton télescope est mesuré de nouveau au prochain lancement.
- Le bord du secondaire est lu à la limite du miroir, juste avant le biseau, comme sur PC, et n’est plus confondu avec le primaire quand il fait sombre. Au premier lancement, le repère de hauteur est repris.
- Trop peu de lumière pour voir le reflet de l’OCAL ? L’application monte d’abord la lumière elle-même, puis demande d’éclairer devant le tube si ça ne suffit pas. Avant, la nuit, elle la baissait à tort.
- Réglage du primaire : le réticule se place et se valide seul sur l’araignée. Trop décalé, l’application contrôle le centre, puis dit si le tube est sans doute en cause ; tu peux valider quand même. Un bouton « Test rotation » est disponible à « Prêt ». L’écart du reflet ne saute plus quand rien ne bouge, et la fin résume les étapes passées sans validation.
- Réglage du primaire : la lumière n’est réglée de nouveau que si elle change vraiment, et une image trop sombre ou trop claire n’est plus mesurée.
- Un réglage du secondaire trop difficile ? « Passer ce réglage » le laisse tel quel et passe au suivant. Déconseillé : l’écart restant est rappelé à la fin.
- Secondaire : une case par geste, dans l’ordre du manuel OCAL : B, C, rotation, A, hauteur. Les autres cases donnent déjà leur sens, en gris.
- La hauteur du secondaire dit s’il doit monter ou descendre, dans le résumé de fin aussi. Elle vient en dernier, et tu choisis de la corriger ou de continuer.
- Le geste demandé ne saute plus d’une vis à l’autre. Au secondaire, l’ordre est celui du manuel OCAL : B et C, puis la rotation, puis A. Si la mesure hésite, l’application le dit.
- Un primaire parti loin est retrouvé et suivi, même coupé par le bord du secondaire.
- Le rapport montre le bord qui échoue et de combien sa lecture bouge.
- Au test des vis du secondaire, appelle A la vis côté porte-oculaire (manuel p. 16) ; B et C sont les deux autres, dans l’ordre que tu veux. Au primaire, 1, 2 et 3 sont libres. Garde ces noms pour le réglage.
- Plusieurs télescopes ou plusieurs OCAL ? **Ajouter un télescope** et **Ajouter un OCAL**, avec un nom, puis choisis-les dans la liste. Rien n’est à réapprendre.
- Un bord mal montré à la main ? **Remontrer** permet de le refaire pendant le réglage.
- Chaque bord est cherché par trois méthodes. Deux d’accord : il est retenu. Une seule le voit : son cercle s’affiche, tu touches **C’est bon** ou tu le refais. Aucune : tu montres le bord.
- Un cercle que tu montres est gardé comme point de départ : seule une vraie mesure le confirme.
- Bord difficile à voir ? Une note te propose une feuille blanche, au secondaire et au porte-oculaire. Le secondaire est aussi mieux reconnu.
- Un bord n’est pas trouvé ? Un second essai se lance seul, avec de nouvelles images, avant de te demander quoi que ce soit.
- Pointage plus fin : garde le doigt posé et glisse, le point avance lentement. Un point déjà posé se reprend en le touchant. Rien n’est retenu avant **C’est bon**. **Autre netteté** change la mise au point.
- Le porte-oculaire peut être montré à la main, et l’anneau de l’OCAL n’est plus pris pour lui.
- Une alerte, sans blocage, si le primaire mesuré ne va pas avec D et F (OCAL 4).
- La première fois, le programme mesure de nouveau ton télescope.

1. Extrais le ZIP. Sur le téléphone, ouvre l’APK du dossier Android et autorise l’installation pour cette source seulement si tu lui fais confiance. Ferme l’application OCAL officielle.
2. Branche l’OCAL, autorise l’accès USB. Attends la fin des contrôles et des trois mises au point (porte-oculaire, secondaire, primaire).
3. Pour le premier essai, laisse les vis immobiles. Oriente la branche du porte-oculaire en haut de l’image, primaire découvert, face à un fond clair uniforme.
4. Suis les étapes dans l’ordre affiché. À chaque étape, vérifie à l’œil : bord du porte-oculaire, secondaire (vert), primaire (rouge), hauteur du secondaire, puis reflet de l’OCAL (bleu) et réticule sur l’araignée.
5. Si le bord n’est pas trouvé, touche le haut, le bas, la gauche et la droite du bord, en évitant les attaches, puis **C’est bon**. La recherche reprend seule.
6. **Test A B C** et **Test 1 2 3** apprennent le sens des vis une fois pour ce télescope. Au secondaire, deux petits gestes suffisent : desserre un peu B et serre C d’autant, puis desserre un peu B et C et serre A d’autant. Le miroir reste tenu, sans contrainte. Tu peux utiliser **Contrôler les bords sans réglage** pour vérifier un tube déjà collimaté, sans aucun geste.
7. Pour signaler un problème, touche **Signaler un problème** et attends la confirmation. Le diagnostic n’est envoyé qu’à ce moment-là, et tu choisis d’y joindre ou non les images de l’OCAL. Touche **Stop** avant de débrancher.
8. **Bilans automatiques** : contribution volontaire à l’amélioration du programme, désactivée par défaut. La question est posée au premier lancement, et tu changes d’avis quand tu veux dans l’aide. Si tu dis oui, un bilan part à la fin de chaque séance, réussie ou non : version, système, modèle d’OCAL, F et D, durée des étapes, recherches des bords, lumière, écarts, alertes « même bord », résultat du test de rotation, raison si l’OCAL n’est pas vu, boutons utilisés et résultat. Jamais d’image, de nom ni d’adresse. Sans Internet, il est abandonné. Un bilan envoyé ne porte aucun nom et ne peut donc pas être retrouvé pour être effacé.

## English

At startup, if a newer version is online, Download opens the shared ZIP. Later hides the banner for this session. Collimation works offline.

Android 10 or newer, ARM processor, USB host and a data cable. French and English interface (FR | EN button). Version 0.9.16 was tried on a Pixel 8 with an OCAL 4.1 and a 356/1650 Newtonian, up to the secondary rotation. Version 0.9.41 still needs testing on a phone.

New, same as on PC:

- Secondary within tolerance: the button reads “Continue” and goes straight to the next step.
- Measurement jumping between two neighbouring edges with nothing touched: fixed, even when the secondary cuts the primary reflection.
- Focuser: if the app first mistook a mirror for it, it now recognises the larger edge around it and corrects itself.
- Sharpness: the whole focus range of the camera is searched for all three edges, including a very close focuser.
- Showing the primary by hand: the image is focused before you are asked for the points.
- The final check is announced as automatic, in two parts: the image may get darker, there is nothing to do. The secondary height is always given at the end.
- Three live lines during the session: what the app measures, what it sees and its doubts, in orange.
- Focuser: all focus positions are compared before choosing. The circle found is shown to you once per telescope: confirm it if it follows the edge, otherwise touch four points.
- Two animated tutorials, **Preparation** then **Collimation**, at first launch and on the “i” page: the tube on the left, the program screen on the right, in the order of the OCAL manual. Full screen, phone held sideways. **Next**, **Previous**, or tap one side of the image. Not yet tried on a real phone.
- Rotation test: if the edge becomes unreadable after a quarter turn, the app readjusts focus and light before rejecting the measurement.
- Camera unplugged or OCAL moved: the session restarts by itself, with the reason on screen.
- An unexpected stop gives the cause when it is known, what to try before **Restart**, and reminds you of **Report a problem**.
- Same edge read for the secondary and the primary, found alone or shown by you: the app tells you before any screw is touched and shows a picture of each; tap the small one to enlarge it. You show both edges again, or accept anyway. Either way, your telescope is measured again at the next start.
- The secondary edge is read at the limit of the mirror, just before the bevel, as on PC, and is no longer mistaken for the primary in low light. At the first start, the height reference is taken again.
- Too little light to see the OCAL reflection? The app first raises the light itself, then asks for a light in front of the tube if that is not enough. Before, at night, it wrongly lowered it.
- Primary adjustment: the reticle aligns itself with the spider and validates itself. If it is too far off, the app checks the center, then says if the tube is probably the cause; you can accept it anyway. A “Rotation test” button is available at “Ready”. The reflection offset is steady when nothing moves, and the end message lists steps passed without validation.
- Primary adjustment: the light is only set again if it really changes, and an image that is too dark or too bright is no longer measured.
- A secondary setting is too hard? “Skip this setting” leaves it as it is and moves on. Not recommended: the remaining offset is shown at the end.
- Secondary: one box per movement, in the OCAL manual order: B, C, rotation, A, height. The other boxes already show their direction, in grey.
- The secondary height says whether to raise or lower it, in the final summary too. It comes last, and you choose to correct it or continue.
- The requested movement no longer jumps between screws. The secondary follows the OCAL manual order: B and C, then the rotation, then A. If the measurement keeps changing, the app says so.
- A primary that moved far away is found and followed, even when cut by the secondary edge.
- The report shows the edge that fails and how much its reading moves.
- In the secondary screw test, call A the screw on the focuser side (manual p. 16); B and C are the other two, in any order. On the primary, 1, 2 and 3 are free. Keep those names for the adjustment.
- Several telescopes or several OCALs? **Add a telescope** and **Add an OCAL**, each with a name, then pick them from the list. Nothing to learn again.
- Showed an edge badly by hand? **Show again** lets you redo it during the adjustment.
- Each edge is searched by three methods. Two agree: it is kept. Only one sees it: its circle is shown, tap **Looks right** or redo it. None: you show the edge.
- A circle you show is kept as a starting point: only a real measurement confirms it.
- Edge hard to see? A note suggests a sheet of white paper, for the secondary and the focuser. The secondary is also recognised better.
- An edge is not found? A second try runs on its own, with new images, before asking you anything.
- Finer pointing: keep your finger down and slide, the point moves slowly. Touch a point to pick it up again. Nothing is kept before **Looks right**. **Other focus** changes the focus.
- The focuser can be shown by hand, and the OCAL’s own ring is no longer mistaken for it.
- A warning, never a block, if the measured primary does not match D and F (OCAL 4).
- The first time, the app measures your telescope again.

1. Extract the ZIP and open the APK in the Android folder on your phone. Allow installation from this source only if you trust it. Close the official OCAL app.
2. Connect the OCAL and grant USB access. Wait for the checks and the three focus measurements (focuser, secondary, primary).
3. For the first try, leave the screws alone. Orient the focuser vane at the top of the image, primary uncovered, facing an even bright background.
4. Follow the steps in the order shown. At each step check by eye: focuser rim, secondary (green), primary (red), secondary height, then the OCAL reflection (blue) and the crosshair on the spider.
5. If the edge is not found, touch the top, bottom, left and right of the edge, avoiding clips, then **Looks right**. Detection resumes on its own.
6. **Test A B C** and **Test 1 2 3** learn the screw directions once for this telescope. For the secondary, two small movements are enough: loosen B slightly and tighten C by the same amount, then loosen B and C slightly and tighten A by the same amount. The mirror stays held, without strain. **Check edges only** measures an already collimated tube without any movement.
7. To report a problem, tap **Report a problem** and wait for confirmation. The diagnostic is sent only at that moment, and you choose whether to attach the OCAL pictures. Tap **Stop** before unplugging.
8. **Automatic reports**: a voluntary contribution to improving the program, off by default. The question is asked at first launch, and you can change your mind at any time in the help page. If you say yes, a report is sent at the end of each session, successful or not: version, system, OCAL model, F and D, time per step, edge searches, light, offsets, “same edge” alerts, rotation test result, reason if the OCAL is not seen, buttons used and result. Never pictures, names or addresses. Without Internet it is discarded. A sent report carries no name, so it cannot be found and deleted.
