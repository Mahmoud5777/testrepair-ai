# Fournisseurs IA pour le diagnostic

`testrepair diagnose <identifiant> --backend ai` et `testrepair analyze <chemin> --backend ai` utilisent Groq, Gemini et OpenRouter dans cet ordre par défaut. Ils envoient les catégories d’échec, les hypothèses locales et des identifiants temporaires de preuves. Par défaut, le diagnostic déterministe et le générateur de correctifs par remplacement littéral fonctionnent sans compte ni clé API.

`testrepair doctor --json` vérifie la configuration des fournisseurs, par exemple l’éligibilité du modèle, la présence des identifiants et la confirmation locale de l’offre gratuite. Le rapport utilise `connectivity: not_checked` pour cette vérification locale. Procédez à une requête réelle uniquement après avoir choisi le mode IA et vérifié le compte et les données soumises.

## Utiliser les paramètres du tableau de bord

Dans **Paramètres**, active les fournisseurs voulus et ordonne-les. Renseigne le modèle et la clé, puis confirme le niveau gratuit pour Groq ou Gemini lorsque le compte correspond. L’API indique la présence d’une clé et sa source. Les variables d’environnement ont priorité sur le fichier local privé. Le chemin par défaut est `~/.testrepair-ai/.env.providers` et `TESTREPAIR_CONFIG_DIR` le remplace. Sous POSIX, le fichier doit appartenir à l’utilisateur et avoir le mode 600.

Après enregistrement, clique sur **Tester** pour préparer une requête de contrôle, puis confirme l’envoi. La vérification utilise les réglages enregistrés. Le mode IA de la page d’analyse utilise le délai, le nombre de reprises et le repli définis dans les paramètres. En cas d’indisponibilité, le diagnostic revient au mode déterministe. [Contrat API](API_REFERENCE.md)

## Configurer les offres gratuites

