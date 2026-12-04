# Contrat d’intégration 1.0

Le fournisseur du binôme est chargé au point d’entrée `testrepair.ai.service.analyze`. Il reçoit et renvoie les types définis dans [models.py](models.py).

```python
from contracts.models import AnalysisRecord, ModelSettings, RepairContext

def analyze(context: RepairContext, settings: ModelSettings) -> AnalysisRecord:
    ...
```

Sélectionner P1 ou P2 avec `settings.prompt_variant` et le modèle avec `settings.model_id`. Appliquer `settings.timeout_seconds` à l’appel fournisseur. `settings.temperature` vaut 0 par défaut. Renvoyer une `RepairProposal` validée ou indiquer `error_kind` parmi `provider_error`, `invalid_response` et `timeout` avec un message sans secret. Inclure le prompt exact et la réponse brute quand ils sont disponibles. Les mesures d’usage, de coût et de durée peuvent être absentes.

- [Contexte](repair-context.schema.json) · [Exemple](examples/repair-context.json)
- [Proposition](repair-proposal.schema.json) · [Exemple](examples/repair-proposal.json)
- [Résultat](run-result.schema.json) · [Exemple](examples/run-result.json)

Une proposition contient un patch uniquement si le diagnostic est `test_obsolete`. L’évaluation lit le `result.json` de chaque exécution et joint son verdict par `run_id` et `scenario_id`. Les chemins de preuves sont relatifs au dossier de l’exécution. `before_summary` décrit les anciens tests sur le code cible avant application. `after_summary` vaut `null` si aucune réexécution n’a été effectuée.

Après installation et configuration du fournisseur, utiliser `testrepair run S01 --backend ai --variant P1 --model NOM_DU_MODELE`. Le mode par défaut `simulated` sert à vérifier le pipeline hors ligne.
