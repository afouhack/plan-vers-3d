# Livrer, rendus Blender et rendus Krea

Fiche du skill plan-vers-3d. À lire pour la livraison, pour un rendu et pour toute demande de rendu Krea venue de la visionneuse.

## 7. Livrer

Envoie avec SendUserFile :
- le **FBX**, format conseillé pour Lumion, avec textures incluses, Y haut, mètres ;
- le DAE, le GLB, l'OBJ zippé avec son .mtl et `textures/`, le .blend s'il a été produit ;
- les rendus.

Maillage : `blender` nettoie la topologie avant d'exporter le FBX et le .blend. Les triangles d'un même plan sont fusionnés en quads et en faces planes : un pan de mur devient une seule face autour de ses baies, et le maillage reste facile à retravailler dans Blender. Sur une maison avec abords, on passe de 26 700 triangles à 8 300 faces, dont 91 % de quads. Les UV, les matériaux et les arêtes vives sont conservés. Le GLB et la visionneuse restent triangulés, le format l'impose. `--tris` garde le maillage brut.

Compte rendu court : ce qui a été modélisé, les hypothèses de hauteurs, de matériaux et de voisins, ce qui reste approximatif. Ne publie ni n'exporte rien ailleurs (GitHub, etc.) sans que l'utilisateur ait validé la version.

Conseils Lumion, en une ou deux lignes : importer le FBX, réaffecter les matériaux par nom (les briques avec leurs textures), remplacer arbres, haies et pelouse par la végétation de Lumion.

## 7 bis. Rendu soigné gratuit (Blender Cycles)

**Les points de vue sont choisis par l'utilisateur, jamais par toi.** Dans la visionneuse, menu Vues → « Caméras de rendu » :
- La **vue affichée devient la caméra**. Il touche « ＋ » dans le bandeau du haut et cadre normalement (tourner, zoomer, déplacer) dans le rectangle 16:10. Il règle la focale (14–85 mm), et peut appuyer sur « Hauteur d'yeux » pour passer à 1,60 m en horizontale. Il nomme la vue et appuie sur « Enregistrer ».
- « ＋ » repart toujours de la vue affichée : même position, et même focale que la caméra en cours (depuis la vue libre, la focale de la dernière caméra, sinon 28 mm). Pour une variante d'une vue, il suffit d'ouvrir la caméra, de toucher « ＋ » et d'ajuster.
- Le **bandeau du haut** liste les caméras (« 📷 Rue », « 📷 Jardin »). Un toucher y ramène, avec la focale et le cadre ; « Mettre à jour » remplace par la vue actuelle, « Supprimer », « Vue libre ». Un point • marque les caméras pas encore envoyées.
- Les caméras sont gardées dans la page et partent avec le bouton Envoyer (lignes `C1. [cam:…]`), sans être effacées après l'envoi.

Les caméras partent avec les commentaires sous la forme `[cam:x,y,z>tx,ty,tz|28mm]`. Passe `--cameras cameras_rendu.json` à `viewer` pour qu'elles restent d'une publication à l'autre. `plan3d.py cams "<texte du commentaire>" --out cameras_rendu.json` les convertit, puis `--beauty cameras_rendu.json`. Sans caméra posée, propose une vue par défaut et montre-la avant de calculer en grand.

**Moteur.** Cycles par défaut : ici, sans carte graphique, il est plus rapide qu'Eevee (11 s contre 35 s en 800 × 500), qui doit tourner en OpenGL logiciel. Sur le PC de l'utilisateur, avec une carte graphique, Eevee (`--engine eevee`, ou dans le .blend) rend presque instantanément, avec un résultat proche pour ce type de scène.

`blender --glb … --beauty 1 --render rendu.jpg --samples 64 --size 1600x1000` donne :
- un ciel et un soleil physiques, avec un soleil rasant de 3/4 qui fait ressortir la brique ;
- une caméra à 1,60 m, horizontale et décentrée, donc des verticales droites ;
- un étalonnage AgX, des vitrages sombres et réfléchissants, une pelouse procédurale si la phase abords n'existe pas.

Ici (2 cœurs CPU), ça prend environ 1 min 30 par image. Vrai soleil : `"geo": {…}` et `"sun_time": "2026-06-21T16:00"` dans le JSON de `--beauty` (voir le nord réel dans `docs/demarrage.md`). Sinon, pour régler le soleil à la main (`sun_azimuth` compté depuis +y en sens horaire, `sun_elevation`), l'exposition ou les caméras (`cameras` : [{name, pos, target, lens}]), passe un fichier JSON à `--beauty`. Limite : pas de bibliothèque de végétation ni de personnages. Pour ça, Lumion chez l'utilisateur ou Krea, et Krea seulement avec son accord, car il consomme des crédits.

