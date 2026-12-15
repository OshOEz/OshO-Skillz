# Connecteurs Ahrefs et Semrush

**Non testé** : cette partie n'a encore servi avec aucun compte Ahrefs ou Semrush. La suivre avec prudence et signaler dans le rapport ce qui n'a pas marché.

## Détecter

Un connecteur est présent quand un outil disponible dans la session a un nom qui contient `ahrefs` ou `semrush` (casse ignorée), par exemple `mcp__ahrefs__…`. Regarder la liste des outils, puis les outils différés avec `ToolSearch` (requêtes `ahrefs` et `semrush`).

## Absent : demander une fois

Demander une seule fois : « Aucun connecteur Ahrefs ou Semrush n'est branché : l'autorité du domaine sera décrite sans note. Veux-tu en brancher un avant de continuer ? » Adresses, d'après `CONNECTORS.md` d'aaron-marketing-skills :

| Outil | Adresse du serveur MCP | Accès |
|---|---|---|
| Ahrefs | `https://api.ahrefs.com/mcp/mcp` | clé d'API avec la portée MCP (abonnement Lite ou plus) |
| Semrush | `https://mcp.semrush.com/v1/mcp` | OAuth, ou en-tête `Authorization: Apikey <clé>` (abonnement) |

Exemple : `claude mcp add --transport http semrush https://mcp.semrush.com/v1/mcp`, puis relancer Claude Code et l'audit. Si l'utilisateur ne veut pas, ou ne répond pas, continuer sans connecteur. Ne jamais redemander pendant l'audit.

## Présent : noter l'autorité (grille CITE)

1. Demander à l'utilisateur, en une question, les deux éléments de contexte que le calculateur exige :
   - `peer_cohort` : le groupe de sites comparables (ex. « artisans de l'isolation en Bretagne, 10 à 50 salariés ») ;
   - `entity_stage` : le stade de l'entreprise (ex. `startup`, `établie`, `leader`).
2. Lire `references/aaron/cite-domain-rating.md`. Interroger le connecteur pour le domaine audité seulement (domaines référents, qualité des liens, mots-clés, trafic estimé). N'envoyer au connecteur que le domaine, jamais la liste des pages.
3. `mkdir -p "$A/authority"`, puis écrire `$A/authority/run.json` avec l'outil Write, au format de `references/aaron/audit-run.schema.json` :
   - `framework` : `CITE` ; `profile` : le type de domaine (`product-service`, `content-publisher`, `ecommerce`, `community-ugc`, `tool-utility`, `authority-institutional`, ou `default`) ;
   - `context` : `peer_cohort`, `market` (`fr` par défaut), `entity_stage`, `domain_type` (même valeur que `profile`, sauf `default` : alors un des types ci-dessus) ;
   - les 40 critères, chacun `pass`, `partial`, `fail`, `unknown` (avec `reason`) ou `na` (seulement C05, C06, C07, E09) ; un critère observé porte `evidence` (`type` `measured` pour une donnée du connecteur, `source` le nom de l'outil et du rapport, `observed_at` la date du jour, `confidence`).
4. `if python3 "$G/scripts/score.py" page "$A/authority/run.json" > "$A/authority/score.tmp"; then mv "$A/authority/score.tmp" "$A/authority/score.json"; else rm -f "$A/authority/score.tmp"; fi`
   - Code 1 avec `missing criteria: …` : lister les 40 critères, puis relancer.
   - Code 1 avec « un critère bloquant doit être observé » : T03, T05 ou T09 n'ont pas pu être observés (T09 demande l'accès à la Search Console du site). Pas de note d'autorité : `score` vaut `null`, et la ligne « Note d'autorité impossible » de `references/limites.md` va dans `$A/limites.txt`.
5. Écrire `$A/authority/authority.json` avec l'outil Write (`geo-rapport` le reprend tel quel dans `editorial.json`) : `connector` = `Ahrefs` ou `Semrush`, `score` = la valeur `score` de `$A/authority/score.json` (un nombre, ou `null`), `findings` = un constat par critère `partial` ou `fail`, au format de `references/constats.md`, `evidence_type` `mesuré`.
