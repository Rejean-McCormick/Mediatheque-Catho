# KatholiK Latin Mesh — Textométrie v0.2.0

Extension additive de la base existante `thematic-local-la.sqlite`, dans `01_DB` de la Médiathèque. Les tables `metadata`, `documents`, `rules`, `postings` et les fichiers originaux ne sont pas réécrits. Les nouvelles tables commencent par `stat_`. Ne pas exécuter deux compilations en parallèle; fermer les autres processus d'écriture. Sauvegarder la base avant modification si nécessaire. L'archive inclut `mesh.py` et `test_mesh.py` du correctif v0.1.1, sans changement de l'algorithme ni de l'identité de l'index. Python standard, SQLite, PS7; SciPy facultatif pour la spécificité.

## Commandes

```powershell
Set-Location 'C:\mycode\KatholiK\Corpus_Catholicum'
.\Run-LatinStats.ps1 -Command Test
.\Run-LatinStats.ps1 -Command Build -NonCommercialResearch
.\Run-LatinStats.ps1 -Command Query -Target 'lemma:veritas' -Sort count -NonCommercialResearch
.\Run-LatinStats.ps1 -Command Query -Target 'lemma:veritas' -Minimum 5 -PeakMin 3 -Sort peak -NonCommercialResearch
.\Run-LatinStats.ps1 -Command Query -Target 'lemma:veritas' -Minimum 10 -Coverage 0.5 -Sort coverage -NonCommercialResearch
.\Run-LatinStats.ps1 -Command Query -Target 'notion:immaculate-conception' -Sort count -NonCommercialResearch
# Remplacer 1 par le doc numérique de search.csv
.\Run-LatinStats.ps1 -Command Detail -Target 'lemma:veritas' -Doc 1 -NonCommercialResearch
.\Run-LatinStats.ps1 -Command Forms -NonCommercialResearch
```

`Build` relit chaque objet une seule fois pour vérifier SHA-256 et retrouver les limites de mots; décode les postings existants. Pas de nouvelle reconnaissance GF ni réseau. `-MaxDocs` permet un essai ou un lot. Chaque document est validé en transaction; reprendre avec la même commande. Une interruption avant la consolidation finale ne permet pas de requêter des agrégats périmés. `Status` affiche la progression. `Query` ne lit pas les textes; `Detail` vérifie le SHA et extrait localement les formes réelles. Les résultats et limites de recherche s'affichent dans la console.

## Définitions et limites

