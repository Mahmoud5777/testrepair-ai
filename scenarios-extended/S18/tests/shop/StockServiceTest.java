package shop;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;

import org.junit.jupiter.api.Test;

class StockServiceTest {

    @Test
    void removeDecreasesStock() {
        StockService stock = new StockService();
        stock.receive("A1", 5);
        stock.remove("A1", 2);
        assertEquals(3, stock.quantityOf("A1"));
    }

    @Test
    void removeBeyondStockIsRefusedAndStockUnchanged() {
        StockService stock = new StockService();
        stock.receive("A1", 5);
        assertThrows(IllegalArgumentException.class, () -> stock.remove("A1", 10));
        assertEquals(5, stock.quantityOf("A1"));
    }
}
