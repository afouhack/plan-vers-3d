# Démarrer un projet : plan, photos, fiche de départ, environnement

Fiche du skill plan-vers-3d. À lire au démarrage d'un projet, et quand des photos ou une liste de matériaux arrivent.

## Où sont les fichiers : Google Drive d'abord

Les fichiers de chaque projet vivent dans le Google Drive de l'utilisateur, dossier **`Atelier3D`** (id `1TrnIRGEoOBE8kG-06YO-qr7u8wgjd0tR`) : un sous-dossier par projet avec `plans/`, `photos/`, `materiaux/`, `exports/`, `rendus/`. Il y dépose plans, photos et listes de matériaux (aussi depuis son téléphone) ; il n'a rien à joindre dans la discussion.
- **Nouveau projet** : crée toi-même le sous-dossier et ses 5 dossiers dans `Atelier3D` (`create_file`, `contentMimeType: application/vnd.google-apps.folder`, `parentId`) — l'écriture marche dans ce dossier (pas à la racine du Drive). S'il a déjà créé le dossier, utilise-le.
- **Trouver** : `search_files` (`'<id Atelier3D>' in ancestors`, puis `title contains …`).
- **Limite de 10 Mo par fichier** au téléchargement : un DXF plus lourd doit être déposé **zippé** (il se compresse environ 10 fois ; 18 Mo → 2 Mo). Prends le .zip s'il existe ; sinon demande-lui de zipper le fichier dans le même dossier.
- **Récupérer** : `download_file_content` → le fichier arrive intact sur le disque (`/tmp/claude-tool-results/…bin`, chemin dans la réponse) : copie-le sous son vrai nom dans le dossier de travail (un .zip : `unzip` dans un dossier vide).
- **Déposer** exports (FBX, GLB, OBJ, DAE), rendus et planches PDF dans `exports/` et `rendus/` : `create_file` avec `base64Content: "sha256:<sha256 du fichier>:<chemin absolu>"` (référence, jamais le base64 tapé), `contentMimeType` réel, `disableConversionToGoogleType: true`. Les rendus vont aussi dans la galerie de l'Atelier.
- **Reprise** (« reprends le projet … », espace de travail vidé) : retélécharge depuis le Drive, sans rien demander. Garde aussi `config.json`, `questions.json` et `cameras_rendu.json` dans le dossier du projet à chaque sauvegarde.
- Fichiers joints dans la discussion : acceptés, puis range-les toi-même dans le Drive.

## 0. Démarrer un projet : le plan d'abord, les photos ensuite

Le démarrage se fait en deux envois de l'utilisateur.

**1. Il envoie le plan** (DXF de préférence, DWG ou PDF vectoriel sinon). Tout de suite : `inspect` (§3), puis un message court qui dit ce que tu as compris : niveaux, emprise approximative, calques des murs et des baies, façades et coupes trouvées, échelle. Termine par la question photos : « Le bâtiment existe déjà, ou c'est un terrain nu ? Envoie-moi quelques photos. » Ne bloque pas : commence la config (§4–5) en les attendant.

**2. Il envoie des photos.** Trie-les toi-même. Ne lui demande pas de les classer.
- **Bâtiment existant** (rénovation, extension). Pour chaque photo, note quelle façade elle montre (avant/arrière/gauche/droite, d'après la porte d'entrée, la rue et le plan) et relève :
  - les matériaux et couleurs des murs, châssis, tuiles, rives et gouttières, pour remplir `materials` (§5) ;
  - les détails que le plan ne dit pas : linteaux en brique, seuils, appuis, bandeaux, nombre et position des descentes, type de gouttière, débords réels ;
  - les hauteurs, comptées en rangs de briques (environ 6,5 cm par rang) ou par rapport à une porte (environ 2,10 m), pour vérifier corniche et faîte.
  Écarts plan ↔ photo (une fenêtre absente, une porte déplacée) : c'est une question à poser (marqueur dans la visionneuse), jamais une correction silencieuse. Le plan « projet » peut légitimement différer de l'existant.
- **Terrain nu.** Relève tout ce qui sert aux abords (§0 bis, phase `abords`) :
  - pente et niveaux, limites, clôtures, haies, arbres à garder, accès et trottoir ;
  - voisins : gabarit, hauteur, toiture, matériaux, mitoyenneté ;
  - orientation, si on la voit (ombres, heure de la photo).
  Ces photos servent aussi, à la fin, de fond ou de point de vue pour les rendus Krea.
- **Textures tirées des photos.** Une zone de brique ou de tuile bien de face peut devenir une texture : recadre un carré net sans perspective, rends-le raccordable, puis `texture_file` + `texture_size` réels (§Textures).
- **Photos dans la visionneuse.** Écris `photos.json` (`[{"file", "name", "kind": "existant" | "terrain", "view": "avant" | …}]`) et passe `--photos photos.json` à `viewer`. Les photos rejoignent les plans dans le panneau « Plans ». L'utilisateur peut y épingler un commentaire, renvoyé comme `[plan:k:X,Y]`, où X est le pourcentage depuis la gauche et −Y le pourcentage depuis le haut de la photo. Mets `view` pour que la photo s'ouvre avec la façade correspondante.

