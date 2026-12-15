---
name: geo-audit
description: Runs a whole GEO audit (visibility of a website in AI answer engines such as ChatGPT, Perplexity, Claude, Google AI Overviews) from Claude Code, with no API key required, and shows its progress on a local live dashboard. Takes one or more URLs, or a whole site sampled by page type, then chains three skills - osho-geo:geo-pages (page and domain facts, the 80 CORE-EEAT criteria judged by one agent per page, scores), osho-geo:geo-moteurs (citation test on Claude's web search, ChatGPT, Google AI Overviews and AI Mode, and more), osho-geo:geo-rapport (French client report, HTML artifact and PDF) - into osho-geo/audit-<domain>-<date>/. Use when the user says "audit GEO", "geo audit", "/geo-audit", "audite la visibilité IA de ce site", or gives a site to audit for AI search visibility. Don't use to only score pages, only ask the engines or only redo the report (the three skills above), nor for classic SEO audits (Core Web Vitals, broken links).
---

# geo-audit

`G` = le « Base directory » affiché au lancement du skill. Scripts : `$G/scripts/`, références : `$G/references/`. Les scripts sont en Python standard, sans installation, sauf `engines.py` et `chatgpt.py`, lancés par `uv run`. Lire d'abord `references/regles.md` : les règles communes aux quatre skills (confidentialité, données, aucune valeur lue dans une commande, dossier d'audit, limites).

Ce skill ne fait que l'entrée, le dossier, le tableau de bord et l'enchaînement. Le travail est dans trois skills, lancés par l'outil Skill avec en argument le chemin de `$A` et les réponses déjà données : `osho-geo:geo-pages`, `osho-geo:geo-moteurs`, `osho-geo:geo-rapport`. Ne pas refaire ici ce qu'ils décrivent.

## 1. Entrée, et toutes les questions du départ

L'utilisateur donne une ou plusieurs URL, ou un site.

**D'abord, la reprise** : calculer `D` et `A` (`references/regles.md`), sans `mkdir`, et regarder si `$A` existe, avant toute question.

- Il existe : le dire, et ne pas reposer les questions auxquelles ses fichiers répondent : `urls.txt` (pages ou échantillon), `authority/authority.json` (connecteur), `questions.txt` (questions du test). Si l'utilisateur a donné des URL absentes d'`urls.txt`, demander s'il faut les ajouter. Puis le tableau de bord (étape 2, point 2 : `urls.txt` et `limites.txt` restent tels quels) et les trois skills dans le même ordre : chacun saute ce qui est fait (sa section « Reprise »). Si `rapport.html` y est déjà, demander plutôt ce qu'il veut refaire : pages, moteurs ou rapport.
- Sinon, poser les questions qui suivent.

- **URL** : la liste à auditer est celle-ci.
- **Site** : `python3 "$G/scripts/sample.py" "<site>"`.
  - Code 2 (`{"error": "no-sitemap"}`) : pas de plan du site lisible. Demander à l'utilisateur la liste des URL à auditer.
  - Code 0 : JSON `{"total", "by_type", "sample": [{"url", "type"}], "minutes": {"sample", "all"}}`. Si aucune entrée de `sample` n'a le type `accueil`, ajouter la racine du site (`https://<hôte>/`, type `accueil`) et 4 minutes à `minutes.sample`.
  - Présenter l'échantillon groupé par type (Accueil, Services, Articles, À propos, Contact, Autres), avec le nombre de pages de chaque type sur le site (`by_type`), puis les deux durées : « Échantillon : <n> pages, environ <minutes.sample> min. Site entier : <total> pages, environ <minutes.all> min. » Demander « échantillon ou tout le site ? ».
  - Tout le site : `python3 "$G/scripts/sample.py" "<site>" --per-type 100000` ; la liste est son `sample` (plus la racine si elle manque).

Dans ce même message, poser aussi les autres questions qui ne dépendent pas des pages :

- **Connecteur** : selon `references/connecteurs.md` (« Détecter », puis « Absent : demander une fois », ou, s'il y en a un, l'étape 1 de « Présent »). Retenir `CONNECTOR` = `Ahrefs`, `Semrush` ou rien, et ses réponses.
- **Habillage** : seulement si `~/.osho-geo/habillage/habiller.py` existe, la question de l'étape « Habillage » de `osho-geo:geo-rapport`.

Les questions du test de citation se tirent des pages : `osho-geo:geo-moteurs` les fait valider dès la collecte faite.

## 2. Dossier et tableau de bord

1. `D`, `A`, `mkdir` et `$A/urls.txt` selon `references/regles.md`. Échantillon : la ligne « Échantillon » de `references/limites.md` dans `$A/limites.txt`.
2. Lancer en arrière-plan (Bash, `run_in_background`), avec un délai maximal de 2 heures : `python3 "$G/scripts/suivi.py" "$A"`. Il affiche l'adresse locale du tableau de bord ; la donner aussitôt à l'utilisateur : « Suivi en direct : <adresse> ». La page déduit l'avancement des fichiers de `$A` et signale quand un onglet du navigateur attend l'utilisateur. Le serveur s'arrête seul après 15 minutes sans visite ; le relancer de même s'il le faut.

## 3. Pages et moteurs en même temps

1. `osho-geo:geo-pages`, arguments : `$A`, `CONNECTOR` et ses réponses. Le suivre jusqu'au lancement des agents de jugement en arrière-plan, et l'autorité du domaine ; ne pas attendre les agents.
2. `osho-geo:geo-moteurs`, argument : `$A`. Il tire les questions des pages déjà collectées, les fait valider, prévient, lance les moteurs en arrière-plan et fait les recherches de Claude.
3. À mesure que les agents de pages finissent : reprendre `osho-geo:geo-pages` à son étape « Note ».

Pendant tout ce temps, un moteur qui « attend une action » se répète aussitôt à l'utilisateur (selon `references/moteurs.md`).

## 4. Rapport

Quand `osho-geo:geo-pages` et `osho-geo:geo-moteurs` disent tous deux qu'ils ont fini (leur « Fini quand ») : `osho-geo:geo-rapport`, arguments : `$A` et la réponse sur l'habillage. Sa réponse est la réponse finale de l'audit.
