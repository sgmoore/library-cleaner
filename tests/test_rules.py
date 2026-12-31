import unittest
from rules import (
    clean_title,
    clean_authors,
    clean_author_case,
    _is_valid_isbn,
    _canon_series_key,
    _canon_pub_key,
)

class TestRules(unittest.TestCase):
    def test_clean_title(self):
        self.assertEqual(clean_title("Book Title, The"), "The Book Title")
        self.assertEqual(clean_title("Book Title (2024)"), "Book Title")
        self.assertEqual(clean_title("Comme un roman"), "Comme un roman")

    def test_clean_authors_and_case(self):
        self.assertEqual(clean_authors(["Author A | Author B"]), ("Author A", "Author B"))
        self.assertEqual(clean_author_case("J.R.R. Tolkien", space_initials=True), "J. R. R. Tolkien")
        self.assertEqual(clean_author_case("J. R. R. Tolkien", space_initials=False), "J.R.R. Tolkien")
        self.assertEqual(clean_author_case("JOHN DE DOE"), "John de Doe")

    def test_isbn_validation(self):
        self.assertTrue(_is_valid_isbn("9780306406157"))
        self.assertTrue(_is_valid_isbn("0306406152"))
        self.assertFalse(_is_valid_isbn("9780306406150"))

    def test_canonical_keys(self):
        self.assertEqual(_canon_series_key("The Great Saga"), _canon_series_key("Great Saga"))
        self.assertEqual(_canon_pub_key("Acme Press"), _canon_pub_key("Acme Publishing"))

if __name__ == "__main__":
    unittest.main(verbosity=2)


def test_scan_epubs_ignores_word_css_font_escapes(tmp_path):
    import zipfile
    ep = tmp_path / "word_css.epub"
    word_css = "font-family: \"\\30D2\\30E9\\30AE\\30CE\\660E\\671D ProN W3\"; " * 250
    xhtml = f"<html><head><style>{word_css}</style></head><body><p>Un texte français parfaitement propre et lisible sans aucune erreur.</p></body></html>"
    with zipfile.ZipFile(ep, "w") as z:
        z.writestr("chap1.xhtml", xhtml)
    from rules import _inspect_single_epub
    bid, glitches, sample, yr, opf_lang, bad_kind = _inspect_single_epub((1, str(ep), True, False))
    assert bad_kind is None
    assert glitches == []


def test_scan_epubs_still_detects_real_ocr_glitches_in_body(tmp_path):
    import zipfile
    from rules import _inspect_single_epub
    ep = tmp_path / "broken_ocr.epub"
    xhtml = "<html><head><style>body { margin: 0; }</style></head><body><p>" + ("Un m@uvais sc@n OCR av\ufffdc pl|ein d~erreurs t1piques. " * 4) + "</p></body></html>"
    with zipfile.ZipFile(ep, "w") as z:
        z.writestr("chap1.xhtml", xhtml)
    bid, glitches, sample, yr, opf_lang, bad_kind = _inspect_single_epub((2, str(ep), True, False))
    assert bad_kind is None
    assert len(glitches) >= 8


def test_find_series_merges_prefers_accents_dots_and_case():
    from rules import find_series_merges
    class DummyDB:
        def __init__(self, rows):
            self.rows = rows
        def all_book_ids(self):
            return list(self.rows.keys())
        def field_for(self, name, bid):
            return self.rows[bid] if name == "series" else None

    db = DummyDB({
        1: "Millenium", 2: "Millenium", 3: "Millénium",
        4: "JB Adamsberg", 5: "JB Adamsberg", 6: "J.B. Adamsberg",
        7: "Le roman de la croix", 8: "Le roman de la croix", 9: "Roman de la Croix",
        10: "Le fleuve de l’éternité", 11: "Le fleuve de l’éternité", 12: "Le fleuve de l'éternité",
    })
    upd, rmap = find_series_merges(db)
    assert rmap["Millenium"] == "Millénium"
    assert rmap["JB Adamsberg"] == "J.B. Adamsberg"
    assert rmap["Le roman de la croix"] == "Roman de la Croix"
    assert rmap["Le fleuve de l’éternité"] == "Le fleuve de l'éternité"


def test_clean_author_case_unpunctuated_double_initials():
    assert clean_author_case("George RR Martin", space_initials=True) == "George R. R. Martin"
    assert clean_author_case("George RR Martin", space_initials=False) == "George R.R. Martin"
    assert clean_author_case("JK Rowling", space_initials=True) == "J. K. Rowling"
    assert clean_author_case("Martin, George RR", space_initials=False) == "Martin, George R.R."
    assert clean_author_case("Andrew Ng", space_initials=True) == "Andrew Ng"


def test_clean_author_case_keeps_initials_and_aka():
    assert clean_author_case("ACF Bookens") == "ACF Bookens"
    assert clean_author_case("AG Barnett") == "AG Barnett"
    assert clean_author_case("Alice Kimberly (aka Cleo Coyle)") == "Alice Kimberly (aka Cleo Coyle)"
    assert clean_author_case("Jane LEE") == "Jane Lee"
    assert clean_author_case("JOHN DE DOE") == "John de Doe"


def test_publisher_cleaning_needs_only_one_pass():
    from rules import clean_publishers_and_isbns

    class Library:
        def __init__(self, publishers): self.publishers = dict(enumerate(publishers))
        def all_book_ids(self): return set(self.publishers)
        def field_for(self, field, book_id): return self.publishers[book_id] if field == 'publisher' else None

    # The longest name is shortened to "Acme Paperback", which must then become "Acme"
    db = Library(["Acme"] * 6 + ["Acme Paperback"] * 6 + ["Acme Paperback Classics"] * 5)
    updates = clean_publishers_and_isbns(db)[0]
    db.publishers.update(updates)
    assert not clean_publishers_and_isbns(db)[0]
