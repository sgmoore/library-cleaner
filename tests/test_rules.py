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


def test_scan_epubs_detects_shifted_glyphs_and_ocr_case(tmp_path):
    import zipfile
    from rules import scan_epubs_parallel

    def make_epub(name, body_text):
        ep = tmp_path / name
        with zipfile.ZipFile(ep, "w") as z:
            z.writestr("content.opf", "<package><metadata><dc:language>fra</dc:language></metadata></package>")
            z.writestr("ch1.xhtml", f"<html><body><p>{body_text}</p></body></html>")
        return str(ep)

    ep_shifted = make_epub("shifted.epub", "Q·H[LVWH Q·LPSRUWH M·DYDQoDLV Q·H[LVWH Q·LPSRUWH M·DYDQoDLV")
    ep_case = make_epub("ocr_case.epub", "LES CHRONIqUES DE LA STaTION DES DRaGONS ET DU VISaGE DE GAReIN GAReIN")
    ep_css = make_epub("css_clean.epub", "Texte normal avec style absolute;left:0;margin:0;pt;height:10px;pt;z-index:1;left;margin:2px;top;width:5px;")

    class MiniDB:
        library_path = str(tmp_path)
        def __init__(self, paths): self.paths = paths
        def all_book_ids(self): return list(self.paths)
        def formats(self, bid): return ["EPUB"]
        def format_abspath(self, bid, fmt): return self.paths[bid]
        def field_for(self, f, bid):
            if f == "languages": return ("fra",)
            if f == "authors": return ("Auteur Test",)
            if f == "title": return f"Livre {bid}"
            return None

    broken, _, _, _ = scan_epubs_parallel(MiniDB({1: ep_shifted, 2: ep_case, 3: ep_css}))
    flagged = {bid for _, bid, _, _, _ in broken}
    assert flagged == {1, 2}


def test_check_epub_xml_deep(tmp_path):
    from rules import check_epub_xml_deep
    import zipfile

    def make_epub(name, xhtml):
        ep = tmp_path / name
        with zipfile.ZipFile(ep, "w") as z:
            z.writestr("META-INF/container.xml", '<container><rootfiles><rootfile full-path="content.opf"/></rootfiles></container>')
            z.writestr("content.opf", "<package/>")
            z.writestr("ch1.xhtml", xhtml)
        return str(ep)

    ep_bad = make_epub("bad.epub", "<html><body><p>Texte</div></body></html>")
    ep_ent = make_epub("ent.epub", "<html><body><p>Texte&nbsp;valide</p></body></html>")
    ep_ok = make_epub("ok.epub", "<html><body><p>Texte valide</p></body></html>")

    class MiniDB:
        def __init__(self, paths): self.paths = paths
        def all_book_ids(self): return list(self.paths)
        def formats(self, bid): return ["EPUB"]
        def format_abspath(self, bid, fmt): return self.paths[bid]
        def field_for(self, f, bid): return ("Auteur",) if f == "authors" else f"Livre {bid}"

    hits = check_epub_xml_deep(MiniDB({1: ep_bad, 2: ep_ent, 3: ep_ok}))
    assert [bid for _, bid, _, _ in hits] == [1]

def test_check_epub_xml_deep_cancel(tmp_path):
    from rules import check_epub_xml_deep
    import zipfile

    ep = tmp_path / "ok.epub"
    with zipfile.ZipFile(ep, "w") as z:
        z.writestr("META-INF/container.xml", '<container><rootfiles><rootfile full-path="content.opf"/></rootfiles></container>')
        z.writestr("content.opf", "<package/>")
        z.writestr("ch1.xhtml", "<html><body><p>OK</p></body></html>")

    class MiniDB:
        def all_book_ids(self): return list(range(1, 30))
        def formats(self, bid): return ["EPUB"]
        def format_abspath(self, bid, fmt): return str(ep)
        def field_for(self, f, bid): return ("Auteur",) if f == "authors" else f"Livre {bid}"

    assert check_epub_xml_deep(MiniDB(), progress_cb=lambda cur, tot: False) is None


def test_scan_epubs_ignores_email_and_web_addresses(tmp_path):
    import zipfile
    from rules import _inspect_single_epub
    ep = tmp_path / "addresses.epub"
    addresses = " ".join([
        "overload@accu.org", "matthew.dodkins@gmail.com", "pjfloyd@wanadoo.fr", "coder@hussar.me.uk",
        "http://example.org/~jsmith/page", "https://example.com/a?id=x1yz", "www.site.net/~a|b", "example.com/~editor",
        "first.last+news@sub.domain.co.uk", "<steve@arventech.com>".replace("<", "&lt;").replace(">", "&gt;"),
    ])
    with zipfile.ZipFile(ep, "w") as z:
        z.writestr("colophon.xhtml", f"<html><body><p>Contact: {addresses}</p></body></html>")
    assert _inspect_single_epub((1, str(ep), True, False))[1] == []
