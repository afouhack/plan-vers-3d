# Livrer, rendus Blender et rendus Krea

Fiche du skill plan-vers-3d. À lire pour la livraison, pour un rendu et pour toute demande de rendu Krea venue de la visionneuse.

## 7. Livrer

Envoie avec SendUserFile :
- le **FBX**, format conseillé pour Lumion, avec textures incluses, Y haut, mètres ;
- le DAE, le GLB, l'OBJ zippé avec son .mtl et `textures/`, le .blend s'il a été produit ;
- les rendus.

Maillage : `blender` nettoie la topologie avant d'exporter le FBX et le .blend. Les triangles d'un même plan sont fusionnés en quads et en faces planes : un pan de mur devient une seule face autour de ses baies, et le maillage reste facile à retravailler dans Blender. Sur Marchisello, on passe de 26 700 triangles à 8 300 faces, dont 91 % de quads. Les UV, les matériaux et les arêtes vives sont conservés. Le GLB et la visionneuse restent triangulés, le format l'impose. `--tris` garde le maillage brut.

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
Ce toucher **vaut accord pour les crédits** de cette image : pas besoin de redemander. Une seule image par demande ; une nouvelle génération (essai raté, variante) se redemande.

Traitement :
1. `python3 plan3d.py krea "<texte du commentaire>" --config config.json --glb sortie/<phase>.glb --out krea` → pour chaque demande : `beauty.json` (caméra, cadre, soleil réel ou d'ambiance, fond transparent en mode photo), la commande Blender, le prompt, et l'entrée `renders_entry` pour la visionneuse. Écris une fois par projet `"krea": {"description": "red brick walls…, anthracite frames…, dark grey tiles…", "extra": "…"}` dans `config.json` (en anglais, d'après les matériaux validés) : c'est la partie du prompt qui verrouille les matériaux. Traduis la remarque en anglais dans le prompt.
2. Lance la commande Blender donnée (`--samples 96` environ). Regarde l'image : cadrage, soleil, rien d'aberrant.
3. Mode photo : `plan3d.py krea --composite krea/<vue>/base_base.png --photo <photo d'origine> --out krea/<vue>/incrustation.jpg`. C'est l'incrustation qui part chez Krea.
4. Krea, modèle **Nano Banana Pro** en édition (vérifie l'identifiant avec `list_models`, et `get_model_schema` pour le champ d'image), l'image de base en entrée, le prompt du point 1, rapport d'image = cadre. Pour téléverser l'image : `get_upload_url` puis POST depuis l'espace de travail ; si l'hôte est refusé (cas habituel ici), envoie l'image à l'utilisateur avec SendUserFile et appelle `upload_asset` pour qu'il la dépose d'un toucher. Puis `generate_image` (asynchrone).
5. Récupère l'image : télécharge-la dans `krea/<vue>/krea.jpg` si l'hôte répond ; sinon demande à l'utilisateur de la renvoyer dans le chat. Envoie-la avec SendUserFile.
6. Ajoute `renders_entry` à `renders.json` et republie la visionneuse (`viewer … --config config.json --renders renders.json --photos photos.json`, même slug) : l'image apparaît sous la caméra (« ✨ Couchant »), avec un fondu 3D ↔ Krea au même cadrage.
7. Réponds dans le fil du commentaire en une ligne : ce qui a été fait, et ce qui a bougé si Krea a modifié quelque chose (une baie, un matériau) : dans ce cas propose de relancer avec un prompt plus strict.

Ce qui marche avec Krea :
- Nano Banana Pro en édition, **sans « Style transfer »** : Krea 1 avec Style transfer réinterprète et change le point de vue ;
- le prompt décrit ce que montre la source, sans rien inventer, et verrouille géométrie, baies et matériaux ;
- en mode photo, la caméra doit être bien calée : un mauvais calage donne une maison qui flotte. Le calage se fait dans la visionneuse : à la main (tourner, zoomer, focale, fondu photo ↔ 3D) ou par points : « 📍 Point » puis le même endroit sur la maquette (accroché à l'angle le plus proche) et sur la photo (appui-glisser avec une loupe ×3). Dès 4 paires, « 🎯 Ajuster » calcule position, cap, inclinaison et focale (moindres carrés, plusieurs départs, sans roulis) et affiche l'écart moyen en pixels. Conseils à lui donner : 6 points ou plus, bien répartis, **pas tous sur la même façade** (faîte, autre façade, sol, voisins) ; au-delà d'environ 12 px d'écart, une paire est fausse. La focale EXIF de la photo (équivalent 24×36) sert d'appui quand elle existe : envoie les photos d'origine, pas des captures ni des recadrages. Les points restent sur la caméra (`pts`) pour reprendre le calage plus tard. Si l'incrustation est visiblement décalée, demande un nouveau calage plutôt que de dépenser des crédits.

Rendu Blender d'une caméra sans Krea : `plan3d.py blender --glb … --beauty beauty.json --render rendu.jpg` (§7 bis). Caméras utiles : vue de rue à hauteur d'œil (1,6–1,7 m, focale 22–30), façade de face, angle de l'annexe, arrière, vue aérienne.
