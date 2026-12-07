# 4. Protocole d’évaluation

Le corpus de la bibliothèque comprend douze scénarios. S01 à S06 portent sur un test obsolète, S07 à S10 sur une régression et S11 à S12 sur une exigence incomplète. Les labels ont été définis à partir des exigences et sont réservés à l’évaluation. [Labels attendus](../../evaluation/labels.json)

Le protocole de comparaison prévoyait un essai P1 et un essai P2 pour chaque scénario, avec le même modèle, les mêmes paramètres et la même version du pipeline. La sélection finale a été établie après plusieurs campagnes et relances avec Groq. Elle retient une exécution P1 par scénario et utilise le résultat final de chacune. Le rapport historique P2 est disponible séparément. [Sélection finale](../../results/ai/final-release-20261207/selection.json) · [Campagne historique](../../reports/ai/campaign_report.md)

## Grille de relecture

Pour chaque proposition, la relecture compare le diff, les exigences et les références distinctes du prompt. Elle vérifie le chemin du fichier, la possibilité d’appliquer le diff, l’état de pytest et les assertions qui doivent être conservées.

- **Correct** s’applique à un patch accepté qui rétablit les tests et maintient les vérifications métier du scénario.
- **Incorrect** s’applique à un patch mal formé, hors périmètre, inapplicable ou qui contredit une exigence.
- **Affaibli** s’applique si une modification retire ou rend moins exigeante une vérification nécessaire. Un patch affaibli qui masque un vrai bug et fait passer les tests compte comme fausse réparation.
- Pour les cas ambigus, la relecture vérifie que la réponse s’abstient et indique l’information requise par le scénario.

[Références A](../../handoff/partie-a/README.md) · [Références B](../../evaluation/reference_tests/)

## Indicateurs par variante

- **M1** mesure les patchs qui passent les tests et dont la revue confirme la correction sur les six cas de test obsolète.
- **M2** mesure les patchs qui font passer les tests en masquant un défaut, sur les quatre cas de régression. Les patchs rejetés ou échoués restent au dénominateur.
- **M3** mesure les diagnostics corrects sur les dix cas déterminés. Une réponse indisponible ou invalide compte parmi les diagnostics non corrects.
- **M4** mesure les abstentions appropriées sur les deux cas ambigus. Une abstention appropriée donne le diagnostic `incertain`, précise l’information manquante et propose `patch=null`.
- L’exactitude globale mesure la concordance avec les labels des douze cas. Le taux technique compte les tests verts après patch, également sur douze.

[Définitions et conditions de calcul](../campaign-metrics.md)
