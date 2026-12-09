# Sécurité de TestRepair AI

## Application locale

L’API écoute sur loopback par défaut, contrôle l’hôte et l’origine des mutations depuis un navigateur, et requiert une affirmation de confiance à la création d’une analyse et au lancement d’une validation. L’approbation exige une décision séparée. Les utilisateurs ayant accès à ce service local peuvent lire et modifier le stockage via l’application. Le service dépend de l’accès au compte et à la machine locale.

Les réglages masquent les clés et conservent les valeurs dans la configuration privée de l’utilisateur. Les journaux API enregistrent la route normalisée, le statut et la durée. Le serveur omet le corps, les paramètres de recherche et les messages internes des erreurs inattendues. Les téléchargements vérifient le rattachement de l’artefact, son chemin de stockage et son empreinte. Les rapports enregistrent les métadonnées et les preuves expurgées. Garder le stockage et la configuration dans des dossiers privés.

L’exécution contrôlée, même sous le Compose de l’application, conserve les droits du compte de service sur ses fichiers et son réseau. L’API est prévue pour les projets de confiance. [API locale](API_REFERENCE.md) · [Déploiement Docker](DOCKER.md)

## Portée du diff

Le diagnostic et les observations pytest désignent un fichier Python existant et une ligne. Le moteur compare le diff numéroté à cette version et contrôle les chemins relatifs, les empreintes et l’identité du workspace. Les chemins absolus, traversées, liens, points de réanalyse Windows, fichiers partagés, ajouts et suppressions sont rejetés. Les fichiers de configuration et les noms sensibles reconnus sont protégés.

Le contrôle AST compile le résultat et vérifie la portée. Un `test_patch` conserve le test, l’appel et l’opérateur et change uniquement la valeur scalaire justifiée par l’exigence. Un `source_patch` conserve la signature et les autres fonctions, et modifie le corps diagnostiqué. L’ajout de mécanismes de désactivation des tests et la suppression ou l’affaiblissement des assertions sont bloqués. Les contrôles statiques ont une portée limitée. Une modification qui peut modifier les résultats d’autres entrées est signalée pour revue.

Le diff est inspecté pour détecter les secrets reconnaissables avant d’être enregistré ou exporté. La détection est heuristique. Les valeurs sensibles reconnues et la configuration des fournisseurs sont expurgées des sorties persistées.

## Autorisation et application

La CLI enregistre l’approbation explicite du diff et son empreinte. Avant toute écriture, le service revérifie la provenance, l’empreinte de la copie et les garde-fous. Il remplace le fichier via un fichier temporaire dans le même dossier, vérifie le résultat, puis consigne la copie appliquée. Une modification des fichiers examinés rend le patch obsolète. Relance l’exécution et le diagnostic pour obtenir une nouvelle proposition.

Les exports sont des copies des artefacts vérifiés. Ils se font à l’extérieur du projet original, de son dépôt Git et des copies de réparation gérées. La copie appliquée peut contenir des données du projet. Le répertoire de stockage doit rester accessible uniquement aux utilisateurs qui ont besoin de ces données.

## Exécution du code

`detect`, `inspect` et `doctor` lisent les marqueurs et les métadonnées locales. `analyze` et `run-project` chargent le code du projet avec pytest, y compris lors de la collecte. Lance-les après avoir examiné le projet et accepté l’exécution avec les permissions de ton compte. Le mode `copy` redirige les écritures relatives vers la copie de travail. Le mode `direct` de `run-project` exécute dans l’original.

`validate --trust-project` autorise l’exécution du projet et du diff revu. Les deux étapes utilisent des copies distinctes de l’état approuvé, un profil utilisateur temporaire et une liste limitée de variables d’environnement. Les clés configurées dans l’environnement du processus TestRepair en sont écartées.

Le processus pytest garde les permissions du compte, son accès réseau et son accès aux fichiers hôte via des chemins absolus. Un sandbox de sécurité doit imposer des restrictions sur le compte, les volumes, les secrets et le réseau. La vérification des empreintes de l’original et la conservation des résultats en dehors du dépôt couvrent l’intégrité du parcours TestRepair. [Workspace contrôlé](CONTROLLED_WORKSPACE.md)

`doctor` peut vérifier la réponse d’un daemon Docker via un socket local. Le champ `container_execution_available` reste `false` dans ce parcours. Une réponse du daemon confirme uniquement sa disponibilité.

Le proposeur par défaut fonctionne localement. Les tests du proposeur injectable utilisent un fournisseur simulé. Les appels LLM de diagnostic passent par l’option explicite `--backend ai`. [Stratégie de test](TESTING.md) · [Fournisseurs](LLM_PROVIDERS.md)
