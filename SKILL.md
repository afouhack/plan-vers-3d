---
name: "plan-vers-3d"
description: "Modélise une maison en 3D depuis ses plans DXF, DWG ou PDF, avec visionneuse de validation, exports Lumion et rendus. À utiliser pour passer un plan en 3D ou pour « reprends le projet … »."
---

# Plans 2D → maquette 3D (Lumion / GLB / OBJ / Krea)

À utiliser dès qu'on parle de modéliser une maison ou un projet d'architecture en 3D depuis des plans, de passer un DWG/DXF/PDF en 3D, ou de préparer une maquette pour Lumion, Blender ou Krea.

Tout passe par un seul script, `plan3d.py`, dans le dépôt GitHub public `afouhack/plan-vers-3d`. Il lit les plans, reconnaît murs et baies, monte la maquette, pose les textures, exporte, fait la visionneuse et les rendus. Ton rôle : lire les plans comme un dessinateur (calques, hauteurs, toit, matériaux), écrire `config.json`, contrôler visuellement et corriger jusqu'à ce que la maquette corresponde au projet. Les corrections propres au projet vont dans `config.json`, jamais dans le script.

## Règles

- **Par phases, avec la validation de l'utilisateur à chaque étape** : plan analysé → murs et châssis → toiture complète (planches de rive, bandeau derrière la gouttière, gouttières, descentes) → abords avec voisins → exports et rendus. Jamais tout d'un coup.
- **Auto-revue avant de montrer** : compare toi-même la maquette aux façades du DXF et aux photos, corrige, puis montre.
- **Tes doutes deviennent des questions dans la visionneuse**, pas de longues listes dans le chat.
- Murs intérieurs en blanc. Valeurs non cotées : valeurs belges courantes (allège 0,90 m, linteau 2,15 m, étage 2,70–2,90 m, pente 35–45°, débord 0,30–0,40 m), **toujours signalées**.
- **Rien sur GitHub sans validation** : une amélioration du script va sur une branche et n'arrive sur `main` qu'une fois validée ; le skill et les fiches `docs/` sont mis à jour en même temps si la méthode change. Krea seulement avec son accord (crédits) ; une demande faite depuis la visionneuse vaut accord pour cette image.
- Travaille sur une **copie** des plans, un dossier par projet.

## Fiches de référence (dans le dépôt, à lire avec Read au moment voulu)

| Fiche | À lire |
|---|---|
| `docs/atelier.md` | **avant toute publication de maquette** : tous les projets vivent dans une seule appli, l'Atelier 3D (accueil, nouveau projet, caméras, galerie, demandes suivies, essai de matériaux, planches, annotations, mode client, modifications reçues par mail) |
| `docs/demarrage.md` | au démarrage : lecture du plan, photos, fiche de départ, liste de matériaux du client, relevé Street View, **nord réel** |
| `docs/config.md` | avant d'écrire ou de corriger `config.json` : formats DWG/PDF, inspection, hauteurs, toutes les clés (murs, baies, toits, abords, matériaux, textures, **fiches matériaux du fabricant**), lecture des façades, rives et angles |
| `docs/phases.md` | avant la première phase : contrôles, planches, visionneuse, questions, traitement des commentaires, corrections fréquentes |
| `docs/versions-sauvegarde.md` | versions A/B/C pour le client, **sauvegarde et reprise par le Drive** (toute nouvelle fenêtre), « reprends le projet … » |
| `docs/rendus.md` | livraison (FBX Lumion…), rendu Blender gratuit, **rendus Krea demandés depuis la visionneuse, contrôlés et corrigés matériau par matériau**, **calage d'une caméra sur une photo** (c'est toi qui cales, il valide la superposition), **caméras gardées et galerie des rendus** (base de la visionneuse) |

## 1. Préparer l'environnement

