# Test de citation : les questions, et Claude

Les autres moteurs sont décrits dans `references/moteurs.md` ; les questions sont les mêmes.

Mesure simple : quand on pose à un moteur de réponse les questions des clients du site, une page auditée, ou à défaut le domaine, figure-t-elle dans les sources ?

## Avec un outil de recherche web

L'outil s'appelle `WebSearch`. S'il n'est pas dans la liste des outils, le chercher une fois avec `ToolSearch` (`select:WebSearch`). Introuvable : voir plus bas.

1. **Tirer 10 à 20 questions** des pages auditées : celles qu'un client poserait avant d'acheter ou de choisir (prix, délais, différences entre options, démarches, aides, zone desservie). Formulées comme un client les tape, en français si le site est en français. Jamais le nom de la marque, jamais d'URL : le test mesure si le site ressort sans qu'on le nomme.
2. **Les faire valider** par l'utilisateur avant toute recherche : lui montrer la liste numérotée, demander « Ces questions te vont ? Corrige, retire ou ajoute ». Ne poser que la liste qu'il a validée.
3. **Les poser** une par une avec `WebSearch`, sans filtre de domaine. Garder toutes les URL des sources renvoyées, dans l'ordre, sans en retirer. Plus de 10 questions : les répartir entre recherches envoyées en parallèle. Réécrire `$A/claude.json` (outil Write) après chaque lot : le tableau de bord suit ainsi l'avancement.
4. **Ne pas juger** si le site est cité : `assemble.py` le calcule pour chaque question à partir des sources et l'écrit dans `cited` de `report.json` : `page auditée` (une source est l'une des URL auditées, sans barre finale ni fragment), `domaine` (même hôte, `www.` ignoré), `sous-domaine` (hôte qui finit par `.<domaine>`), `non`. Le rapport donne le total : pages auditées citées, et site cité (page auditée, domaine ou sous-domaine). Une URL auditée compte aussi sous son adresse finale après redirection.

Résultat, dans `$A/claude.json` : une entrée par question posée, la question recopiée de `$A/questions.txt`, `sources` la liste des URL, sans `cited`. `assemble.py` en fait le `citation_test` du rapport (moteur « Claude (recherche web) ») ; `editorial.json` n'en dit rien.

```json
[{"question": "Combien coûte l'isolation des combles ?", "sources": ["https://exemple.fr/…"]}]
```

Limites à ajouter dans `limits` du rapport, telles quelles :

- Sans aucun autre moteur : « Test de citation : un seul moteur interrogé (la recherche web de Claude). »
- « Test de citation, Claude : recherche faite depuis les États-Unis, les résultats peuvent différer en France. »
- « Test de citation : une seule passe ; les réponses des moteurs varient d'une fois à l'autre. »

## Sans outil de recherche web

Ne pas poser les questions autrement (pas de navigateur, pas d'autre service). Pas de `claude.json` ; dans `editorial.json`, mettre `"citation_test": {"engine": "", "questions": []}` : si aucun autre moteur n'a répondu non plus, le rapport affiche la section « non mesuré ». Ajouter dans `$A/limites.txt` : « Test de citation non mesuré : aucun outil de recherche web disponible. »
