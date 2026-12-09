# Tableau de bord TestRepair AI

**Vue d’ensemble** affiche le nombre d’analyses, leur état, le résultat de leurs tests, les diagnostics et les validations. Sélectionne une catégorie du graphique pour ouvrir l’historique filtré. **Projets** regroupe les analyses par chemin. **Paramètres** sert à configurer Groq Free, les délais et le stockage local.

![Vue d’ensemble sombre avec les deux analyses de démonstration et le graphique des diagnostics](presentation/01-overview/01-vue-ensemble.png)

Dans **Nouvelle analyse**, détecte un projet puis confirme l’exécution de son code dans une copie. Le détail regroupe **Exécution**, **Diagnostic**, **Correctifs** et **Rapport et artefacts**. Le suivi indique l’étape en cours. Les sorties de test, les preuves et le diff restent consultables dans l’historique.

![Revue du diff d’un correctif avec les garde-fous](presentation/05-patch-repair/11-diff-garde-fous.png)

Le bouton de thème enregistre ton choix dans le navigateur. Sur un écran étroit, la navigation reste visible en haut. Les tableaux larges sont accessibles au clavier et défilent dans leur panneau. La touche Tab donne accès au lien **Aller au contenu**, puis aux contrôles de la vue.

![Page Paramètres en thème clair sur mobile, avec la configuration Groq](presentation/09-dashboard-design/29-parametres-mobile.png)

Ces captures montrent les exécutions de démonstration réelles documentées dans le dossier de présentation. Les chemins locaux visibles ont été masqués. Reproduis la détection, le diagnostic, la revue et les exports avec le guide utilisateur. [Guide de présentation](presentation/PRESENTATION_GUIDE.md) · [Démonstration](USER_GUIDE.md#démonstration-du-tableau-de-bord) · [Configuration Groq](LLM_PROVIDERS.md) · [Validation](MILESTONE_13_VALIDATION_REPORT.md)
