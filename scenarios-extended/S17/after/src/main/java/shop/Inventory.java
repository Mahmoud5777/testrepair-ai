package shop;

import java.util.HashMap;
import java.util.Map;

/** Réservations d'articles par client. */
public class Inventory {
    private static final int MAX_RESERVATIONS = 5;

    private final Map<String, Integer> reservations = new HashMap<>();

    public void reserve(String customer, String sku) {
        int current = reservationsOf(customer);
        if (current >= MAX_RESERVATIONS) {
            throw new IllegalStateException("Reservation limit reached for " + customer);
        }
        reservations.put(customer, current + 1);
    }

    public int reservationsOf(String customer) {
        return reservations.getOrDefault(customer, 0);
    }
}
