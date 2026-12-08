# Test de citation

Mesure simple : quand on pose à un moteur de réponse les questions des clients du site, le domaine figure-t-il dans les sources ?

## Avec un outil de recherche web

L'outil s'appelle `WebSearch`. S'il n'est pas dans la liste des outils, le chercher une fois avec `ToolSearch` (`select:WebSearch`). Introuvable : voir plus bas.

1. **Tirer 10 à 20 questions** des pages auditées : celles qu'un client poserait avant d'acheter ou de choisir (prix, délais, différences entre options, démarches, aides, zone desservie). Formulées comme un client les tape, en français si le site est en français. Jamais le nom de la marque, jamais d'URL : le test mesure si le site ressort sans qu'on le nomme.
2. **Les faire corriger** par l'utilisateur : lui montrer la liste numérotée, demander « Ces questions te vont ? Corrige, retire ou ajoute ». Ne poser que la liste qu'il a validée.
3. **Les poser** une par une avec `WebSearch`, sans filtre de domaine. Noter les URL des sources renvoyées.
4. **Noter** `cited: true` quand une source a pour hôte le domaine audité (avec ou sans `www.`, sous-domaines compris).

Résultat, dans `editorial.json` (étape 9 du skill) :

```json
"citation_test": {"engine": "Claude (recherche web)", "questions": [
  {"question": "Combien coûte l'isolation des combles ?", "cited": false, "sources": ["https://…"]}]}
```

Limites à ajouter dans `limits` du rapport, telles quelles :

- « Test de citation : un seul moteur interrogé (la recherche web de Claude). »
- « Test de citation : recherche faite depuis les États-Unis, les résultats peuvent différer en France. »
- « Test de citation : une seule passe ; les réponses des moteurs varient d'une fois à l'autre. »

## Sans outil de recherche web

Ne pas poser les questions autrement (pas de navigateur, pas d'autre service). Mettre `"citation_test": {"engine": "", "questions": []}` : le rapport affiche la section « non mesuré ». Ajouter dans `limits` : « Test de citation non mesuré : aucun outil de recherche web disponible. »
