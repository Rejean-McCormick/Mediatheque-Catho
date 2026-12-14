# CatholicCorpus latin — premier lot massif, 0.1

Additif indépendant du scraper anglais. Aucune nouvelle charte, aucun nouveau moteur morphologique, aucun changement aux bases anglaises. Le contenu est téléchargé uniquement depuis les dépôts publics officiels CatholicCorpus sur Hugging Face; pas de scraping des sources d'origine.

## Périmètre
Collection `02_corpus_corporum`: 9 945 fichiers texte annoncés, latin principalement, grec secondaire. Les publications officielles autorisent le téléchargement et la recherche non commerciale. Les copies locales et l'analyse sont limitées à cette finalité. Aucun droit de redistribution ou d'usage commercial n'est accordé. Le script exige l'option `-NonCommercialResearch`. Les droits par collection et par document peuvent différer; le programme exige un rattachement unique au fichier source original et un fichier `_source.json` de la collection présent et admissible; tout sidecar plus spécifique reconnu doit également avoir une licence admissible. Cela reste une qualification initiale par métadonnées, pas un audit juridique exhaustif des éditions. Les autres collections, y compris les documents modernes protégés, ne sont pas téléchargées.

Sources :
- https://huggingface.co/datasets/CatholicCorpus/catholiccorpus-text
- https://huggingface.co/datasets/CatholicCorpus/catholiccorpus
- https://github.com/CatholicCorpus/catholiccorpus/blob/main/02_corpus_corporum/_source.json
- https://mlat.uzh.ch/home
- https://github.com/CatholicCorpus/catholiccorpus/blob/main/LICENSE_NOTES.md

## Exécution
PowerShell 7, Python (py -3 ou python). `Test` ne nécessite aucune dépendance externe. `All` installe au besoin le SDK officiel Hugging Face dans un environnement virtuel local, fige les deux révisions Git, fait le plan, acquiert les fichiers autorisés, produit le manifeste et le vocabulaire. Le catalogue de la couche texte est interrogé entièrement mais seuls les fichiers texte de la collection 02 sont candidats. Le filtrage utilise les correspondances de chemins exactes selon le pipeline officiel d'extraction (extension remplacée par .txt). Si les chemins réels ou les sidecars sont absents, pas d'admission par approximation. `Plan`, `Bulk` et `Review` peuvent s'exécuter séparément. Ne pas lancer simultanément deux commandes sur le même corpus. `-Refresh` reconstruit le plan aux révisions courantes sans supprimer les anciens objets/receipts.

```
.\Run-CatholicCorpus.ps1 -Command Test
.\Run-CatholicCorpus.ps1 -Command All -NonCommercialResearch
```

La reprise contrôle taille et SHA-256. Les téléchargements sont conservés dans le cache officiel du SDK et copiés dans un stockage adressé par SHA-256; prévoir jusqu'à deux fois le volume téléchargé. Les fichiers non latins ou incertains sont conservés dans le lot de recherche, mais exclus du vocabulaire latin. La détection linguistique est volontairement approximative (mots-outils, alphabet, échantillonnage); les textes courts sont mis en attente. La normalisation de l'inventaire supprime les accents, casse et ligatures, mais garde i/j et u/v distincts. Elle n'altère pas les fichiers originaux. Les doublons exacts ne comptent qu'une fois dans les fréquences. Les doublons éditoriaux non identiques restent pour une phase ultérieure. Le manifeste donne un identifiant stable, les liens au dépôt aux révisions figées, les empreintes et les fichiers locaux. Les URLs d'origine sont celles déclarées dans les sidecars, parfois au niveau de la collection et non du document.

## Résultats
`02_STORAGE/catholiccorpus-latin` : cache, objets, reçus par révision.
`04_EXPORTS/catholiccorpus-latin` : plan, licences source, inventaire des collections, manifeste local, erreurs, bilans, vocabulaire CSV compressé et top 5000. Pas de texte intégral dans les rapports. Le vocabulaire n'est pas encore la banque lexicale thématique; il servira à sélectionner et vérifier les formes générées par le GF déjà installé. Le moteur d'indexation anglais ne doit pas être utilisé sur le latin sans banque adaptée.

## Limites de validation
Tests synthétiques sur Linux; signatures du SDK vérifiées avec la version installée 1.16.1. Accès direct au dépôt non disponible dans l'environnement de préparation, donc le vrai inventaire, les droits individuels et la disposition effective des fichiers sont à confirmer par l'exécution Windows. Aucun téléchargement de documents ni indexation thématique réelle n'a été effectué ici. Les erreurs et les entrées en attente restent groupées et réutilisables pour la prochaine passe.
