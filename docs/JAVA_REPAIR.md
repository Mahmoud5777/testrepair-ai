# Préparer et approuver un correctif Java

Le générateur local reprend le diagnostic, les exigences, les résultats individuels et les extraits de code capturés. Pour `bug_probable`, il peut remplacer le littéral d’un retour simple. Pour `test_obsolete`, il peut modifier la valeur attendue d’une assertion JUnit vérifiée, avec sa nouvelle exigence et l’exécution de référence. Les valeurs prises en charge sont les entiers représentables sur 32 bits, les booléens et certaines chaînes Java courtes. [Diagnostic Java](JAVA_DIAGNOSIS.md)

## Examiner la proposition

```powershell
testrepair patch generate $analysisId --storage-dir $storage
$patchId = Read-Host 'Identifiant du patch'
testrepair patch show $patchId --storage-dir $storage
testrepair patch review $patchId --storage-dir $storage
```

Si plusieurs diagnostics sont réparables, passe `--diagnosis-id <identifiant>`. Un diagnostic indéterminé, un build incomplet ou un changement hors de portée produit une abstention consultable dans le rapport.

Le diff unifié doit modifier un seul fichier Java existant dont le chemin et l’empreinte ont été observés. Les contrôles refusent les traversées, les fichiers liés ou sensibles, ainsi que les ajouts, suppressions et changements de descripteur. Tree-sitter vérifie le fichier complet après modification. La comparaison avec le changement littéral reconstruit protège les signatures, annotations, appels, assertions, tests et blocs d’exception. Un test obsolète conserve son appel et son opérateur, avec la valeur documentée. Le diff est vérifié pour les secrets reconnaissables avant export.

## Décider et appliquer

Après lecture du diff et des garde-fous, enregistre la décision avec `patch approve` ou `patch reject`. L’application contrôle l’approbation, les empreintes et les garde-fous à nouveau. La copie approuvée se trouve sous `repairs/<patch-id>/workspace` dans le stockage. Un changement de l’original depuis le diagnostic rend la proposition obsolète.

```powershell
testrepair patch approve $patchId --note 'Exigence et diff vérifiés' --storage-dir $storage
testrepair patch apply $patchId --storage-dir $storage
$diff = Join-Path $env:TEMP "Correctif Java $patchId.diff"
testrepair patch export $patchId --output $diff --storage-dir $storage
```

`patch export` restitue les octets du diff approuvé ou proposé en lecture seule. Choisis un fichier neuf hors de l’emplacement protégé. Pour éprouver le correctif avec le build d’origine, lance la validation séparée. [Validation](JAVA_VALIDATION.md)
