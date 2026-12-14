# Latin Mesh 0.1 — complément local Médiathèque Catholica

Le module lit les rapports déjà produits par Run-CatholicCorpus et Run-LatinLexicon, vérifie la banque et la révision, puis indexe tous les candidats latins uniques du fonds 02. Pas de dépendance externe, pas de réseau, pas de nouveau Kristal, pas de migration de la base native. Le module est un adaptateur de première passe distinct du moteur anglais (source de l'indexeur v0.2.1 non disponible dans les archives reçues). L'interface native n'est pas encore raccordée. Ne pas lancer deux scans simultanément.

`./Run-LatinMesh.ps1 -Command Test`

`./Run-LatinMesh.ps1 -Command Scan -NonCommercialResearch`

`./Run-LatinMesh.ps1 -Command Query -Target 'notion:immaculate-conception' -Limit 1000 -NonCommercialResearch`

`./Run-LatinMesh.ps1 -Command Status -NonCommercialResearch`

Base: `C:\mycode\kOA_Mediatheque\mediatheque-catho\01_DB\thematic-local-la.sqlite`. Exports: `04_EXPORTS\thematic-local-la` dans la même instance. Aucun fichier anglais modifié. La base existante doit correspondre aux empreintes du manifeste et du lexique; aucun effacement automatique en cas de divergence. Prévoir plusieurs Go libres. Le volume final et le temps de traitement n'ont pas été mesurés sur le corpus réel. Reprendre avec le même bloc Scan après interruption. Les travaux terminés restent en cache; les erreurs sont retentées. Le contenu local est vérifié lors de la première indexation et à la consultation des résultats; un document terminé n'est pas relu lors d'une reprise. Les rapports Status peuvent être régénérés sans rescanner. En cas de modification des sources, reconstruire à partir d'un nouveau manifeste/version et conserver l'ancienne base.

Chaque association règle-position est stockée sous forme de postings compressés (offsets de caractères Unicode dans le TXT UTF-8 d'origine, BOM retiré, fin exclusive; aucune conversion des retours de ligne). Les expressions suivent des suites de mots contigus, sans franchir une ponctuation de fin de phrase ou un paragraphe vide. Les correspondances qui se chevauchent sont conservées. Le pliage Unicode est celui du Lexicon Latinum. Les thèmes universels et notions spécialisées sont comptés séparément; une même position peut appartenir à plusieurs règles, thèmes et notions. Tous les 13 071 candidats sont conservés. Les liens de source, attribution, SHA et licence sont conservés. Ne pas confondre un résultat avec une assertion doctrinale, ni un fichier latin candidat avec une oeuvre catholique certifiée. Les fichiers et leurs contenus ne sont pas redistribués. Les exports de requête n'incluent pas le texte des passages. Les positions correspondent à la révision et à la banque précises; conserver leurs empreintes. Ne pas distribuer le corpus ou les données dérivées sans vérifier leurs conditions.

Tests synthétiques: normalisation, expressions et chevauchements, offsets, compression, reprise, intégrité et requête. Validation séparée: lecture effective du manifeste et de la banque fournis (8 714 documents, 13 071 règles, 26 382 575 correspondances monolexicales attendues). Aucun texte intégral de CatholicCorpus n'a été fourni dans les diagnostics, donc scan intégral et performances Windows restent à confirmer.
