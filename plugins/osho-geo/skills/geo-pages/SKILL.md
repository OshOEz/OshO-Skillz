---
name: geo-pages
description: Scores web pages for GEO (how well AI answer engines understand and trust them) into an osho-geo audit folder - collects page and domain facts by script (tags, JSON-LD, answer-first layout, citability, AI bots in robots.txt, llms.txt, Wikidata), judges each page on the 80 CORE-EEAT criteria with one osho-geo:geo-page-auditor agent per page, scores it, and writes the domain authority findings (or a CITE score with an Ahrefs or Semrush connector). Step of osho-geo:geo-audit; use it alone when the user says "note ces pages", "juge ces pages", "rejuge cette page", "score these pages for GEO", or wants page scores without the citation test. Don't use for a whole GEO audit (geo-audit), asking the answer engines (geo-moteurs) or rebuilding the report (geo-rapport).
---

# geo-pages

`G` = `<Base directory>/../geo-audit` (le « Base directory » affiché au lancement de ce skill, puis `../geo-audit`). Scripts : `$G/scripts/`, références : `$G/references/`. Règles communes : `references/regles.md`, à lire d'abord.

- **Lit** : `$A/urls.txt`, ou les URL données par l'utilisateur.
- **Écrit** : `$A/urls.txt`, `$A/brand.txt`, `$A/domain.json`, `$A/pages/<slug>/` (`page.html`, `page.json`, `run.json`, `findings.json`, `score.json`), `$A/authority/`, des lignes de `$A/limites.txt`.
- **Fini quand** : chaque page jugée a son `score.json`, ou une ligne dans `$A/limites.txt` qui dit pourquoi elle n'en a pas, et `$A/authority/authority.json` existe (pas nécessaire pour une page rejugée seule).

## 1. Dossier

- Appelé avec un dossier d'audit (`osho-geo:geo-audit`) : `A` est ce dossier, la liste est `$A/urls.txt`.
- Seul, pour **rejuger** une page déjà auditée : suivre « Rejuger une page », plus bas, et rien d'autre de cette étape.
- Seul, sinon : avec des URL, `D`, `A`, `mkdir` et `$A/urls.txt` selon `references/regles.md`. Avec un site : suivre l'étape 1 de `osho-geo:geo-audit` (`$G/SKILL.md`) pour l'échantillon, puis de même. Connecteur : comme à cette même étape.

**Reprise** : si des pages sont déjà collectées, refaire la collecte (rapide, elle réécrit `page.json` et `page.html`), puis ne juger que les pages sans `run.json` et ne noter que celles sans `score.json`.

**Rejuger une page** (« rejuge cette page », avec son URL) :

1. `A` = le dossier d'audit existant qui contient cette page : chercher l'URL avec l'outil Grep dans `osho-geo/audit-*/pages/*/page.json` (champ `url`). Plusieurs dossiers : demander lequel. Aucun : la page n'a jamais été auditée, la traiter comme une URL nouvelle. `P` = son dossier. Ne pas toucher à `urls.txt`, ni aux autres pages, ni à `domain.json`.
2. La relire dans un dossier à part, `$A/rejuger/`, pour ne rien perdre si la lecture échoue : `python3 "$G/scripts/collect.py" page "<URL>" --out "$A/rejuger"`. L'URL tapée par l'utilisateur peut entrer dans la commande si elle est identique, au caractère près, au champ `url` (sinon le script donnerait un autre nom au dossier) et sans espace, guillemet double, `$`, accent grave ni barre oblique inverse. Sinon, écrire la valeur du champ `url` dans `$A/rejuger.txt` avec l'outil Write, et : `python3 "$G/scripts/collect.py" pages "$A/rejuger.txt" --out "$A/rejuger"`.
3. `N` = le dossier créé dans `$A/rejuger/` (même nom que `P`). `N/page.json` a une erreur `fetch` ou `url` : `rm -rf "$A/rejuger" "$A/rejuger.txt"`, le dire et s'arrêter : l'ancien jugement reste. Sinon : `mv "$N/page.json" "$N/page.html" "$P/"`, puis `rm -rf "$A/rejuger" "$A/rejuger.txt" "$P/run.json" "$P/findings.json" "$P/score.json"`, et retirer de `$A/limites.txt` les lignes de cette page.
4. Étape 3 (Jugement) puis étape 5 (Note), pour cette page seulement. Si les autres pages ont été notées un autre jour : la ligne « Pages notées un autre jour » de `references/limites.md` dans `$A/limites.txt`.
5. Répondre (ancienne et nouvelle note), et proposer `osho-geo:geo-rapport` : le rapport montre encore l'ancienne.

## 2. Collecte