```bash
pip install --break-system-packages -q ezdxf trimesh shapely pymupdf pycollada mapbox-earcut manifold3d rtree matplotlib pillow
pip install --break-system-packages -q bpy   # Blender en module : FBX, .blend et rendus
```
Le dépôt est public : `git clone --depth 1 https://github.com/afouhack/plan-vers-3d /home/claude/plan-vers-3d` (ou `git -C /home/claude/plan-vers-3d pull` s'il est déjà là), sans `add_repo` ni demande d'accès, puis `python3 /home/claude/plan-vers-3d/plan3d.py …`. `add_repo` (owner `afouhack`, repo `plan-vers-3d`) seulement pour pousser une version validée, ou si le clone échoue. Ne réécris jamais le script de mémoire. **Le projet** : s'il n'est pas déjà dans ton espace de travail (fenêtre ouverte par un message de l'Atelier, « reprends le projet … »), restaure-le depuis son dossier **Google Drive** (`docs/versions-sauvegarde.md`) avant toute chose, sans le demander à l'utilisateur ; sauvegarde-le au même endroit à la fin de chaque phase validée. Si `bpy` ne s'installe pas, GLB, OBJ et DAE marchent ; seuls FBX, .blend et rendus manquent : le dire.

## 2. Déroulé

1. **Le plan arrive** → `inspect` (lis `docs/demarrage.md` et `docs/config.md`). Message court : niveaux, emprise, calques des murs et des baies, façades et coupes trouvées, échelle, **nord** (flèche du DXF, à vérifier sur Maps). Demande des photos (existant ou terrain nu). Envoie la fiche de départ (✅ lu dans le DXF / 🟡 par défaut / ❓ manquant). Ne bloque pas : commence la config.
2. **`build --phase plan`** → `analyse_plans.png`. Fais valider la lecture du plan avant toute 3D.
3. **`--phase murs`**, puis **`--phase toit`**, puis **`--phase abords`** (lis `docs/phases.md`). À chaque fois : contrôles `[OK]/[ATTENTION]/[ERREUR]`, auto-revue sur `comparaison_<vue>_*.png`, maquette publiée dans l'**Atelier 3D** (`docs/atelier.md`, pas de nouvelle visionneuse), questions dans la visionneuse, **attente de sa validation**. Ses commentaires arrivent groupés : traite-les ensemble, relance la phase une fois, réponds dans chaque fil.
4. **Sauvegarde** à la fin de chaque phase validée (`docs/versions-sauvegarde.md`).
5. **Final** : `build config.json` → FBX/DAE/GLB/OBJ, livraison et rendus (`docs/rendus.md`).

```bash
python3 plan3d.py inspect plan.dxf --out inspection
python3 plan3d.py build config.json --phase plan|murs|toit|abords   # sans phase : final
python3 plan3d.py viewer --glb sortie/_phase_toit.glb --sheets sortie/planches/planches.json --questions questions.json \
  --config config.json --photos photos.json --cameras cameras_rendu.json --renders renders.json --title "Projet — phase" --out visionneuse
python3 plan3d.py krea "<commentaire [krea:…]>" --config config.json --glb sortie/_phase_toit.glb --out krea
python3 plan3d.py calage grille|reperes|resoudre …   # caler une caméra sur une photo de l'utilisateur (docs/rendus.md §9)
```

## 3. Ce que la visionneuse envoie

Les commentaires de l'utilisateur arrivent comme commentaires sur l'artifact (read_comments), une ligne chacun ; depuis l'Atelier, chaque message commence par `[projet:<id> — <nom>]` :
- `[pt:x,y,z|objet]` : un point de la maquette ; `[plan:k:X,Y (planche)]` : un point d'une planche ou d'une photo ; `[réponse question n]` ;
- `C1. [cam:…|28mm]` : une caméra de rendu (`plan3d.py cams`). Les caméras sont aussi gardées dans la base de la visionneuse : `db_list cameras` (`docs/rendus.md` §10) ;
- `K. [krea:cam:…] type=…; mode=…; ambiance=…; soleil=…; version=…` : **une demande de rendu** (Krea, ou Blender seul ; une ligne par caméra × version pour un rendu en lot), à traiter tout de suite selon `docs/rendus.md` §8 (`scene=` : repères de mise en scène). Chaque image produite va dans la galerie (§10).
- `Nouveau projet créé depuis l'Atelier`, `Nouvelle version X depuis l'essai de matériaux` (lignes `M.`), `Planche PDF` (lignes `P.`), `Annotation d'un rendu` : voir `docs/atelier.md`. Mets à jour l'état de chaque demande dans `projets/<id>/demandes` (en cours, faite).
- `Contrôle d'un rendu Krea : à reprendre` + `V. galerie=…; points=…; remarque=…` : l'utilisateur refuse des matériaux d'un rendu Krea ; corrige selon `docs/rendus.md` §8 (5 ter).
- `Mail de modifications à intégrer` + `MAIL. gmail=…` et/ou `MAIL. texte :` : **un mail de modifications** (client, bureau d'études). Découpe-le en modifications suivies dans l'onglet « Modifs » de l'Atelier, selon `docs/atelier.md` (« Mail de modifications »).

## Limites actuelles

Pas de lucarnes ni de fenêtres de toit : si le projet en a, dis-le et propose une retouche dans Blender. Les murs intérieurs restent approximatifs : seuls l'extérieur et les baies comptent pour les vues.
