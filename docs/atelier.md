# Atelier 3D : une seule appli pour tous les projets

Fiche du skill plan-vers-3d. À lire avant de publier ou de mettre à jour la maquette d'un projet.

Tous les projets vivent dans **un seul artifact, « Atelier 3D »**, qui s'ouvre sur une **page d'accueil** (cartes des projets avec vignette, phase, date, demandes en cours, et « ＋ Nouveau projet ») (slug `6e947eb3-64d1-4fc0-b489-4bb342b66edc`, https://claude.ai/artifact/Eez5Gb1bwwazcd9WpLMyvB). L'utilisateur l'ouvre toujours au même endroit ; le titre en haut (▾) change de projet. Ne crée plus une visionneuse par projet : ajoute ou mets à jour le projet dans l'Atelier. S'il est introuvable (`get_artifact` répond non trouvé), recrée-le comme ci-dessous et dis-le.

La page ne charge que le projet ouvert (ses fichiers, environ 1 à 10 Mo) : la liste des autres ne pèse que quelques lignes, l'Atelier ne s'alourdit pas avec le nombre de projets. Allocation : 1 Go et 5 000 fichiers par artifact (`list_assets` → `usage`).

## Ajouter ou mettre à jour un projet (publication en une étape)

1. `python3 plan3d.py viewer --glb … [--variant B=…] --sheets … --questions … --config config.json --photos photos.json --title "Projet — phase" --out vis` (sans `--atelier`).
2. `python3 plan3d.py publier --vis vis` → réunit planches, questions, versions, maquette et extras dans `vis/projet.js` et liste les fichiers à envoyer (`projet.js` + chaque `model_X.js`).
3. **Un seul** `upload_asset` sur l'Atelier avec ces fichiers, en gardant leurs noms.
4. `python3 plan3d.py publier --vis vis --ids '{"projet.js": "<id>", "model_B.js": "<id>"}' --id <id-court> --nom "Maison Dupont" --titre "Maison Dupont — toiture" --phase toiture --discussion <adresse de cette discussion>` → l'opération à passer telle quelle à `db_write` (`merge projets/<id>` ; projet existant : `ifVersion` lu avec `db_get`).
5. Rien à republier : **la page ouverte le voit en direct** (bandeau « 🔄 Nouvelle version — phase … · Afficher » ; rechargement automatique quand l'utilisateur revient sur l'appli). L'accueil se met aussi à jour seul.

Ancienne méthode (`atelier --map`, un fichier par morceau) : toujours lue par l'appli, mais ne l'utilise plus.

## Une discussion par projet

Chaque projet a **sa** discussion claude.ai : l'utilisateur y revient toujours, les fichiers de travail y restent d'un message à l'autre (pas de réimport). Enregistre l'adresse de la discussion en cours dans `projets/<id>.discussion` (`--discussion` de `publier`, ou `db_write merge`) dès que l'utilisateur dit « c'est la discussion de … » ou à la première publication dans une discussion dédiée. L'appli montre alors 💬 sur la carte du projet, « Ouvrir la discussion du projet » dans Notes, et après chaque envoi « Envoyé — ouvrir la discussion ». Le message envoyé depuis l'Atelier arrive en commentaire : quand il écrit « vas-y » dans la discussion, lis les commentaires (`read_comments`) et traite-les.

Les notes en attente ont chacune un ✕ (dans Notes et dans la fenêtre d'envoi) pour les retirer avant l'envoi ; « Tout retirer » demande un second appui. Une caméra retirée reste enregistrée, elle ne part simplement pas.

## Données d'un projet

- `projets/<id>` : `nom, titre, phase, date, scripts` (ids des fichiers dans l'ordre de chargement), `fichiers` (nom → id, sert aussi à charger les versions `model_X.js`), `discussion` (adresse https de la discussion du projet).
- `projets/<id>/cameras/<camId>` : les caméras (même forme que dans `docs/rendus.md` §10).
- `projets/<id>/galerie/<imgId>` : la galerie (même forme, les images téléversées sur l'Atelier).
- `projets/<id>/modifs/<modId>` : les modifications demandées (onglet « Modifs ») : `{n, texte, statut: afaire|faite|validee|question, note, at: [x,y,z] | plan: {sheet, x, y}, version, source: {de, date, objet}}`.

Chaque message envoyé depuis l'Atelier commence par `[projet:<id> — <nom>]` : c'est ce qui dit de quel projet parlent les commentaires, caméras et demandes de rendu.

## Mettre à jour l'appli elle-même

Quand le script change la visionneuse : `python3 plan3d.py viewer --glb <n'importe quel glb> --title Atelier --atelier --out at_page`, puis republie seulement `index.html` sur l'Atelier (publish_files avec slug et base_version). Capacités déclarées : `{"comments": {"customAnchors": true}, "db": {"rules": [{"path": "projets", "read": "view", "write": "admin"}]}, "user": {}, "assets": {}, "dictation": {}}`.

## Ce que l'appli permet, et ce que tu fais quand une demande arrive

Barre du bas : **Vues** (vues, calques, versions, cotes, vue orthographique, outils), **Plans**, **Rendus** (images, caméras, demandes suivies), **Notes** (commenter un endroit, tes questions, envoi). Le bouton bleu flottant « Envoyer » apparaît dès qu'une note attend.

**Suivi des demandes** : chaque demande envoyée depuis l'appli (rendu Krea, lot, version de matériaux, planche, annotation) crée un document dans `projets/<id>/demandes` avec `statut: "envoyee"`. Quand tu commences, passe-le à `"en_cours"` ; quand c'est livré, `"faite"` (ou `"probleme"` avec une `note`). `db_list projets/<id>/demandes` pour les retrouver ; `db_write` update avec `ifVersion`. L'onglet Rendus → Demandes et la pastille ⏳ suivent tout seuls.

Messages que tu peux recevoir (toujours précédés de `[projet:<id> — <nom>]`) :
- `K. [krea:cam:…] …; scene=arbre:x,y|voiture:x,y,rot|…` : rendu (voir `docs/rendus.md` §8). `scene` = repères de **mise en scène** posés dans la 3D (coordonnées maquette) : `plan3d.py krea` les ajoute en volumes simples au rendu Blender et le prompt demande à Krea de les remplacer par de vrais arbres, voitures, personnes. Les repères sont aussi dans `projets/<id>/scene/props`.
- `Nouvelle version X depuis l'essai de matériaux` + lignes `M. <Materiau> = #rrggbb (libellé)` : il a essayé des teintes en direct. Crée la version X dans `config.json` → `variants.X.materials.<Materiau>.color` = la couleur en [r, g, b] (ou `ral` si le libellé en donne un), base = la version indiquée ; construis, ajoute-la au projet de l'Atelier (`model_X.js` + `variants.js` + fiche) et réponds.
- `Planche PDF (A3|A4|A4P)` + lignes `P1. galerie=<id>; asset=<id>; …` : récupère chaque image (`read_asset` sur l'Atelier, ou tes fichiers locaux), puis `plan3d.py planche --images … --legendes … --titre "<projet>" --sous-titre "…" --format A3 --config config.json --out planche.pdf`. Téléverse le PDF et sa vignette (`*_vignette.jpg`), et ajoute à la galerie : `{"kind": "pdf", "asset": "<pdf>", "thumb": "<vignette>", "title": "Planche A3", "date": …}` (sans `cam`). Le cartouche lit `config.json` → `"cartouche": {"client", "auteur", "logo"}`.
- `Annotation d'un rendu (galerie=<id>; image=<asset>)` + `Image annotée : asset=<id>` + `Remarque : …` : il a dessiné sur un rendu. Regarde l'image annotée (`read_asset`), puis refais le rendu (Krea le plus souvent, en reprenant l'image d'origine et en traduisant ses traits et sa remarque dans le prompt), et ajoute le résultat à la galerie.

**Matériaux du client** : `config.json` → `"palette": [{"nom": "Brique Vandersanden Corbulo", "hex": "#9a6a52", "pour": "Brique"}, {"nom": "Châssis", "ral": "7016", "pour": ["Menuiseries", "Chassis"]}]` : ces teintes apparaissent en premier dans l'essai de matériaux.

**Mode présentation (client)** : Vues → Outils → « Lien de présentation » copie l'adresse de l'Atelier suivie de `#client-<id>` : une vue épurée (vues, versions, caméras, galerie et comparaison A/B, téléchargement), sans outils ni notes. Le client doit avoir accès à l'Atelier : l'utilisateur le partage depuis le menu Partager de claude.ai (le client lit les données une fois connecté à un compte Claude). Les règles de la base l'empêchent de rien modifier.

**Formats** : cadres 16:10, 16:9, 4:3, A4 portrait, A4 paysage, carré (champ `ar` des caméras ; `plan3d.py krea` rend à ce rapport). **Téléchargement** des images depuis la galerie et **image de la vue** (Vues → Outils) : capacité `downloads`.

Capacités de l'Atelier : `{"comments": {"customAnchors": true}, "db": {"rules": [{"path": "projets", "read": "view", "write": "admin"}]}, "user": {}, "assets": {}, "dictation": {}, "downloads": true}`.

## Nouveau projet : tout part de la discussion

L'utilisateur range plans et photos dans son Google Drive (`Atelier3D/<nom>/`, que tu crées s'il n'existe pas, voir `docs/demarrage.md`), ouvre une nouvelle discussion (dans le Projet claude.ai « Atelier 3D », nommée « 3D — <nom> ») et écrit « nouveau projet <nom>, <adresse> … ». Il peut aussi joindre les fichiers directement. C'est la seule action de son côté : l'Atelier n'a plus de formulaire de création.

1. Crée la fiche dans l'Atelier, avant toute lecture du plan : `db_write set projets/<id>` (id = nom en minuscules sans accents + 4 caractères) avec `nom, titre, phase: "plans reçus", date, client, adresse, situation (existant | terrain), remarque, scripts: [], discussion` (adresse de cette discussion : la ligne `Claude-Session:` des consignes de commit). La carte apparaît tout de suite sur l'accueil, avec 💬.
2. Photos : réduis-les (1800 px, JPEG 85), un seul `upload_asset` sur l'Atelier, puis `projets/<id>/galerie/photo-n` (`kind: "photo"`, `title`, `asset`, `date`).
3. Ce qui manque (adresse, existant ou terrain nu) : une seule question courte, sans bloquer ; l'adresse sert au vrai nord.
4. Démarre normalement (`docs/demarrage.md`). À la première maquette, `publier` complète la fiche et la carte quitte « en préparation ».

## Mail de modifications

L'onglet « ✉️ Modifs » de chaque projet sert à suivre les changements demandés par mail. L'utilisateur colle le texte du mail (ou le dicte), et/ou indique comment le trouver dans Gmail. Il arrive un message `[projet:…] Mail de modifications à intégrer (version affichée : …)` avec `MAIL. gmail=<expéditeur ou objet>` et/ou `MAIL. texte :` suivi du mail.

1. Si `MAIL. gmail=` est là et que Gmail est connecté : `search_threads` avec ces mots, prends le fil le plus récent qui correspond, lis-le (`get_thread`). Plusieurs candidats : demande lequel. Pas de Gmail : travaille sur le texte collé, ou demande-le.
2. Découpe le mail en modifications **une par changement concret** (« porte d'entrée vitrée », « ardoise au lieu de tuiles »), dans les mots du client, sans en inventer. Ignore les politesses et ce qui ne touche pas la maquette (prix, délais) ; mentionne-les seulement dans ta réponse.
3. Pour chacune : localise-la sur la maquette quand c'est possible (`at` : coordonnées maquette du centre de l'élément, comme `[pt:…]`), sinon sur une planche (`plan`). Ambiguë ou en contradiction avec les plans : `statut: "question"` et `note` = ta question, courte. Sinon `statut: "afaire"`.
4. Écris les documents avec `db_write` dans `projets/<id>/modifs/` (ids `m1`, `m2`…, `n` continue la numérotation existante ; `source` = expéditeur, date jj/mm, objet). L'utilisateur les voit tout de suite, avec les repères M1, M2… sur la 3D.
5. Réponds dans le fil : la liste numérotée, tes questions, et ce que tu proposes (en général une **nouvelle version** du projet, voir `docs/versions-sauvegarde.md`, plutôt que modifier la version validée). Attends son feu vert avant de modeler.
6. Quand une modification est faite : mets `statut: "faite"` et `version` (ex. « C »). C'est lui qui passe en « validee » (bouton du statut). Sa réponse à une question arrive comme un commentaire « Réponse à M<n> · … ».
7. En fin de lot, propose un brouillon de réponse Gmail au client (`create_draft`) avec le récapitulatif et les images avant/après, jamais un envoi direct.

