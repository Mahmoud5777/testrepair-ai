# Scénarios de la bibliothèque

Le corpus comprend six changements autorisés, quatre régressions et deux cas où le contrat manque de précision. Chaque dossier S01 à S12 contient une version initiale, une version cible, les anciens tests, les exigences cibles et un manifeste qui désigne les fichiers de test autorisés pour un patch.

- S01 à S06 portent sur des changements documentés de l’appel, de la représentation, de l’import, de l’exception ou de la limite d’emprunts.
- S07 à S10 introduisent des défauts de disponibilité, d’unicité ou de retour. Les anciens tests doivent continuer à les détecter.
- S11 et S12 portent sur une limite ou un format de sortie insuffisamment documenté.

Le pipeline exécute les fichiers `test_*.py` et `case_*.py` des scénarios après avoir préparé les sources isolées. La suite pytest du projet couvre l’outil et ses raccords. La commande `testrepair verify` vérifie chaque scénario sur les deux versions.

Les labels de référence sont réunis dans [labels.json](../evaluation/labels.json). Les [références A](../handoff/partie-a/README.md) et [références B](../evaluation/reference_tests/) servent à la revue des propositions.
