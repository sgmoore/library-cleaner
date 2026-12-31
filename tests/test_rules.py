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
