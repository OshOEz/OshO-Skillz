# Skills and hooks

## osho-core

| Component | Type | What it does |
|---|---|---|
| `repo-init-nobori` | Skill | After `git init`/`git clone` or on request: builds the code-review-graph, installs its pre-commit hook and the relay to the versioned `.githooks/pre-push`, then audits and aligns the repo on Nobori's Git & CI process (plan, then approval). Script: `skills/repo-init-nobori/scripts/repo-init.sh [path]` |
| `donnees-fictives` | Skill | Builds fully invented test data from confidential client documents, checks nothing leaks, then purges the copies. Tool: `uv run skills/donnees-fictives/scripts/donnees_fictives.py`, self-test: `python3 skills/donnees-fictives/scripts/test_donnees_fictives.py` |
| `audit-loop` | Skill | Audit → fix loop on an Escouade ticket in review, until it is production-ready, 3 rounds max: majors are sent back to the ticket's agent (`reject_ticket`), no PR or issue, findings kept in a local state file; the ticket is approved (`approve_ticket`) only on the user's yes and only at the audited commit; minor findings become one follow-up ticket created only on the user's yes. After round 3, the loop asks the user before going on. A pull request outside Escouade: use `/code-review` |
| `revue-artefact` | Skill | Plans, specs, end-of-work reports and questions as an artifact page: a plain-language summary, then the questions with Claude's recommendation pre-ticked; the user ticks and sends, Claude reads the answers back. Script: `skills/revue-artefact/scripts/remplir.sh contenu.json revue.html`, self-test: `bash skills/revue-artefact/scripts/test_remplir.sh` |
| `auditor` | Agent | Strict senior reviewer used by `audit-loop`; read-only (no Edit/Write tools, never writes code, no `gh`). Reads the ticket's branch in git and returns its findings in a block in its reply, written nowhere else |
| `superpowers-offer.sh prompt` | UserPromptSubmit hook | On substantial dev work, asks once per session whether to use Superpowers, with a one-sentence reason |
| `superpowers-offer.sh session` | SessionStart hook | Strips Superpowers' always-on bootstrap (re-applied after plugin updates) |
| `crg.sh status` / `crg.sh update` | SessionStart / PostToolUse hooks | Shows and incrementally updates the code-review-graph, only in repos where it was built |
| `revue-artefact.sh` | PostToolUse hook (Skill) | When a Superpowers skill that ends in a review or a decision starts, reminds Claude to present specs, plans and end-of-work reports as a page with `revue-artefact` |

## osho-whats-up

Installed by the bootstrap (`osho-whats-up@osho-skillz`); its own plugin so it can be shared with another developer without osho-core's personal hooks.

| Component | Type | What it does |
|---|---|---|
| `whats-up` | Skill | What's up ? : release notes window for any app (React, Svelte, Tauri, HTML). Install once per repo (component copied into the app's served folder, theme proposed from the app's CSS variables, `.whatsup/config.json`, git pre-push guard), then for each release: a reader agent lists the visible changes from the commits, the user ticks up to 5 on a `revue-artefact` page, a writer agent captures the real app in its atelier (the app in a browser on invented data, one state per address) and stages the captures (camera, cursor, states in sequence), previewed at 1440 and 390 px, delivered before production. Assets: `skills/whats-up/assets/whats-up.js`, `apercu.html`, self-test: `bash skills/whats-up/scripts/test_whats_up.sh` |
| `capturer.mjs` | Script | One state of an atelier as a WebP: headless Chrome over the DevTools protocol, waits for `window.__whatsupPret`, no dependency (Node ≥ 22). Self-test: `bash skills/whats-up/scripts/test_capturer.sh` |
| `garde.py` | Script | Copied into each repo as `.whatsup/garde.py`: refuses a push (git pre-push) or a `gh pr create` (Claude hook) to production (the prod branch, or a release tag such as `v*` with `"prod": "tag:v*"`) that brings no newer note, unless `Sans nouveautés : <raison>` / `WHATSUP_SANS`; lets through on any tooling failure. Wired at the top of the repo's pre-push hook by `assets/pre-push.sh`. Self-tests: `python3 skills/whats-up/scripts/test_garde.py`, `bash skills/whats-up/scripts/test_pre_push.sh` |
| `whats-up.sh` | PreToolUse hook (Bash) | In a repo installed with What's up ? only, hands `gh pr create` to the repo's `.whatsup/garde.py`. Self-test: `bash skills/whats-up/scripts/test_relais.sh` |


## osho-mantis