Les photos peuvent arriver à tout moment, plus tard aussi. Chaque nouvelle photo est relue contre la maquette de la phase en cours.

### Fiche de départ (juste après la lecture du plan, avant de monter les murs)

Envoie-la dans le chat, courte, en trois blocs. L'utilisateur ne connaît pas toujours les réponses : « je ne sais pas » est une réponse valable. Tu mets alors la valeur courante et tu la marques « à confirmer » (question dans la visionneuse). Rien dans la fiche ne bloque le travail.
- ✅ **Lu dans le DXF**, avec la source de chaque valeur : corniches, faîte, acrotères (cotes de niveau), gouttière et rive (façade), murs creux (hachure), allèges et linteaux (`lecture_facades` : « 11 baies sur 12 »).
- 🟡 **Valeur par défaut**, à corriger seulement s'il sait : débords, seuils et appuis, linteaux, descentes, et les baies que la lecture n'a pas trouvées.
- ❓ **Pas dans le DXF** : matériaux et couleurs (briques, châssis, tuiles, rives, zinc), abords. Rappelle qu'une photo ou la **liste de matériaux du client** y répond.

**Liste de matériaux du client.** Les clients donnent souvent une liste avec les couleurs et les tons (PDF, photo, texte, devis). Lis-la et remplis `materials` :
- RAL → `"ral": "7016"` (table intégrée au script ; si une teinte manque, `color` [r, g, b] trouvée sur le web) ;
- brique ou tuile de catalogue (« Vandersanden Corbulo », « Koramic Pottelberg 451 anthracite ») → cherche une photo du produit pour la teinte, et une texture si une vue bien de face existe ; sinon, la texture générée avec la couleur relevée ;
- les tons décrits par des mots (« gris anthracite », « brique rouge nuancée ») → valeur approchée, marquée « à confirmer ».
Récapitule ensuite dans la fiche, ligne par ligne : élément → produit ou teinte → ce que tu as mis.

## 0 bis. Relevé de l'environnement avec Street View (extension Claude in Chrome)

Pour les abords et les voisins, l'idéal est d'aller voir sur place virtuellement. Si les outils Claude in Chrome répondent (lis d'abord le skill chrome-browser) :
1. Ouvre Google Maps à l'adresse du projet, en vue satellite. Relève l'implantation : alignement de la rue, trottoir, entrées, haies, murets, arbres, voisins collés ou non, et leur emprise approximative mesurée avec l'outil « Mesurer une distance ».
2. Passe en Street View devant le bien, puis fais face à chaque voisin et à chaque abord : captures (`save_to_disk`) de face et de biais, de chaque côté de la rue.
3. Pour chaque voisin, note : nombre de niveaux, hauteur estimée (en comptant les rangs de briques, environ 6,5 cm par rang, ou en comparant avec la hauteur d'une porte, environ 2,10 m), type et pente du toit, matériaux, position des portes et fenêtres, mitoyenneté.
4. Garde la position et l'orientation de chaque vue Street View (`@lat,lng,…,<cap>h,<inclinaison>t` dans l'URL) : elles servent à placer des caméras de rendu au même point de vue pour Krea.
5. Résume le relevé à l'utilisateur et fais-le valider avant de modéliser les abords. Envoie-lui les captures avec SendUserFile.

Si l'extension ne répond pas (téléphone, Chrome fermé), demande des captures Street View et la vue satellite, ou propose de le faire quand il sera sur son ordinateur avec Chrome ouvert.

## Nord réel

Le nord sert au vrai soleil : ombres dans la visionneuse (Vues → Soleil, curseur de date et d'heure), boussole, rendus Blender et Krea à une date et une heure données. Il se règle une fois par projet, dans `config.json` :
```json
"geo": {"lat": 50.49, "lng": 3.76, "nord_plan": 25, "tz": "Europe/Brussels"}
```
- `nord_plan` : rotation de la flèche du nord dans le dessin, en degrés, **sens antihoraire, 0 = nord en haut du plan**. C'est la rotation du bloc « nord » quand le bloc est dessiné pointant vers le haut.
- `lat`, `lng` : la commune ou l'adresse du projet (cherche-les sur le web ou sur Google Maps).

Méthode, juste après l'inspection :
1. `inspect` liste `nord_candidats` : blocs ou calques nommés nord/north, avec leur rotation, et les textes « N ». Zoome dessus (`--clip`) et regarde la flèche pour confirmer le sens : un bloc peut être dessiné vers un autre côté que le haut.
2. Vérifie sur Google Maps en vue satellite (Claude in Chrome, voir §0 bis) : l'orientation de la rue et de la façade avant doit coller. Sans flèche dans le DXF, mesure-la là.
3. Dis-le à l'utilisateur en une ligne, par façade (`rapport_*.json` → `orientation` après un build) : « façade avant au sud-ouest, arrière au nord-est ». Il valide.

Sans `geo`, la visionneuse prend le haut du plan pour le nord et le dit.