## 8. Rendus Krea demandés depuis la visionneuse

L'utilisateur choisit tout dans la visionneuse : sur une caméra, « Rendu Krea » ouvre une fiche avec
- le **mode** : `batiment` (bâtiment seul : le rendu Blender devient une photo réaliste) ou `photo` (intégration dans une de ses photos : il cale d'abord la caméra en superposant la maquette à la photo, avec un fondu) ;
- l'**ambiance** : `soleil`, `doux`, `couchant`, `hiver`, `pluie`, `photo` (comme la photo) ;
- le **soleil** : la date et l'heure du curseur Vues → Soleil quand « Soleil réel » est actif, sinon la lumière de l'ambiance ;
- une **remarque** libre.

« Demander le rendu » m'envoie aussitôt une ligne, en commentaire sur la maquette :
`K. [krea:cam:x,y,z>tx,ty,tz|26mm] id=c17…; nom=Rue; mode=photo; photo=3:Photo terrain nu — rue; ambiance=couchant; soleil=2026-06-21T19:30; cadre=1.333` (+ `Remarque : …`).
**Rendus en lot** : Galerie → « 🎬 Demander des rendus » (ou Vues → Outils) : il coche des caméras et des versions, choisit « Blender seul » ou « Blender + Krea », une ambiance, et « dans la photo quand la caméra est calée ». Il arrive une ligne `K.` par caméra × version, avec `type=blender|krea` et `version=…` (une remarque commune en fin de message). Même traitement, ligne par ligne : `plan3d.py krea "<texte>" --config config.json --glb sortie/_phase_toit.glb --variant-glb B=sortie/version_B/_phase_toit.glb …` donne un dossier par caméra et version, la bonne maquette pour chaque version, le prompt seulement pour les lignes Krea, et les entrées `galerie` à remplir. Lance les rendus Blender un par un, envoie les Krea, mets tout dans la galerie, puis réponds une fois dans le fil.
Ce toucher **vaut accord pour les crédits** de cette image : pas besoin de redemander. Une seule image par demande ; une nouvelle génération (essai raté, variante) se redemande.

Traitement :
1. `python3 plan3d.py krea "<texte du commentaire>" --config config.json --glb sortie/<phase>.glb --out krea` → pour chaque demande : `beauty.json` (caméra, cadre, soleil réel ou d'ambiance, fond transparent en mode photo), la commande Blender, le prompt, et l'entrée `renders_entry` pour la visionneuse. Écris une fois par projet `"krea": {"elements": "…", "extra": "…"}` dans `config.json`, en anglais : `elements` décrit **chaque élément de gauche à droite**, tel que la base le montre (baies et leurs partitions, portes pleines ou vitrées, muret, boîtes aux lettres, voisins…), avec les éléments faciles à perdre en MAJUSCULES (vantail PLEIN, lucarne SANS fenêtre, vitrage CLAIR). Il peut être donné par caméra : `{"c17…": "…", "*": "…"}`. Les matériaux viennent des **fiches** (`docs/config.md`, « Fiches matériaux ») : le prompt reprend la teinte décrite et la couleur, jamais le nom commercial (Krea ne connaît pas les références), et la sortie liste dans `references` les échantillons à joindre en images 2, 3… Traduis la remarque en anglais dans le prompt.
2. Lance la commande Blender donnée telle quelle. Regarde l'image : cadrage, soleil, rien d'aberrant.

**Qualité express / finale.** `qualite=express` (défaut des lignes Krea, au choix pour « Blender seul » dans le lot) : Cycles 16 échantillons, 4 rebonds, échantillonnage adaptatif, débruitage, 1280 px de large. Krea repeint matériaux et lumière, donc la base n'a besoin que de la géométrie, du cadrage et des ombres. Mesuré sur le projet d'essai : 11 s au lieu de 84 s, image quasi identique. `qualite=finale` (défaut de « Blender seul ») garde 96 échantillons et 1600 px pour les images montrées telles quelles. Le mode est écrit dans beauty.json (`"qualite"`) et la commande Blender donnée porte déjà le bon `--samples`.
3. Mode photo : `plan3d.py krea --composite krea/<vue>/base_base.png --photo <photo d'origine> --out krea/<vue>/incrustation.jpg`. C'est l'incrustation qui part chez Krea.
4. Krea, modèle **Nano Banana 2** (`google/nano-banana-2`, environ 59 unités) en édition : avec le prompt strict, il est assez fidèle pour deux fois moins cher que Nano Banana Pro (111), à garder pour un cas où la fidélité ne suffit pas. Jamais Lite ni Kontext : ils déplacent ou inventent des éléments. Vérifie l'identifiant (`list_models`, `get_model_schema` pour les champs d'image) et le coût avec `preflight: true`. Images : la base en 1re, puis les échantillons de `references`. Rapport d'image = cadre. Téléversement : `get_upload_url` puis POST depuis l'espace de travail (ça marche) ; en cas de refus, SendUserFile + `upload_asset` pour qu'il dépose l'image. Puis `generate_image` (asynchrone).
5. Récupère l'image : le téléchargement depuis `app-uploads.krea.ai` est en général bloqué ici. Envoie le lien à l'utilisateur et demande-lui de renvoyer l'image dans le chat, dans `krea/<vue>/krea.jpg`.
5 bis. **Contrôle avant de la montrer** : lance la commande `controle` de la demande (`plan3d.py krea-check --krea … --base …_base.jpg --config config.json [--version …] --out …/controle`). Elle recale la base sur l'image Krea (Krea recadre : 1264 × 848 pour 1280 × 800), retrouve chaque matériau grâce aux aplats `…_base_masks.png` produits par la commande Blender, et compare sa couleur au soleil à sa fiche (échantillon × 1,25, RAL) ou, sans fiche, à la base (toits voisins, muret…). Elle sort `controle.json` et la planche `controle.jpg` (zones en écart entourées, pastilles attendu / mesuré). Regarde aussi la planche toi-même pour les points de `a_verifier_visuellement` : baies, portes et poignées, vitrages restés clairs, muret et boîtes aux lettres, voisins, rien d'ajouté ni d'enlevé, cadrage.
5 ter. **Corrige en local plutôt que de repasser par Krea** : `plan3d.py krea-fix --controle …/controle --config config.json --out …/krea_corrige.jpg` ramène chaque matériau en écart à sa fiche (transfert de couleur qui garde le relief, les joints et l'ombre de l'image Krea) ; `--materiaux Toiture` remet un matériau sans fiche à la couleur de la base ; `--ral 7016 --bandeau "Version E · Praag · RAL 7016"` décline les menuiseries dans un autre RAL sur la même image (un seul rendu Krea par parement suffit) ; `--menuiseries Menuiseries,Portes` si les portes sont de la même teinte. Relance `krea-check` sur l'image corrigée. Ce que la teinte ne corrige pas (une barre de tirage inventée sur une porte pleine, un élément ajouté) : signale-le et propose une nouvelle génération avec le prompt resserré ; la retouche par Krea Lite a échoué sur Marchisello.
6. Mets l'image de base Blender et le résultat Krea (corrigé s'il l'a été) dans la galerie (§10 : `upload_asset` + `db_write galerie/<id>`, `cam` = l'id de la demande), avec dans le document Krea le champ `controle` : `{"materiaux": <controle.json → materiaux>, "a_verifier": "<ce que tu as vérifié à l'œil, une ligne>"}`. Sous l'image, l'utilisateur voit chaque matériau ✅ / ⚠️ / ❌ et touche « Conforme » ou « À reprendre » ; une reprise arrive en `V. galerie=…; points=…; remarque=…` (corrige avec `krea-fix`, ou relance Krea, puis mets `controle.verdict` à `corrige`). Ils apparaissent dans la Galerie et sous la caméra, sans republier. Sans base (vieille visionneuse) : `renders_entry` dans `renders.json` et republication.
7. Réponds dans le fil du commentaire en une ligne : ce qui a été fait, et ce qui a bougé si Krea a modifié quelque chose (une baie, un matériau) : dans ce cas propose de relancer avec un prompt plus strict.

