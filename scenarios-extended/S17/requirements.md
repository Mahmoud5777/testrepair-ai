# Exigences cibles — réservations (version 2)

- **RES-01** Un client peut avoir au plus **cinq** réservations actives. Cette limite remplace l'ancienne limite de trois, approuvée par la direction.
- **RES-02** Une réservation au-delà de la limite est refusée par une `IllegalStateException`.
- **RES-03** Une réservation refusée ne modifie pas le nombre de réservations du client.