- **Groq.** Utiliser une clé d’une organisation sur le plan **Free** et définir `TESTREPAIR_GROQ_FREE_TIER_CONFIRMED=true`. Modèles autorisés via `TESTREPAIR_GROQ_MODEL` : `openai/gpt-oss-20b` par défaut, `openai/gpt-oss-120b` et `qwen/qwen3.8-27b`. [Facturation Groq](https://console.groq.com/docs/billing-faqs) · [Limites Groq](https://console.groq.com/docs/rate-limits)
- **Gemini.** Utiliser une clé Google AI Studio d’un projet **Free Tier** avec Cloud Billing désactivé et définir `TESTREPAIR_GEMINI_FREE_TIER_CONFIRMED=true`. Modèles autorisés via `TESTREPAIR_GEMINI_MODEL` : `gemini-3.1-flash-lite` par défaut, `gemini-2.5-flash-lite` et `gemini-3-flash-preview`. [Facturation Gemini](https://ai.google.dev/gemini-api/docs/billing) · [Tarifs Gemini](https://ai.google.dev/gemini-api/docs/pricing)
- **OpenRouter.** Choisir dans le catalogue un identifiant qui se termine par `:free` et le renseigner dans `TESTREPAIR_OPENROUTER_MODEL`. La valeur par défaut est `google/gemma-4-31b-it:free`. Chaque requête nomme une seule variante gratuite, fixe le plafond de prix à zéro pour l’entrée, la sortie et la requête, et désactive le repli interne du routeur. [Variantes gratuites](https://openrouter.ai/docs/guides/routing/model-variants/free) · [Plafond de prix](https://openrouter.ai/docs/guides/routing/provider-selection#max-price)

Les API de génération de Groq et Gemini ne permettent pas de vérifier le plan associé à la clé avant l’appel. Pour ces deux fournisseurs, la gratuité dépend de l’état du compte ou du projet que vous confirmez. Désactiver leur confirmation ou retirer leur nom de l’ordre avant tout changement de facturation. La liste des modèles autorisés pour Groq et Gemini est maintenue dans le code. Une fois leur accès retiré par le fournisseur, la chaîne passe au suivant.

## Options de configuration

Définir `GROQ_API_KEY`, `GEMINI_API_KEY` ou `OPENROUTER_API_KEY` dans l’environnement du processus depuis votre gestionnaire de secrets. Exemple de réglages PowerShell, après avoir vérifié le plan des comptes choisis.

```powershell
$env:TESTREPAIR_PROVIDER_ORDER = 'groq,gemini,openrouter'
$env:TESTREPAIR_GROQ_FREE_TIER_CONFIRMED = 'true'
$env:TESTREPAIR_GEMINI_FREE_TIER_CONFIRMED = 'true'
```

`TESTREPAIR_PROVIDER_ORDER` accepte un sous-ensemble ordonné sans doublon, par exemple `openrouter,gemini`. Une valeur vide désactive les fournisseurs. Les variables `TESTREPAIR_<FOURNISSEUR>_MODEL` choisissent leurs modèles. L’option CLI `--model` remplace uniquement le modèle du premier fournisseur déclaré dans l’ordre.

Pour une configuration locale, copier le [fichier d’exemple](../.env.example) dans `~/.testrepair-ai/.env.providers` et ajuster ses valeurs. Sous Windows, ce chemin correspond à `$HOME\.testrepair-ai\.env.providers`. Conserver les droits d’accès privés du profil. Sous Linux ou macOS, appliquer `chmod 600 ~/.testrepair-ai/.env.providers` au fichier. Le fichier contient des entrées littérales `NOM=valeur` et peut contenir des commentaires sur des lignes séparées. Les variables du processus ont priorité. Si vous fournissez une autre clé Groq ou Gemini par l’environnement, définir également sa confirmation dans cet environnement. Le chemin du fichier est indépendant du projet inspecté et de `--storage-dir`.

## Mode local avec Ollama

L’ordre `ollama` limite la chaîne au service local `127.0.0.1:11434`. Indiquer le nom d’un modèle déjà installé dans `TESTREPAIR_OLLAMA_MODEL`. Le transport local utilise l’adresse de boucle locale directe et désactive le proxy. Ce mode fonctionne sans clé API.

```powershell
$env:TESTREPAIR_PROVIDER_ORDER = 'ollama'
$env:TESTREPAIR_OLLAMA_MODEL = '<modele-local-installe>'
```

## Lancer et relire

```powershell
$analysisId = Read-Host 'Identifiant de l’analyse'
testrepair diagnose $analysisId --backend ai --ai-timeout 20
testrepair show $analysisId
```

Si l’analyse se trouve dans un répertoire SQLite personnalisé, ajouter le même `--storage-dir` aux deux commandes. `--ai-timeout` s’applique à chaque fournisseur. Le diagnostic envoie une seule requête par fournisseur éligible et s’arrête à la première réponse valide. Les décisions absentes d’une réponse partielle valide conservent leur diagnostic déterministe. Quand la chaîne est épuisée, toutes les décisions restent déterministes.

Dans `show`, chaque requête de diagnostic a une ligne `llm_calls` avec le fournisseur, le modèle demandé, le rang, la durée, le statut et `details.fallback_reason`. `details.served_model` est renseigné si la réponse annonce un identifiant de modèle valide. Le rapport rassemble les tentatives dans `advisor.attempts`. Les réglages qui empêchent un appel figurent dans `advisor.skipped_providers`. Les clés, en-têtes, messages d’erreur HTTP et réponses brutes du fournisseur restent hors de ces traces.

`report <identifiant>` restitue les métadonnées enregistrées. Le champ `patch.details.generation.method` vaut `literal_ast` pour le générateur local. Les données du benchmark simulé et les traces de fournisseurs injectés pour les tests restent des résultats simulés. Les tests HTTP simulés couvrent les chaînes de repli. La connexion réelle et les quotas actuels demandent une validation dédiée. [Rapport du Jalon 8](MILESTONE_8_VALIDATION_REPORT.md)

La commande de campagne `run --backend ai` conserve le protocole Groq historique avec la même validation préalable du plan et du modèle. Pour inscrire ses appels dans SQLite, utiliser `--persist`. Le benchmark simulé reste disponible pour rejouer S01–S12 hors ligne. [Installation et benchmark](INSTALLATION.md#fournisseur-du-benchmark)