- Une occurrence statistique = une position de début de mot distincte pour une cible, même poids pour toutes les inflexions. Plusieurs règles pour une cible au même début comptent une fois. Une expression peut partager un début avec un mot; les deux spans sont préservés dans Detail mais comptent une fois pour cette cible. Les thèmes et notions ne s'additionnent pas; chaque lemme ambigu est un candidat, non une identification certaine. Les 81 clés ambiguës observées dans la banque sont signalées via `ambiguous` pour les lemmes. Les expressions sans lemme ne sont pas arbitrairement décomposées.
- `stat_forms`: formes originales exactes (casse, accents) aux positions de mots simples déjà détectés par la banque, dédupliquées par position; **pas** le vocabulaire intégral. Le fichier `latin-vocabulary.csv.gz` produit par l'import initial est le vocabulaire normalisé global de ce corpus, non un index positionnel de tous les mots.
- Densité = 1000 * n / nombre total de mots. Couverture = blocs de 200 mots contenant au moins un début / nombre de blocs, y compris le dernier partiel. `sections` = nombre de segments de 1000 mots occupés. DP = 0,5 * somme des différences absolues entre les proportions observées et les proportions de longueur, y compris les blocs sans occurrences. DP proche de zéro indique une répartition proportionnelle aux longueurs, pas nécessairement un thème essentiel. Pics glissants exacts sur les débuts de mots, de 50, 200 et 1000 mots (ou moins si document court); `at*` est l'indice du premier token de la fenêtre, zéro-based. Les segments fixes sont synthétiques; aucun chapitre original n'est inventé. Les séparateurs de paragraphes (lignes vides) sont interprétés à la demande et ne garantissent pas une structure éditoriale authentique. Les fichiers du corpus ne sont pas nécessairement des œuvres uniques.
- Percentiles nearest-rank, zéros des documents sans résultat inclus sauf DP (non défini sans occurrence). Les percentiles de pics sont normalisés par 1000 mots. Les seuils dans les commandes sont illustratifs, pas validés sémantiquement. `-Coverage` est une fraction 0..1. `-PeakMin` est un nombre de débuts dans la fenêtre 200 mots; `-Sort peak` classe par densité du pic, pas seulement nombre.
- Cooccurrences: paires de thèmes universels (pas les notions) présentes dans un même bloc fixe de 200 mots, avec au moins deux positions de début distinctes; une seule position associée aux deux ne suffit pas. Des expressions qui se chevauchent mais commencent différemment peuvent contribuer. La mesure est symétrique, en nombre de blocs, et le lift descriptif utilise les marges de présence des thèmes. Ce n'est ni la statistique exacte de TXM ni une relation doctrinale. Les paires sont stockées sous forme binaire compacte par document pour reprise, puis agrégées.
- Spécificité facultative (`-Specificity` avec SciPy installé dans le même Python): signe de l'écart à l'attendu, multiplié par -log10 de la probabilité de queue hypergéométrique inclusive. Calcul sur les résultats sélectionnés seulement, non utilisé pour le tri. Le modèle porte sur des positions de début marquées; ce n'est pas une validation du sens ou une preuve d'indépendance. SciPy peut renvoyer une valeur infinie dans des cas extrêmes; ce n'est pas une certitude. Aucun score TXM à l'identique n'est revendiqué. Pour un essai, sélectionner peu de résultats (`-Limit 10`).
- Agrégats dans SQLite, compteurs par bloc compressés, calcul à la demande des concordances. Pas de duplication des postings, mais volume supplémentaire et performance réelle à mesurer sur le poste. Les sections authentiques/metadata auteur-œuvre et l'intégration native de la GUI restent à faire. La compilation et le classement ne nécessitent pas de LLM.

## Diagnostic à partager

`04_EXPORTS/thematic-local-la/textometry/` : `report.json`, `targets.csv`, `distributions.csv`, `cooccurrences.csv`, `errors.csv`. `search.csv` est un export local de recherche. Ne pas transmettre les fichiers `local-detail/` qui contiennent des formes originales et chemins locaux, ni la base, ni les objets. Ne redistribuer aucun texte; vérifier les conditions de la source avant toute diffusion d'agrégats.

## Références techniques examinées dans le snapshot TXM fourni

- `bundles/org.txm.lexicaltable.core/src/org/txm/lexicaltable/core/functions/LexicalTable.java`, lignes 540–567 : marges et catégorie de reste.
- `bundles/org.txm.specificities.core/src/org/txm/specificities/core/statsengine/r/function/SpecificitiesR.java`, lignes 108–146 : appels `textometry::specificities`.
- `bundles/org.txm.progression.core/src/org/txm/progression/core/functions/Progression.java`, lignes 402–429 et 439–475 : positions de matches.
- `bundles/org.txm.cooccurrence.core/src/org/txm/cooccurrence/core/functions/CooccurrenceZone.java`, lignes 447–565 : contexte, distance et déduplication par position.
- `PartitionIndex.java`, `StructuredPartition.java`, `Concordance.java` : séparation des index par partition, propriétés structurelles, présentation du contexte.

Implémentation indépendante des méthodes mathématiques usuelles; aucun code TXM ni paquet R redistribué dans cette archive. Les tests locaux ne constituent pas une validation comparative TXM. Tests Linux sur corpus synthétique; compilation intégrale Windows non exécutée ici.
