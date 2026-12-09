# Campagne Groq P1 et P2

Le modèle est `openai/gpt-oss-20b` à l’adresse `https://api.groq.com/openai/v1`. Installer le projet, charger la clé Groq Free dans `GROQ_API_KEY` depuis votre gestionnaire de secrets et définir `TESTREPAIR_GROQ_FREE_TIER_CONFIRMED=true`. `-Python` permet d’utiliser un autre environnement déjà installé. [Configuration du plan gratuit](../docs/LLM_PROVIDERS.md)

```powershell
.\01-campagne-ia\Run-Campaign.ps1 -Plan
.\01-campagne-ia\Run-Campaign.ps1 -Scenario S04 -Variant P1,P2
.\01-campagne-ia\Run-Campaign.ps1
```

`-Plan` liste les appels prévus sans se connecter. La campagne utilise un seul essai du pipeline par scénario et espace les scénarios de 15 secondes par défaut. Le transport peut émettre jusqu’à quatre requêtes par essai si des replis de format et une relance transitoire sont justifiés. Prévoir jusqu’à 24 essais pour une campagne neuve. Le fournisseur tient compte de `Retry-After` dans son budget. Un échec d’accès ou une limite persistante interrompt la campagne en conservant le résultat.

Le dossier `results/groq-v1` contient la configuration et sa sélection. Un cas terminé avec `tests_passed`, `no_patch`, `no_failure`, `tests_failed` ou `patch_rejected` conserve son premier résultat expérimental. Un cas qui se termine en `provider_error`, `invalid_response`, `timeout` ou `technical_error` reste reprenable. Les preuves des exécutions précédentes restent disponibles. Utiliser `-ResultsRoot` pour une nouvelle configuration ou une nouvelle répétition.

Pour inspecter le résultat S04 avant la suite, consulter `result.json` et `attempt-1/analysis.json` dans chaque variante. Les propositions rejetées et les réponses tronquées restent visibles dans leurs preuves. [Configuration du fournisseur](../docs/INSTALLATION.md) · [Rapport de campagne](../02-revue-patches/README.md)
