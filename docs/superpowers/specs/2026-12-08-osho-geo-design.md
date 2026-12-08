# Skill d'audit GEO — conception

Date : 2026-12-08. Statut : validé par Robin le 2026-12-08 (page de revue, puis choix d'organisation dans la conversation).

## Intention

Robin audite la visibilité de sites clients dans les moteurs de réponse IA (GEO). Cinq skills publics existent ; aucun n'est bon partout (analyse du 2026-12-08, résumée en annexe). Le skill assemble leurs meilleures parties, corrige leurs erreurs et sort un rapport présentable à un client.

## Buts

1. Auditer une liste d'URL, ou un site complet par échantillon.
2. Reprendre l'intelligence existante (grilles, scripts, règles) sans en écrire de nouvelle.
3. Corriger les erreurs connues des dépôts sources (liste plus bas).
4. Produire un rapport au style de geo-seo-claude, publié en artefact et imprimable en PDF.
5. Fonctionner sans aucune clé API de fournisseur IA : Claude Code fait les jugements.

## Hors périmètre

- Mesurer les citations dans ChatGPT, Gemini, Perplexity (demande leurs API).
- Le CRM, les propositions commerciales et les estimations en $ de geo-seo-claude.
- Le SEO classique hors GEO (Core Web Vitals, liens cassés, hreflang).
- Le suivi dans le temps (historique, tendances).

## À éviter absolument

- Un chiffre ou une étude cités sans source vérifiable dans le rapport client.
- Une note qui paraît mesurée alors qu'elle est jugée : chaque constat dit s'il est mesuré par script ou jugé par Claude.
- Envoyer les URL du client à un service tiers non choisi par l'utilisateur (donc pas d'API AY Rank).
- Un skill qui échoue quand Ahrefs, Semrush ou l'artefact manquent.

## Contraintes

- Scripts en Python standard, sans `pip install` (les scripts d'aaron le sont déjà).
- Dépôt public : aucun nom de client, aucun chemin personnel, aucun résultat d'audit dans les fichiers suivis (`make ci` le vérifie).
- Licences : geo-seo-claude et ayrank en MIT, aaron en Apache-2.0. Tout le contenu repris est copié dans le plugin avec mention, y compris celui d'aaron : Robin ne veut dépendre d'aucun dépôt tiers. Un fichier `NOTICE` cite chaque source, sa licence, son commit, chaque fichier repris et ses modifications ; le texte de la licence Apache-2.0 est joint, et chaque fichier modifié porte un en-tête qui le dit. Rien n'est repris de SNLabat (pas de licence).
- Rapport et consignes en français. Les pages auditées peuvent être en français ou en anglais.

## Approches

1. **Plugin autonome qui copie les fichiers choisis (retenue).** Un `SKILL.md` court enchaîne des scripts repris tels quels. Autonome, corrigeable, lisible.
2. Installer les trois plugins et les appeler depuis un skill chapeau. Écarté : garde leurs erreurs, dépend de trois installations.
3. Partir d'un fork de geo-seo-claude. Écarté : son score et ses chiffres sont la partie la plus faible.

Robin a validé l'approche 1 le 2026-12-08. Figer aaron par un fichier de verrou et le cloner au premier lancement, comme Mantis, a été proposé puis écarté par Robin : le contenu est copié, pour ne dépendre d'aucun dépôt tiers. C'est une exception à la règle « référencer, ne pas copier » de `docs/decisions.md`, à y inscrire.

## Déroulé du skill

1. **Entrée.** L'utilisateur donne des URL ou un site.
   - Site : `sitemap.py` (aaron) liste les pages ; le skill les regroupe par type (accueil, services ou produits, articles, à propos, contact, autres) d'après le chemin de l'URL, propose 1 à 3 pages par type, et annonce une durée estimée pour l'échantillon et pour le site entier. L'utilisateur choisit.
2. **Connecteurs optionnels.** Le skill regarde si des outils MCP Ahrefs ou Semrush sont présents. Sinon il demande une fois si l'utilisateur veut en brancher un (adresses dans `CONNECTORS.md` d'aaron), et continue sans.
3. **Contrôles par script, par page** (mesurés) :
   - `onpage.py`, `schema_lint.py` (aaron) : title, titres, JSON-LD, balises robots.
   - `robots.py` (aaron) : accès des robots IA, une fois par domaine.
   - `check_page.py` (ayrank) : mots entre le h1 et le premier h2, FAQPage, tableaux.
   - `citability_scorer.py` (geo-seo-claude) : citabilité des passages.
   - Rendu JS : comparaison HTML brut contre contenu rendu, selon la méthode du `technical-seo-checker` d'aaron.