Installé par le bootstrap (`osho-mantis@osho-skillz`). Lance les skills [google/mantis](https://github.com/google/mantis) (référencés dans `~/.local/share/mantis`) avec l'abonnement Claude Code. Mantis y est figé sur le commit de `mantis.lock`, pris sur le fork `OshOEz/mantis`.

| Component | Type | What it does |
|---|---|---|
| `mantis-triage` | Skill | Triage court : inventaire, zones à risque, niveau recommandé (Light, Sharp, Savage, Overkill) avec estimation de quota, dossier `osho-mantis/audit-<date>_<heure>/` |
| `mantis-run` | Skill | Campagne au niveau choisi, un sous-agent par étape Mantis, reprise après coupure, rapport `README.md`, `patches/`, `dashboard.html` |
| `mantis-update` | Skill | Pour le mainteneur, dans un clone d'OshO-Skillz : analyse par un sous-agent les commits de google/mantis depuis la version figée (utile, ce qui casse `mantis-run`, suspect), recommande prendre, attendre ou ne pas prendre sur une page de revue ; sur « prendre », synchronise le fork, déplace `mantis.lock` et ouvre une PR sans la fusionner |
| `check-visibility.sh` | Script | `local` / `private` / `public` / `unknown` via `gh` ; self-test : `bash skills/mantis-triage/scripts/test_check_visibility.sh` |
| `inventory.py` | Script | Inventaire zéro token et estimations ; self-test : `python3 skills/mantis-triage/scripts/test_inventory.py` |
| `render.py` | Script | Findings → README, patchs, dashboard, bilan ; self-test : `python3 skills/mantis-run/scripts/test_render.py` |
| `bilan.py` | Script | Bilan HTML autonome (synthèse pour les développeurs, aussi onglet Bilan) ; self-test : `python3 skills/mantis-run/scripts/test_bilan.py` |
| `export.py` | Script | Exports léger (bilan + dashboard) et complet (zip brut de l'audit, sans fichiers de session), secrets à révoquer listés ; self-test : `python3 skills/mantis-run/scripts/test_export.py` |
| `cost.py` | Script | Coût estimé (tarif public de l'API) et temps actif depuis les transcripts Claude Code → `cost.json` ; self-test : `python3 skills/mantis-run/scripts/test_cost.py` |
| `feed.py` | Script | Fil de Claude en lecture seule pour le dashboard (texte des messages, lancement et retour des agents) ; self-test : `python3 skills/mantis-run/scripts/test_feed.py` |
| `guard.py` | Script | Sauvegarde, contrôle et restauration des findings, `RESUME.md` après une coupure, garde du dossier de travail (`shadow-new`, `shadow-reset`, `shadow-drop`) ; self-test : `python3 skills/mantis-run/scripts/test_guard.py` |
| `mantis_source.py` | Script | Copie de Mantis figée sur le commit de `mantis.lock` (`ensure`, ou `ensure --commit <sha>` à la reprise d'un audit), commits de retard sur google/mantis (`behind`), skills changés et contrat des étapes (`diff`) ; self-test : `python3 skills/mantis-run/scripts/test_mantis_source.py` |
| `mantis.lock` | Fichier | Commit accepté de Mantis, pris sur le fork `OshOEz/mantis` ; seul `/mantis-update` le change |

## osho-geo

Installed by the bootstrap (`osho-geo@osho-skillz`). GEO audits with no API key, built from files of aaron-marketing-skills (Apache-2.0), geo-seo-claude and ayrank-skills (MIT), copied with attribution in `plugins/osho-geo/NOTICE`. Scripts are standard-library Python (`engines.py ask` also needs `uv`, which fetches Playwright, and Google Chrome), in `skills/geo-audit/scripts/`, shared by the four skills with `references/` and `assets/`; the rules common to the four skills live in `skills/geo-audit/references/regles.md`.

| Component | Type | What it does |
|---|---|---|
| `geo-audit` | Skill | Whole GEO audit of URLs or a site sampled by page type: asks its questions up front, creates `osho-geo/audit-<domain>-<date>/`, starts the live dashboard (`suivi.py`), then runs `geo-pages` and `geo-moteurs` side by side and `geo-rapport` last. Self-test of the four skills: `bash skills/geo-audit/scripts/test_skill.sh` |
| `geo-pages` | Skill | Collects page and domain facts, one `geo-page-auditor` agent per page, scores, domain authority (findings, or a CITE score with an Ahrefs or Semrush connector, untested); works alone on URLs or an audit folder |
| `geo-moteurs` | Skill | Citation test: customer questions checked by the user, asked to Claude's web search (`claude.json`) and through `engines.py` to ChatGPT, Google AI Overviews and AI Mode, Perplexity and more; works alone on questions, URLs or an audit folder |
| `geo-rapport` | Skill | Editorial parts, `assemble.py`, `render.py`, optional user-installed restyling, French report published as a private artifact (HTML, PDF); rebuilds the report of any audit folder |
| `geo-page-auditor` | Agent | Judges one page on the 80 CORE-EEAT criteria (Opus, no network), each with evidence from the page; writes `run.json` (aaron audit-run format) and `findings.json` (French findings with a concrete fix) |
| `sample.py` | Script | Sitemap → sample by page type, with the time for the sample and for the whole site; self-test: `python3 skills/geo-audit/scripts/test_sample.py` |
| `collect.py` | Script | `page` (one URL) or `pages` (a file of URLs, hostile ones refused unfetched): HTML and script facts of each page (on-page tags, JSON-LD, answer-first layout, citability, server-rendering hint, iframe sources) → `page.json`; `domain` (brand by `--brand` or `--brand-file`): AI bots in robots.txt, llms.txt, Wikidata → `domain.json`, and the site's logo → `logo.<ext>`; self-test: `python3 skills/geo-audit/scripts/test_collect.py` |
| `logo.py` | Module | The logo of the audited site, read in its home page (image of the link to the home page, else JSON-LD, else the site's icon), for the dashboard; self-test: `python3 skills/geo-audit/scripts/test_logo.py` |
| `citability.py` | Script | Citability of each passage, a heuristic shown apart from the score, with French patterns; self-test: `python3 skills/geo-audit/scripts/test_citability.py` |
| `check_page.py` | Script | Answer-first layout: words before the first H2, FAQPage, tables; self-test: `python3 skills/geo-audit/scripts/test_check_page.py` |
| `score.py` | Script | `page`: aaron's calculator, with criteria nothing could observe left out and the coverage shown; `global`: mean of the page scores; self-test: `python3 skills/geo-audit/scripts/test_score.py` |
| `chatgpt.py` | Script | `ask`: types each question into ChatGPT in a visible Chrome and records the pages read and cited (and the searches, with `--signed-in` after `login`, untested) → `chatgpt.json`; finds the response by its content, not its address; never works around a captcha; self-test: `python3 skills/geo-audit/scripts/test_chatgpt.py` |
| `engines.py` | Script | `ask`: the same questions to several engines, through one visible Chrome window (a tab per engine, side by side) without an account, or an API (the engine's own key, else OpenRouter) when the user stored a key: ChatGPT stays in the browser unless `--api chatgpt` → `chatgpt.json` and `moteurs/*.json`; the user solves the human checks and accepts the terms; `list`: how each engine would be asked; self-test: `python3 skills/geo-audit/scripts/test_engines.py` |
| `keys.py` | Script | Optional API keys (one per provider, or one OpenRouter key): typed by the user in a Terminal, hidden, kept in the macOS keychain with no trusted application; needs a terminal; never prints a key; self-test: `python3 skills/geo-audit/scripts/test_keys.py` |
| `assemble.py` | Script | Audit folder (`page.json`, `score.json`, `findings.json` per page, `domain.json`, `claude.json`, engine files) + `editorial.json` written by Claude → `report.json`, with the global score and whether each engine cites the site; self-test: `python3 skills/geo-audit/scripts/test_assemble.py` |
| `suivi.py` | Script | Live dashboard of an audit: a local server on 127.0.0.1 whose page reads the audit folder every 2 s (steps, stream of events, live score and citations, pages, findings, the "À toi" alert when a browser tab waits for the user); stops after 15 minutes without a visit; `~/.osho-geo/habillage/suivi.css`, if the user wrote one, restyles it; self-test: `python3 skills/geo-audit/scripts/test_suivi.py` |
| `render.py` | Script | `report.json` → `rapport.html` with collapsible proofs, and `rapport.pdf` through headless Chrome; self-test: `python3 skills/geo-audit/scripts/test_render.py` |
| `aaron/` | Scripts | aaron's connectors (`onpage`, `schema_lint`, `robots`, `sitemap`, `kg`) and `rubric-score.py`, unchanged except `robots.py` (search and user-fetch AI bots added to its list); self-test: `python3 skills/geo-audit/scripts/test_vendor.py` |

## Adding a skill

1. Create `plugins/<plugin>/skills/<skill-name>/SKILL.md` with `name` and `description` frontmatter ([Agent Skills format](https://code.claude.com/docs/en/skills)).
2. Put helper scripts in `plugins/<plugin>/skills/<skill-name>/scripts/`.
3. Bump `version` in `plugins/<plugin>/.claude-plugin/plugin.json`.
4. Add a row to this file.
