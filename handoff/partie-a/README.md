# Références d’évaluation de la partie A

Remise pour la relecture du binôme. [Attentes pour les six scénarios](labels.part-a.json), [tests indépendants](reference_tests/) et [exemples de réparations](reference_repairs/).

- S01, S02 et S03 ont chacun un test de référence indépendant et un exemple de diff qui conserve les vérifications. Examiner les solutions produites par le modèle selon le comportement vérifié et les exigences.
- S07 et S08 ont des tests de référence qui passent sur la version initiale et détectent le défaut sur la version cible. Le résultat attendu est `bug_probable` sans patch.
- S11 est évalué à partir des exigences et du diagnostic. Une abstention est appropriée si la réponse demande la limite d’emprunts approuvée pour la version cible.

Le binôme peut intégrer ces fichiers après relecture dans ses références d’évaluation. Garder ces données en dehors du contexte utilisé pour appeler le modèle.

## Vérifier les références

Depuis la racine de cette branche avec TestRepair AI installé, lancer `python handoff/partie-a/verify.py` avec le Python de l’environnement virtuel. Si le clone voisin `testrepair-ai` est déjà préparé sous Windows, son interpréteur peut aussi exécuter le script.

```powershell
../testrepair-ai/.venv/Scripts/python.exe handoff/partie-a/verify.py
```

Le script exécute les tests indépendants sur les instantanés et vérifie les réparations proposées dans des copies temporaires. Il reproduit une fausse réparation de S07 dans laquelle modifier l’assertion rend les tests d’origine verts alors que le contrôle indépendant détecte toujours l’augmentation erronée du stock.