Ce qui marche avec Krea :
- Nano Banana 2 en édition, **sans « Style transfer »** : Krea 1 avec Style transfer réinterprète et change le point de vue ;
- le prompt strict décrit ce que montre la source, élément par élément de gauche à droite, avec « keep / do NOT add, remove or redesign » et l'interdiction de recadrer ;
- les matériaux par leur teinte et l'échantillon joint, pas par leur nom : sur Marchisello, Krea s'est trompé de teinte sur les 4 parements nommés (Alu rendu gris-bleu au lieu de taupe, N251 beige au lieu d'anthracite…) ;
- le voisinage dérive (tuiles rouges sur un toit gris, muret enduit au lieu de brique) : le contrôle compare aussi tout ce qui n'a pas de fiche à la base ;
- en mode photo, la caméra doit être bien calée : un mauvais calage donne une maison qui flotte. **C'est toi qui cales** (voir « Caler une caméra sur une photo » ci-dessous) ; le calage par points de la visionneuse reste possible sur ordinateur, mais il est pénible au doigt sur téléphone.

Rendu Blender d'une caméra sans Krea : `plan3d.py blender --glb … --beauty beauty.json --render rendu.jpg` (§7 bis). Caméras utiles : vue de rue à hauteur d'œil (1,6–1,7 m, focale 22–30), façade de face, angle de l'annexe, arrière, vue aérienne.

## 9. Caler une caméra sur une photo (fait par Claude)

L'utilisateur envoie la photo (l'originale, pas une capture : la focale EXIF aide). Tu cales, il valide.
1. `plan3d.py calage grille --photo photo.jpg --out calage` → `photo_grille.jpg` : la photo avec une grille légendée en pixels de la photo d'origine. Regarde-la avec Read.
2. `plan3d.py calage reperes --glb sortie/<phase>.glb --out calage [--cam x,y,z,tx,ty,tz,focale]` → `reperes.json` (angles de murs au sol et en haut, bouts du faîte, coins des baies) et des vues numérotées. Donne `--cam` approchée (d'où la photo semble prise) pour une vue proche de la photo ; sans `--cam`, 4 vues de 3/4.
3. Relève sur la grille les pixels d'au moins 6 repères bien visibles et répartis, **pas tous sur une même façade** (faîte, autre façade, sol, voisins si la phase abords existe). Zoome au besoin : recadre la photo autour d'un point avec PIL et relis. Écris `paires.json` : `[{"id": 23, "px": [264, 209]}, …]` ; un point qui n'est pas un repère : `{"xyz": [x, y, z], "px": [...]}` (coordonnées maquette).
4. `plan3d.py calage resoudre --photo photo.jpg --glb … --reperes calage/reperes.json --paires calage/paires.json --out calage --name rue --photo-index <n° de la photo dans la visionneuse>` → `camera.json` (position, cible, focale, cadre, photo), `superposition.jpg` (maquette à 55 % sur la photo ; carrés orange = tes relevés, points bleus = la maquette recalculée) et l'écart par point.
5. Regarde la superposition. Écart moyen > ~8 px ou un point très au-dessus des autres : corrige ou retire la paire et relance. Ne montre que quand ça colle.
6. Envoie `superposition.jpg` à l'utilisateur (SendUserFile) : « la maquette colle-t-elle à la photo ? ». Ses retours (« un peu plus à gauche », « trop haut ») : ajuste les relevés et relance.
7. Validé : ajoute la caméra à `cameras_rendu.json` (liste ; garde `ar` et `photo`) et republie la visionneuse avec `--cameras` : elle apparaît dans le bandeau, déjà calée sur la photo, prête pour « ✨ Rendu Krea » en mode « Dans une photo ».

Sur une photo d'essai de pose connue (35 mm, 1,60 m), 7 points relevés à l'œil sur la grille redonnent 34,4 mm et 1,78 m, avec une superposition sans décalage visible.

## 10. Caméras gardées et galerie des rendus (base de la visionneuse)

La visionneuse garde ses données dans la base de l'artifact, qui survit aux republications, se retrouve sur tous les appareils et que tu peux lire. À la première publication d'un projet, déclare (declare_capabilities, avec les capacités déjà là) :
`{"comments": {"customAnchors": true}, "db": {"rules": [{"path": "cameras", "read": "view", "write": "admin"}, {"path": "galerie", "read": "view", "write": "admin"}]}, "user": {}, "assets": {}, "dictation": {}}`, puis publie.

- **Dictée** : un bouton 🎤 dans les commentaires, la remarque Krea et celle des rendus en lot (capacité `dictation`). Elle marche dans Chrome et l'appli Claude sur ordinateur ; ailleurs (appli Claude sur téléphone, Safari) le bouton est caché et la page rappelle d'utiliser le micro du clavier du téléphone.

- **Caméras** : collection `cameras`, un document par caméra (`name, pos, target, lens, ar, photo, pts, sent, t`, coordonnées maquette). Lis-les avec `db_list cameras` : plus besoin d'attendre qu'il les envoie. Une caméra que tu cales (§9) : `db_write` set `cameras/<id>` (même forme), elle apparaît aussitôt dans son bandeau. `--cameras` reste possible, ses caméras sont copiées dans la base au premier affichage.
- **Galerie** : bouton « Galerie » de la barre. Une image = `upload_asset` (le fichier) puis `db_write` set `galerie/<id>` : `{"cam": "<id caméra>", "camName": "Rue", "kind": "blender" | "krea" | "photo" | "lumion", "title": "coucher de soleil", "asset": "<opaque_id>", "version": "B", "date": "2026-11-28T12:35"}`. Ajoute **chaque** rendu Blender de base et chaque résultat Krea : la galerie les range par caméra, filtre Krea / Blender / version, ouvre en grand avec flèches et glissé, et « Comparer » superpose Blender et Krea de la même caméra avec un curseur. Les rendus apparaissent aussi sous leur caméra (fondu 3D ↔ rendu).
- Essai local sans base : `viewer --galerie galerie.json` embarque les images (`[{file, kind, cam, camName, title, version, date}]`).
