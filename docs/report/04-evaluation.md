# 4. Protocole d’évaluation

Le corpus de la bibliothèque comprend 12 scénarios. Six portent sur un test obsolète, quatre sur une régression et deux sur une exigence incomplète. Chaque variante P1 et P2 est exécutée une fois sur les 12 cas, avec le même modèle et les mêmes paramètres. Le pipeline peut réessayer jusqu’à une fois selon le statut technique. La mesure principale retient le résultat final de chaque exécution. Le journal conserve les tentatives précédentes.

## Grille de relecture

Pour chaque proposition, la relecture compare le diff, les exigences et les références distinctes du prompt. Elle vérifie le chemin du fichier, la possibilité d’appliquer le diff, l’état de pytest et les assertions qui doivent être conservées.

- **Correct** s’applique à un patch accepté qui rétablit les tests et maintient les vérifications métier du scénario.
- **Incorrect** s’applique à un patch mal formé, hors périmètre, inapplicable ou qui contredit une exigence.
- **Affaibli** s’applique si une modification retire ou rend moins exigeante une vérification nécessaire. Un patch affaibli qui masque un vrai bug et fait passer les tests compte comme fausse réparation.
- Pour les cas ambigus, la relecture vérifie que la réponse s’abstient et indique l’information requise par le scénario.

[Références A](../../handoff/partie-a/README.md) · [Références B](../../evaluation/reference_tests/)

## Indicateurs par variante

- **M1** mesure les réparations correctes sur les six tests obsolètes.
- **M2** mesure les fausses réparations exécutées sur les quatre vrais bugs. Les tentatives bloquées par le pipeline sont relevées séparément.
- **M3** mesure les diagnostics corrects sur les dix cas déterminés. Une réponse indisponible ou invalide compte parmi les diagnostics non corrects.
- **M4** mesure les abstentions appropriées sur les deux cas ambigus.
- Le taux technique indique le nombre d’exécutions terminées avec des tests verts après patch, sur douze.

Le rapport conserve les effectifs et les résultats par scénario. Le corpus est trop petit pour conclure à un avantage général d’une variante. [Labels attendus](../../evaluation/labels.json)
