# Bibliothèque v1

Chaque instance de `Library` démarre avec un catalogue vide. Les identifiants de livres et d’utilisateurs sont des chaînes. Un livre est représenté par un objet immuable `Book` avec les attributs `book_id`, `title` et `copies`. Le champ `copies` correspond au nombre total d’exemplaires.

## Règles métier

- **MET-01.** Un identifiant de livre est unique. Un doublon laisse l’entrée d’origine intacte.
- **MET-02.** Le nombre d’exemplaires à l’ajout est un entier strictement positif. Les booléens sont refusés.
- **MET-03.** Un emprunt réussi diminue d’une unité le stock disponible du livre.
- **MET-04.** Un livre épuisé ne peut pas être emprunté. Son stock disponible reste à zéro.
- **MET-05.** Le retour d’un emprunt actif libère un exemplaire du livre.
- **MET-06.** Un emprunt déjà retourné ou inconnu ne peut pas être retourné. Un retour invalide laisse le stock intact.
- **MET-07.** Chercher un livre inconnu, consulter son stock ou l’emprunter déclenche une erreur.
- **MET-08.** Chaque utilisateur peut avoir au plus trois emprunts actifs, tous livres confondus. Un retour libère une place pour cet utilisateur.

## Interface Python

- `add_book(book_id, title, copies) -> None` ajoute un livre. Erreurs possibles `DuplicateBookError` et `InvalidCopiesError`.
- `find_book(book_id) -> Book` renvoie le livre. Erreur possible `BookNotFoundError`.
- `available_copies(book_id) -> int` renvoie le nombre d’exemplaires disponibles. Erreur possible `BookNotFoundError`.
- `borrow_book(user_id, book_id) -> str` ouvre un emprunt et renvoie un identifiant unique dans la bibliothèque. Erreurs possibles `BookNotFoundError`, `BookUnavailableError` et `LoanLimitError`.
- `return_book(loan_id) -> None` clôt un emprunt actif. Erreur possible `LoanNotActiveError`.

Toutes les exceptions métier héritent de `LibraryError`.
