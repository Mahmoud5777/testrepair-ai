package shop;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;

import org.junit.jupiter.api.Test;

class InventoryTest {

    @Test
    void acceptsReservationsUpToTheLimit() {
        Inventory inventory = new Inventory();
        for (int i = 1; i <= 3; i++) {
            inventory.reserve("C1", "SKU" + i);
        }
        assertEquals(3, inventory.reservationsOf("C1"));
    }

    @Test
    void rejectsReservationBeyondTheLimit() {
        Inventory inventory = new Inventory();
        for (int i = 1; i <= 3; i++) {
            inventory.reserve("C1", "SKU" + i);
        }
        assertThrows(IllegalStateException.class, () -> inventory.reserve("C1", "SKU4"));
        assertEquals(3, inventory.reservationsOf("C1"));
    }
}