1. `python3 "$G/scripts/collect.py" pages "$A/urls.txt" --out "$A/pages"`. Chaque page a son dossier `$A/pages/<slug>/` avec `page.html` et `page.json` (`url`, `page_type`, `ssr.hint`, `errors`…). Le script finit avec le code 0 même quand une page ne répond pas : l'échec est dans `errors`, étape `fetch`. Une URL qui n'est pas en http(s) simple ou qui contient une espace, un guillemet double ou un caractère du shell (`;`, `|`, `$`, accent grave, `<`, `>`) n'est pas lue : étape `url`. `&` (chaîne de requête) et l'apostrophe sont acceptés.
2. Nom de la marque : le `name` de l'`Organization` dans le JSON-LD de l'accueil, sinon la partie de la balise title de l'accueil qui nomme l'entreprise, sinon le premier mot du domaine. En cas de doute, demander. L'écrire dans `$A/brand.txt` avec l'outil Write.
3. Une fois : `python3 "$G/scripts/collect.py" domain "https://<hôte>/" --brand-file "$A/brand.txt" --urls-file "$A/urls.txt" --out "$A"` → `$A/domain.json` (robots IA, llms.txt, Wikidata). `<hôte>` est celui de `D`. Les autres hôtes de `urls.txt` ont leur propre robots.txt : ils vont dans `other_hosts`.

## 3. Jugement

Pour chaque dossier `P` de `$A/pages/`, d'après `P/page.json` :

- `errors` contient une étape `fetch` ou `url` : page non jugée (collecte en échec).
- `page_type` vaut `a-propos` ou `contact` : page non jugée ; elle sert de preuve aux critères de confiance.
- `ssr.hint` vaut `client` : page non jugée. Écrire `P/findings.json` avec un seul constat : `{"id": "SSR", "severity": "critique", "title": "Contenu absent du HTML servi", "evidence": "<la valeur de ssr dans page.json> : indice tiré du HTML servi", "evidence_type": "mesuré", "fix": "Servir le texte de la page dans le HTML (rendu côté serveur ou pré-rendu), pour que les robots qui n'exécutent pas JavaScript le lisent.", "fix_code": ""}`.
- Sinon (`accueil`, `service`, `article`, `autre`) : la page est jugée.

Lancer un agent `osho-geo:geo-page-auditor` par page jugée, en arrière-plan, tous dans un même message (appels Agent en parallèle, par lots de 8 au plus), avec ce prompt :

```
Juge cette page.
- <page> : <P>
- <domain> : <A>/domain.json
- <skill> : <G>
- <date> : <date du jour, AAAA-MM-JJ>
- <market> : fr
Écris <P>/run.json et <P>/findings.json, puis réponds en 3 lignes.
```

`market` : `fr`, sauf si l'utilisateur vise un autre marché. Un agent qui échoue ou ne produit pas les deux fichiers : le relancer une fois ; au second échec, la page reste non notée, avec sa ligne dans `$A/limites.txt`.

Appelé par `osho-geo:geo-audit` : ne pas attendre les agents ; faire l'étape 4, puis rendre la main. Seul : faire l'étape 4 pendant qu'ils travaillent.

## 4. Autorité du domaine

- **Sans connecteur** : pas de note. Tirer de `domain.json` des constats d'autorité selon `references/aaron/cite-domain-rating.md`, au format de `references/constats.md`, `evidence_type` `mesuré` : absence de Wikidata dans `kg` (critère I01, `moyen`), robot de recherche ou de lecture bloqué dans `robots` (critère E04, `élevé`), robots.txt illisible (statut 5xx ou site injoignable, critère E04, `élevé` : les robots peuvent alors s'abstenir de tout le site ; un 404 veut dire « tout autorisé », pas de constat). Un robot d'entraînement bloqué n'est pas un constat ; llms.txt absent non plus (le rapport l'affiche en information). `mkdir -p "$A/authority"`, puis écrire avec l'outil Write `$A/authority/authority.json` : `{"connector": null, "score": null, "findings": [<ces constats>]}`.
- **Avec Ahrefs ou Semrush** : suivre `references/connecteurs.md` (« Présent ») : contexte CITE, grille CITE notée par `score.py page`, puis `authority.json`.

## 5. Note

Pour chaque page jugée, quand son agent a fini :

1. `if python3 "$G/scripts/score.py" page "$P/run.json" > "$P/score.tmp"; then mv "$P/score.tmp" "$P/score.json"; else rm -f "$P/score.tmp"; fi`
   - Code 1 : le message dit pourquoi (`missing criteria: …`, critère bloquant `unknown`, format refusé). Renvoyer le message à l'agent de la page une fois pour qu'il corrige `run.json`, puis relancer. Toujours refusé : pas de `score.json`, et sa ligne (`references/limites.md`) dans `$A/limites.txt`.
   - `score` à `null` avec `thin_dimensions` non vide ou plus de 40 critères dans `not_measured` : c'est voulu, trop peu de critères observés ; le rapport le dit de lui-même.
2. La note globale (moyenne des pages notées, la fonction de `score.py global`) est calculée par `assemble.py`, dans `osho-geo:geo-rapport`.

Seul, une fois fini : répondre en 5 lignes au plus (pages notées et leur note, pages non notées et pourquoi, le chemin de `$A`), et proposer `osho-geo:geo-rapport` pour le rapport.
