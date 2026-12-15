---
name: geo-rapport
description: Builds or rebuilds the French client report of an osho-geo GEO audit from its audit folder (osho-geo/audit-<domain>-<date>/) - writes the editorial parts (summary, action plan, limits), assembles report.json by script, renders rapport.html and rapport.pdf, and publishes the HTML as a private artifact with a PDF download button. Step of osho-geo:geo-audit; use it alone when the user says "refais le rapport", "régénère le rapport GEO", "republie le rapport", "rapport GEO en PDF", or after editing an audit folder by hand. Don't use to run a GEO audit (geo-audit), score pages (geo-pages) or ask the answer engines (geo-moteurs).
---

# geo-rapport

`G` = `<Base directory>/../geo-audit` (le « Base directory » affiché au lancement de ce skill, puis `../geo-audit`). Scripts : `$G/scripts/`, références : `$G/references/`. Règles communes : `references/regles.md`, à lire d'abord.

- **Lit** : tout le dossier d'audit `$A` (donné en argument ; seul, demander lequel s'il n'est pas clair : `osho-geo/audit-*` du dossier courant).
- **Écrit** : `$A/editorial.json`, `$A/report.json`, `$A/rapport.html`, `$A/rapport.pdf`.
- **Fini quand** : `rapport.html` est écrit d'après le dernier `report.json` (et publié, si la session le permet).

**Avant de commencer** : `engines.py` ne tourne plus (critère : « Fini quand » de `osho-geo:geo-moteurs`, `$G/../geo-moteurs/SKILL.md` ; « relevé non terminé » dans un fichier ne suffit pas à attendre), et aucun agent de page n'est en cours. **Reprise** : tout se refait, c'est rapide ; les textes d'un `editorial.json` existant servent de base s'ils sont toujours justes.

## 1. Écrire `$A/editorial.json`

Avec l'outil Write : les seules parties rédigées par Claude.

**Si `editorial.json` existe déjà, le lire avant d'écrire.** Dans un dossier d'avant la version 0.5.0, il porte le seul exemplaire des réponses de Claude, des constats d'autorité et des limites. Pour chaque fichier absent, recopier sa clé sans rien y changer, au lieu de suivre le tableau :

- pas de `$A/claude.json` : `citation_test` (sauf si `$A/limites.txt` dit « Test de citation non mesuré » : il est alors vide) ;
- pas de `$A/authority/authority.json` : `authority` ;
- pas de `$A/limites.txt` : `limits`, sauf les lignes que les fichiers contredisent maintenant (moteur relevé depuis, page notée depuis, test refait), qui sont retirées ; puis ajouter celles du tableau qui manquent.

| Clé | Contenu |
|---|---|
| `brand`, `domain`, `date` | le contenu de `$A/brand.txt`, `D` (`references/regles.md`), la date du jour (AAAA-MM-JJ) |
| `summary` | 2 ou 3 paragraphes en français séparés par une ligne vide : l'état du site, les 3 constats les plus graves, ce qui marche ; aucun chiffre d'étude ni gain promis |
| `authority` | le contenu de `$A/authority/authority.json` tel quel ; absent, et pas d'`editorial.json` : `{"connector": null, "score": null, "findings": []}` |
| `citation_test` | seulement sans `$A/claude.json` ni `editorial.json` : voir `references/test-citation.md` (« Sans outil de recherche web »). Avec `claude.json`, `assemble.py` le prend lui-même |
| `actions` | liste de 5 à 10 actions `{"priority", "title", "pages", "effort"}` (`priority` un nombre, `pages` une liste d'URL) : critiques d'abord, puis élevés ; un même correctif sur plusieurs pages = une action ; `effort` en unités concrètes (« 30 min », « 1 jour ») |
| `chatgpt_notes` | liste de phrases, seulement si `$A/chatgpt.json` existe : voir `references/chatgpt.md` |
| `limits` | les lignes de `$A/limites.txt`, puis celles de `references/limites.md` qui s'appliquent d'après les fichiers, et celles du test de citation et des moteurs auxquelles il renvoie ; chacune une seule fois |

Les règles de `references/constats.md` valent aussi pour `summary` et `actions`.

## 2. Assembler

`python3 "$G/scripts/assemble.py" "$A" --editorial "$A/editorial.json"` → `$A/report.json`. Le script recopie tels quels `page.json`, `score.json` (absent : `null`) et `findings.json` (absent : `[]`) de chaque page, `domain.json`, les réponses de Claude (`claude.json`) et des moteurs, calcule la note globale et, pour chaque question, si le site est cité, à partir des sources. Ne jamais recopier ces fichiers à la main. Un fichier illisible apparaît dans les `errors` de la page, ou du domaine.

## 3. Rendre

`python3 "$G/scripts/render.py" "$A/report.json" --out "$A" --pdf` → `$A/rapport.html` (le livrable : correctifs visibles, preuves et code à déplier, bouton « Télécharger le PDF ») et `$A/rapport.pdf` (preuves dépliées, sans le code ni les preuves des constats faibles). Les deux fichiers restent côte à côte : le bouton ouvre `rapport.pdf`. Sans Chrome, le script le dit en une ligne et ne fait que le HTML, sans bouton : dire à l'utilisateur d'imprimer `rapport.html` en PDF depuis son navigateur.

## 4. Habillage

Seulement si `~/.osho-geo/habillage/habiller.py` existe (une mise en forme installée par l'utilisateur, hors de ce plugin). La réponse peut venir en argument de `osho-geo:geo-audit` ; sinon demander une fois : « Une mise en forme personnalisée du rapport est installée. Je l'applique, et c'est elle que je publie ? » Oui : `python3 ~/.osho-geo/habillage/habiller.py "$A" "$G/scripts"`. Le script affiche les chemins du `rapport.html` et du `rapport.pdf` qu'il écrit dans un sous-dossier de `$A` : ce sont eux que l'étape 5 publie et que la réponse donne, à côté des fichiers de l'étape 3. Code différent de 0 : le dire en une ligne et garder ceux de l'étape 3.

## 5. Publier

En artefact privé si la session offre un outil de publication :

- Avec un outil MCP qui publie des fichiers (`publish_files`) : `rapport.html` servi en `index.html` et `rapport.pdf` servi en `rapport.pdf`, dans le même appel, titre « Audit GEO — <domaine> ». Puis déclarer la capacité de téléchargement, sans laquelle le bouton ne peut rien enregistrer : `declare_capabilities` avec `{"downloads": true}`.
- Sinon, l'outil `Artifact` (`file_path` = le `rapport.html` publié, `capabilities` = `{"downloads": true}`), avec `rapport.pdf` en fichier joint s'il l'accepte ; s'il ne l'accepte pas, refaire l'étape 3 sans `--pdf` avant de publier, pour ne pas montrer un bouton mort.
- Ne jamais republier sur un artefact déjà partagé ou public sans l'accord de l'utilisateur.
- Sans outil : le rapport reste en local, le dire.

## 6. Répondre

5 lignes au plus : la note globale (ou « non attribuée »), les 3 premières actions, le chemin de `rapport.html`, celui de `rapport.pdf`, le lien de l'artefact s'il existe. Si `$A/limites.txt` contient la ligne « Sans validation » : redire aussi les conditions d'OpenAI et de Google (`references/moteurs.md`).
