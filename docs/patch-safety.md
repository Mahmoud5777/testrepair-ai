# Validation des réponses et des patches

Le parseur accepte un objet JSON complet, éventuellement dans un bloc Markdown unique. Il valide les six champs et le diagnostic. Seul `test_obsolete` peut produire un patch, tandis que `incertain` exige une information manquante explicite.

Le pipeline applique `apply_test_patch` dans une copie de travail. Il contrôle les chemins autorisés par le manifeste, les entêtes, les compteurs et les contextes des hunks. Un hunk sans numéros ou avec une position erronée peut être repositionné si sa partie ancienne correspond à un seul emplacement exact. Un diff ambigu, tronqué ou dont les compteurs sont incohérents est rejeté.

Le garde-fou contrôle les fonctions, les assertions et la structure des tests avant toute écriture. Il refuse les changements de structure logique des assertions, les neutralisations évidentes, les imports hors périmètre et les nouveaux appels sans rapport avec le scénario. Le diff canonique passe par `git apply --check`. Après application, le contenu exact est vérifié et pytest est réexécuté. Le pipeline compare la collecte exploitable et le nombre de tests sautés. Chaque tentative repart de la version cible et des tests initiaux.

`proposal.diff` conserve la proposition. `applied.diff` et `applied_patch_path` désignent le diff effectivement appliqué. Le vérificateur historique `testrepair.ai.patch_validator.validate_patch` reste disponible pour analyser un diff seul. La revue indépendante établit l’équivalence métier à partir des exigences et des références. [Revue des patches](../02-revue-patches/README.md)