4. **Grille CORE-EEAT** (aaron, 80 critères, pondération par type de page) : Claude juge chaque critère sur la page lue, avec preuve ; `rubric-score.py` calcule la note.
5. **Autorité du domaine** (grille CITE d'aaron), une fois par domaine : critères gratuits par `kg.py` (Wikidata) et les contrôles ci-dessus ; critères Ahrefs ou Semrush seulement si un connecteur est là. Marqué « non testé » dans le skill tant qu'aucun compte n'a servi à le vérifier.
6. **Test de citation par Claude.** Le skill propose 10 à 20 questions métier tirées des pages, l'utilisateur les corrige, puis WebSearch les pose et le skill note si le domaine ressort. Présenté comme un seul moteur, avec la limite géographique de l'outil.
7. **Rapport.** Une page HTML autonome au style de geo-seo-claude (`geo-report-style.css`, structure de `geo-report-template.html`), publiée en artefact ; PDF par l'impression du navigateur. Sans connecteur d'artefact, le fichier HTML reste en local.

## Contenu du rapport

Couverture avec note globale ; synthèse ; tableau des pages auditées avec leur note ; accès des robots IA ; par page : note par dimension, constats triés par gravité avec preuve, correctif concret (réécriture ou JSON-LD prêt à coller, modèles `schema/*.json` de geo-seo-claude) ; autorité du domaine ; test de citation ; plan d'action priorisé ; méthode et limites (ce qui est mesuré, jugé, non mesuré).

## Corrections apportées aux sources

| Source | Erreur | Correction |
|---|---|---|
| geo-seo-claude | GPTBot donné comme robot de ChatGPT Search | Table d'ayrank : robots d'entraînement et robots de recherche séparés |
| geo-seo-claude | llms.txt absent classé « High » | Information, en dernier (règle d'ayrank et d'aaron) |
| geo-seo-claude | Chiffres attribués à tort (134-167 mots, « 2.1x ») et gains en $ | Supprimés |
| geo-seo-claude | Scorer : tournures anglaises seulement, bonus de paragraphes jamais actif, noms propres surcomptés | Tournures françaises ajoutées, deux bugs corrigés |
| geo-seo-claude | Pondérations différentes entre audit et rapport | Une seule note, celle de `rubric-score.py` |
| aaron | `robots.py` ignore OAI-SearchBot, Claude-SearchBot, ChatGPT-User | Ajoutés |
| aaron | Un critère « unknown » bloque toute la note | Voir le choix 2 : hors note, listé, couverture affichée |
| aaron, SNLabat | Schema FAQ présenté comme levier prioritaire | Gardé comme aide à la lecture machine, sans promesse de résultat enrichi |

## Choix arrêtés

Les choix 1, 3, 4 et 10 ont été confirmés par Robin sur la page de revue (le 1 par défaut, sa réponse étant vide) ; les autres sont de Claude.

1. **Note en couverture** : moyenne des notes CORE-EEAT des pages notées. L'autorité du domaine (CITE) et la citabilité des passages sont affichées à part et n'entrent pas dans cette note.
2. **Critères non observables** : tout critère que ni la page, ni un script, ni un connecteur présent ne permet d'observer est déclaré hors note et listé dans « non mesuré ». La note s'affiche avec son taux de couverture (ex. « 68/100 sur 71 critères sur 80 »).
3. **Critères bloquants (vetos d'aaron)** : gardés. Un veto plafonne la note à 59 et apparaît en constat critique ; deux vetos affichent « bloquant » à la place de la note.
4. **Type de page** : accueil et pages de service utilisent le profil `landing-page` ; les articles leur profil de contenu. Les pages à propos et contact ne reçoivent pas la grille de 80 critères : contrôles par script seulement, et elles servent de preuve pour les critères de confiance du domaine.
5. **Rendu JS** : heuristique sur le HTML brut seulement (détection SSR de `fetch_page.py` de geo-seo-claude, portée en Python standard). Pas de Firecrawl ni de Playwright. Marqué « indice », pas « mesure ».
6. **Autorité du domaine sans connecteur** : constats seulement, pas de note. Avec Ahrefs ou Semrush : note CITE, après avoir demandé à l'utilisateur les deux éléments de contexte que le calculateur exige (`peer_cohort`, `entity_stage`).
7. **Scorer de citabilité** : la logique est gardée, y compris la bande de longueur, mais sans l'attribution à une étude. Son résultat est présenté comme un indicateur heuristique par passage, pas comme une note de page.
8. **Installation** : plugin `osho-geo` de la marketplace OshO-Skillz (voir Organisation). Les scripts se résolvent depuis le dossier du skill.
9. **amazing-seo** : aucun fichier repris ; il sort du `NOTICE`.
10. **Modèle** : le développement se fait par sous-agents Opus 5.5 (demande de Robin). L'audit d'une page est fait par l'agent `geo-page-auditor`, qui déclare le modèle Opus.

## Laissé au constructeur

- Porter `citability_scorer.py` de `requests`/`bs4` vers Python standard ; copier `_http.py` et `_loader.py` avec les scripts d'aaron ; remplacer l'import Google Fonts du CSS par des polices système.

- Le découpage exact des fichiers et le nom des commandes.
- La façon de passer les résultats des scripts au rapport (JSON intermédiaire).
- Les motifs d'URL pour classer les pages par type.
- La formule d'estimation de durée.
- Le parallélisme (sous-agents par page ou séquentiel).

## Organisation dans OshO-Skillz

Plugin à part, comme `osho-mantis` et `osho-whats-up`, pour qu'il s'installe sans les hooks personnels d'`osho-core`.

```
plugins/osho-geo/
  .claude-plugin/plugin.json
  NOTICE, LICENSE-APACHE-2.0
  agents/geo-page-auditor.md        audit d'une page, modèle Opus
  skills/geo-audit/
    SKILL.md                        entrée, échantillon, audit, rapport
    references/                     grille et catalogue d'aaron, table des robots IA, limites
    scripts/                        scripts repris ou adaptés, avec leurs test_*.py
    assets/                         gabarit et CSS du rapport
```

À toucher ailleurs : `.claude-plugin/marketplace.json`, `bootstrap/steps/60-plugins`, `README.md`, `docs/skills.md`, `docs/decisions.md`.

Les audits s'écrivent dans `osho-geo/audit-<domaine>-<date>/` du dossier courant, jamais dans ce dépôt.

## Test

- Test de bout en bout sur une page réelle en français avant livraison ; les deux bugs du scorer ont chacun un test. `make ci` reste vert.
- Non testé à la livraison : la partie Ahrefs et Semrush.

## Annexe : notes de l'analyse

aaron 6/10 (grille la plus rigoureuse), amazing-seo 6/10 (seul à mesurer les citations, par API), ayrank 5/10 (le plus juste techniquement), geo-seo-claude 4,5/10 (beau rapport, fond fragile), SNLabat 3/10.
