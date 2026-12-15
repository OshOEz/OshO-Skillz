---
name: geo-moteurs
description: Runs the GEO citation test into an osho-geo audit folder - asks 10 to 20 customer questions (no brand name, no URL), checked by the user first, to Claude's web search and to other answer engines (ChatGPT, Google AI Overviews and AI Mode in a visible Chrome without an account; Perplexity, DuckDuckGo and Meta AI on request; Gemini, Grok, Mistral and others with the user's own API keys or OpenRouter), and records the sources each one gives. Step of osho-geo:geo-audit; use it alone when the user says "relance les moteurs", "repose les questions", "test de citation", "est-ce que ChatGPT nous cite", "mon site est-il cité par ChatGPT / Perplexity / Google", with questions, URLs or an existing audit folder. Don't use for a whole GEO audit (geo-audit), scoring pages (geo-pages) or only rebuilding the report (geo-rapport).
---

# geo-moteurs

`G` = `<Base directory>/../geo-audit` (le « Base directory » affiché au lancement de ce skill, puis `../geo-audit`). Scripts : `$G/scripts/`, références : `$G/references/`. Règles communes : `references/regles.md`, à lire d'abord. Les mêmes questions vont à plusieurs moteurs de réponse : l'un peut citer un site que l'autre ignore.

- **Lit** : `$A/questions.txt` s'il existe, sinon les pages collectées (`$A/pages/*/page.json`, `page.html`) et `$A/brand.txt`.
- **Écrit** : `$A/questions.txt`, `$A/claude.json` ; `engines.py` écrit `$A/chatgpt.json`, `$A/moteurs/<moteur>.json` et, tant qu'un onglet attend l'utilisateur, `$A/a-toi.json`.
- **Fini quand** : `claude.json` a une entrée par question (ou, sans outil de recherche web, sa ligne dans `$A/limites.txt`), et `engines.py` s'est arrêté : dans chaque fichier de moteur, `error` vaut `null` ou la raison de l'arrêt, plus « relevé non terminé ».

## 1. Dossier et questions

- Appelé avec un dossier d'audit (`osho-geo:geo-audit`) : `A` est ce dossier ; les questions se tirent des pages dès que leur collecte est faite, sans attendre leur jugement.
- Seul, sans dossier : demander le domaine du site dont on cherche les citations s'il n'est pas donné ; `D`, `A` et `mkdir` selon `references/regles.md`.
  - Questions données par l'utilisateur : les prendre telles quelles, en retirant marque et URL (`references/test-citation.md`).
  - URL données : `$A/urls.txt` selon `references/regles.md`, puis suivre les points 1 et 2 de « Collecte » de `osho-geo:geo-pages` (`$G/../geo-pages/SKILL.md`), et tirer les questions de ces pages. Elles figureront au rapport comme collectées, non notées, tant que `osho-geo:geo-pages` ne les a pas jugées.

**Reprise** : `$A/questions.txt` existe : les questions sont déjà validées, ne pas les redemander. `claude.json` complet : ne pas refaire les recherches de Claude. Moteur dont le fichier dit « relevé non terminé » ou une raison d'arrêt : `--resume`, selon `references/moteurs.md`.

**Relancer un test déjà complet** (voir l'évolution) : ne rien écraser. Partir d'une copie datée du jour, `cp -R "<ancien dossier>" "$A"`, puis `rm -rf "$A/moteurs" "$A/chatgpt.json" "$A/claude.json" "$A/report.json" "$A"/rapport.*` : mêmes questions et mêmes notes de pages, réponses neuves. Si `$A` existe déjà (même jour), demander avant de remplacer ses réponses.

1. **Questions** : 10 à 20, tirées des pages selon `references/test-citation.md`, **validées par l'utilisateur avant toute recherche**. Dans le même message, proposer les moteurs et prévenir, selon `references/moteurs.md` : ce qu'il aura à faire dans la fenêtre Chrome, les conditions d'OpenAI et de Google, les requêtes payantes s'il a enregistré des clés. Il peut retirer ou ajouter des moteurs.
2. Si l'utilisateur a demandé de tout faire sans l'interroger : questions telles quelles, moteurs par défaut avec `--no-keys`, la ligne « Sans validation » de `references/limites.md` dans `$A/limites.txt`, et redire les conditions dans la réponse finale.
3. Écrire la liste dans `$A/questions.txt` avec l'outil Write, une par ligne.

## 2. Moteurs

Lancer `scripts/engines.py` en arrière-plan, selon `references/moteurs.md` (et `references/chatgpt.md` pour le mode connecté de ChatGPT). Une clé API n'est jamais demandée, lue ni tapée ici.

## 3. Claude, pendant ce temps

Selon `references/test-citation.md` : une recherche par question, **toutes** les sources gardées, écrites dans `$A/claude.json`.

## 4. Fin

Ne pas noter soi-même si le site est cité : `assemble.py` le calcule pour chaque moteur (`page auditée`, `domaine`, `sous-domaine`, `non`). Un moteur indisponible : le rapport se fait avec les autres, et `limits` le dit. Aucun : section « non mesuré ».

Appelé par `osho-geo:geo-audit` : il attend lui-même la fin d'`engines.py`. Seul : l'attendre (tant qu'il tourne, `error` vaut « relevé non terminé » dans le fichier du moteur en cours), puis enchaîner avec `osho-geo:geo-rapport`, qui dit quel moteur cite le site.
