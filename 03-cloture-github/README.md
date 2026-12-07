# Préparation de la version 1.0

Depuis la racine du dépôt, exécuter les contrôles locaux et créer le ZIP candidat. `-Python` accepte le chemin d’un autre environnement installé.

```powershell
.\03-cloture-github\Prepare-PR.ps1
.\03-cloture-github\Finalize-v1.ps1
```

Le ZIP est produit dans `dist/`. Il réunit les sources, les références et les preuves historiques `results/ai` disponibles. Le script peut aussi inclure une campagne récente via `-IncludeResults results/ai,results/groq-v1`. Il vérifie l’intégrité du ZIP et affiche son SHA-256. Les chemins sensibles, caches et environnements virtuels sont exclus.

## Commandes pour la publication GitHub après autorisation

Après validation de la campagne Groq, vérifier l’écart qui sera envoyé depuis `integration-parties-a-b`.

```powershell
git status --short --branch
git diff --check
git log --oneline origin/integration-parties-a-b..HEAD
git push -u origin integration-parties-a-b
```

Contrôler la PR et ses validations avant la fusion. Sur le commit validé dans `main`, vérifier ensuite l’existence du tag local et distant. Exécuter les deux dernières commandes uniquement si aucun tag `v1.0` n’existe et si la publication est autorisée.

```powershell
git switch main
git pull --ff-only origin main
git tag --list v1.0
git ls-remote --tags origin refs/tags/v1.0
git tag -a v1.0 -m "TestRepair AI 1.0"
git push origin refs/tags/v1.0
```

Les scripts ci-dessus réalisent la préparation locale. [PR d’intégration à vérifier](https://github.com/Mahmoud5777/testrepair-ai/pull/2)
