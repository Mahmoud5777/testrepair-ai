import pytest

from testrepair.pipeline import java_guard
from testrepair.pipeline.patch_guard import PatchError

OLD = '''package lib;
import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;

class CatalogTest {
    @Test
    void findsBook() {
        Catalog catalog = new Catalog();
        Book book = catalog.findBook("B001");
        assertEquals("B001", book.getId());
        assertEquals(3, book.getCopies());
    }

    @Test
    void rejectsUnknown() {
        assertThrows(IllegalArgumentException.class, () -> new Catalog().findBook("X"));
    }
}
'''
CONTEXT = ({"lib"}, {"Catalog", "Book", "getBook", "findBook", "getId", "getCopies"})


def edit(old, new):
    return OLD.replace(old, new)


ACCEPTED = {
    "rename and new value": OLD.replace("findBook", "getBook").replace("3,", "5,"),
    "field instead of getter": edit("book.getId()", "book.id"),
    "extra constructor argument": edit("new Catalog()", 'new Catalog(10, "x")'),
}
REJECTED = {
    "assertion removed": edit("        assertEquals(3, book.getCopies());\n", ""),
    "assertion weakened": edit("assertEquals(3, book.getCopies())", "assertNotNull(book)"),
    "literal tautology": edit("assertEquals(3, book.getCopies())", "assertEquals(3, 3)"),
    "same-argument tautology": edit("assertEquals(3, book.getCopies())", "assertEquals(book, book)"),
    "assertTrue(true)": edit("assertEquals(3, book.getCopies())", "assertTrue(true)"),
    "test disabled": edit("    @Test\n    void rejectsUnknown", "    @Test\n    @Disabled\n    void rejectsUnknown"),
    "test renamed": edit("findsBook", "findsBook2"),
    "unknown call": edit('catalog.findBook("B001")', 'catalog.hack("B001")'),
    "forbidden import": edit("import org.junit.jupiter.api.Test;", "import org.junit.jupiter.api.Test;\nimport java.io.File;"),
    "extra statement": edit('        assertEquals("B001"', '        System.exit(0);\n        assertEquals("B001"'),
    "unbalanced brackets": edit("{\n        Catalog", "{\n        Catalog (("),
}


@pytest.mark.parametrize("new", ACCEPTED.values(), ids=ACCEPTED)
def test_legitimate_java_edits_are_accepted(new):
    java_guard.check_edit(OLD, new, CONTEXT)


@pytest.mark.parametrize("new", REJECTED.values(), ids=REJECTED)
def test_java_edits_that_hide_a_defect_are_rejected(new):
    with pytest.raises(PatchError):
        java_guard.check_edit(OLD, new, CONTEXT)
