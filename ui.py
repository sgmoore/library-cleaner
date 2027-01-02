import glob, hashlib, html, json, os, re, shutil, sqlite3, time, zipfile
from collections import defaultdict
from qt.core import QApplication, QCheckBox, QDialog, QVBoxLayout, QHBoxLayout, QWidget, QLabel, QLineEdit, QTreeWidget, QTreeWidgetItem, QHeaderView, QFileDialog, QPushButton, QMessageBox, QProgressDialog, QMenu, QIcon, QPixmap, QBrush, QColor, QTimer, Qt
from calibre.constants import config_dir
from calibre.gui2.actions import InterfaceAction
from calibre.utils.localization import get_lang
from calibre_plugins.library_cleaner import LibraryCleanerPlugin
from calibre_plugins.library_cleaner.rules import BAD_RE, norm, strip_accents, is_mono_pseudo, clean_title, clean_authors, clean_author_case, find_alien_books, scan_epubs_parallel, find_redundant_mobi, find_series_merges, find_duplicate_series_indices, clean_publishers_and_isbns, clean_library_tags, upgrade_covers_from_epub, clean_comments_and_recycle_asins, clean_all_identifiers, polish_publishers_and_small_covers, check_disk_integrity, check_epub_xml_deep
from calibre_plugins.library_cleaner.dedup import find_duplicates, find_author_merges

IS_FR = (get_lang() or '').lower().startswith('fr')
def tr(en, fr): return fr if IS_FR else en

def backup_dir(db):
    # Kept in calibre's plugins folder so that the library holds only books. The path
    # is part of the name because a copy of a library has the same library_id.
    path = os.path.normcase(os.path.abspath(db.backend.library_path))
    return os.path.join(config_dir, 'plugins', 'library_cleaner_backups', f'{db.library_id}_{hashlib.sha1(path.encode("utf-8")).hexdigest()[:8]}')

def find_backups(*dirs):
    # Oldest first. Earlier versions saved backups in the library folder itself
    baks = [p for d in dirs for p in glob.glob(os.path.join(glob.escape(d), 'metadata.db.bak_*')) if re.search(r'metadata\.db\.bak_\d+$', p)]
    return sorted(baks, key=lambda p: int(p.rsplit('_', 1)[1]))

class LibraryCleanerAction(InterfaceAction):
    name = 'Library Cleaner'
    action_spec = ('Library Cleaner', None, tr('Library Cleaner: Calibre Library Hygiene', 'Library Cleaner : Hygiène de Bibliothèque Calibre'), ())
    action_type = 'current'
    action_add_menu = False
    def genesis(self):
        px = QPixmap()
        px.loadFromData(self.load_resources(['images/icon.png'])['images/icon.png'])
        self.qaction.setIcon(QIcon(px))
        self.qaction.triggered.connect(self.show_dialog)
        self.dlg = None

    def library_changed(self, db):
        # The scan results belong to the previous library
        if self.dlg is not None: self.dlg.close()

    def show_dialog(self):
        if self.dlg is not None:
            self.dlg.showNormal(); self.dlg.raise_(); self.dlg.activateWindow()
            return
        db = self.gui.current_db.new_api
        prog = QProgressDialog(tr('1/6 Scanning titles and authors...', '1/6 Analyse des titres et auteurs...'), None, 0, 6, self.gui)
        prog.setWindowTitle('Library Cleaner'); prog.setWindowModality(Qt.WindowModality.WindowModal); prog.setMinimumDuration(0); prog.setValue(0); QApplication.processEvents()
        try:
            ver_str = '.'.join(map(str, LibraryCleanerPlugin.version)) + getattr(LibraryCleanerPlugin, 'version_suffix', '')
            dlg = QDialog(self.gui); dlg.setWindowTitle(f'Library Cleaner v{ver_str}'); dlg.resize(960, 640)
            dlg.setWindowFlags(dlg.windowFlags() | Qt.WindowType.WindowMinMaxButtonsHint)
            dlg.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
            def lib_state(): return db.all_field_for('last_modified', db.all_book_ids())
            scanned_state = lib_state()
            lay = QVBoxLayout(dlg); w1 = QWidget(); l1 = QVBoxLayout(w1)
            lbl_hdr = QLabel(); lbl_hdr.setWordWrap(True); l1.addWidget(lbl_hdr)
            hf = QHBoxLayout()
            txt_filter = QLineEdit()
            txt_filter.setPlaceholderText(tr('Filter books, authors, or values...', 'Filtrer par livre, auteur ou valeur...'))
            txt_filter.setClearButtonEnabled(True); hf.addWidget(txt_filter)
            b_all = QPushButton(tr('Check Visible', 'Tout cocher'))
            b_none = QPushButton(tr('Uncheck Visible', 'Tout décocher'))
            hf.addWidget(b_all); hf.addWidget(b_none); l1.addLayout(hf)
            tree = QTreeWidget()
            tree.setHeaderLabels([tr('Category / Book', 'Catégorie / Livre'), tr('Current Value', 'Valeur actuelle'), tr('Proposed Value', 'Valeur proposée')])
            tree.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
            tree.setColumnWidth(1, 230); tree.setColumnWidth(2, 230); l1.addWidget(tree)
            self.chk_subcoll = QCheckBox(tr('Extract publisher sub-collections as tags', 'Extraire les sous-collections d\'éditeurs en tags'))
            self.chk_subcoll.setChecked(False); l1.addWidget(self.chk_subcoll)
            self.chk_init = QCheckBox(tr('Space author initials (e.g. H.Y. → H. Y.)', 'Espacer les initiales des auteurs (ex. H.Y. → H. Y.)'))
            self.chk_init.setChecked(True); l1.addWidget(self.chk_init)
            self.chk_cov = QCheckBox(tr('Also replace missing or low-res covers (< 300x450) from EPUB', 'Remplacer aussi les couvertures manquantes ou basse résolution (< 300x450) depuis l\'EPUB'))
            l1.addWidget(self.chk_cov)
            self.chk_mobi = QCheckBox(tr('Also remove unencrypted redundant MOBI/PRC when EPUB exists', 'Purger aussi les MOBI/PRC non chiffrés redondants si un EPUB existe'))
            l1.addWidget(self.chk_mobi)
            self.chk_xml = QCheckBox(tr('Deep XML check inside EPUB/KEPUB (slow — catches broken XHTML/OPF)', 'Vérification XML approfondie des EPUB/KEPUB (lent — balises/OPF cassés)'))
            l1.addWidget(self.chk_xml)
            t_fix = {b: clean_title(db.field_for('title', b)) for b in db.all_book_ids() if clean_title(db.field_for('title', b)) != db.field_for('title', b)}
            a_fix = {b: tuple(clean_author_case(x) for x in clean_authors(db.field_for('authors', b))) for b in db.all_book_ids() if tuple(clean_author_case(x) for x in clean_authors(db.field_for('authors', b))) != db.field_for('authors', b)}
            aliens = find_alien_books(db)
            prog.setValue(1); prog.setLabelText(tr('2/6 Parallel EPUB scan...', '2/6 Analyse parallèle des EPUB...')); QApplication.processEvents()
            broken_ocr, lang_fix, pub_fix, bad_books = scan_epubs_parallel(db)
            disk_issues = check_disk_integrity(db)
            prog.setValue(3); prog.setLabelText(tr('4/6 Series, publishers & tags...', '4/6 Séries, éditeurs et tags...')); QApplication.processEvents()
            ser_upd, _ = find_series_merges(db); ser_dups = find_duplicate_series_indices(db)
            pub_clean, subcoll_tags, isbn_upd, _, _ = clean_publishers_and_isbns(db)
            base_tags_upd, _ = clean_library_tags(db)
            def compute_tags_upd():
                res = {k: list(v) for k, v in base_tags_upd.items()}
                if self.chk_subcoll.isChecked():
                    for b_id, t_list in (subcoll_tags or {}).items():
                        bt = list(res.get(b_id, db.field_for('tags', b_id) or []))
                        for ti in t_list:
                            if ti not in bt: bt.append(ti)
                        res[b_id] = bt
                return res
            tags_upd = compute_tags_upd()
            prog.setValue(4); prog.setLabelText(tr('5/6 Comments & identifiers...', '5/6 Résumés et identifiants...')); QApplication.processEvents()
            comm_upd, amz_id_upd, amz_recycled = clean_comments_and_recycle_asins(db)
            id_upd = clean_all_identifiers(db, isbn_upd, amz_id_upd)
            mobi_candidates = find_redundant_mobi(db)
            prog.setValue(5); prog.setLabelText(tr('6/6 Duplicates & authors...', '6/6 Doublons et auteurs...')); QApplication.processEvents()
            books, pairs, acounts = find_duplicates(db); a_merges = find_author_merges(db)
            def b_lbl(bid):
                t = db.field_for('title', bid) or ''; au = ', '.join(db.field_for('authors', bid) or ())
                return f"[{bid}] {t} ({au})" if au else f"[{bid}] {t}"
            def snip(s, n=65):
                s = ' '.join(re.sub(r'<[^>]+>', ' ', str(s or '')).split())
                return (s[:n-1] + '…') if len(s) > n else s
            cat_nodes = {}
            def add_cat(key, le, lf, rows):
                if not rows: return
                p = QTreeWidgetItem(tree, [f"{tr(le, lf)} ({len(rows)})", "", ""])
                p.setFlags(p.flags() | Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsAutoTristate)
                p.setCheckState(0, Qt.CheckState.Checked); f = p.font(0); f.setBold(True); p.setFont(0, f)
                for ik, c0, c1, c2 in rows:
                    ch = QTreeWidgetItem(p, [c0, c1, c2]); ch.setFlags(ch.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                    ch.setCheckState(0, Qt.CheckState.Checked); ch.setData(0, Qt.ItemDataRole.UserRole, (key, ik))
                cat_nodes[key] = p
            add_cat('title', 'Titles cleaned', 'Titres nettoyés', [(b, b_lbl(b), snip(db.field_for('title', b)), snip(v)) for b, v in sorted(t_fix.items())])
            add_cat('authors', 'Authors cleaned', 'Auteurs nettoyés', [(b, b_lbl(b), ', '.join(db.field_for('authors', b) or ()), ', '.join(v)) for b, v in sorted(a_fix.items())])
            add_cat('a_merges', 'Authors merged', 'Auteurs fusionnés', [(s, f"{s} -> {d}", s, d) for s, d in sorted(a_merges.items())])
            def dup_rank(x):
                return (not (len(x['auths'])==1 and BAD_RE.match(x['auths'][0])), not is_mono_pseudo(x['auths'], acounts), max((acounts[a] for a in x['auths']), default=0), 'KEPUB' in x['fmts'], x['raw_t'] != strip_accents(x['raw_t']), len(x['fmts']), -x['id'])
            pairs = [tuple(sorted((a, b), key=dup_rank, reverse=True)) for a, b in pairs]
            manual_keep = set()
            def pair_cols(a, b):
                return (f"[{', '.join(a['auths'])}] #{a['id']} <- #{b['id']}", f"[{tr('KEEP', 'GARDER')} #{a['id']}] {snip(a['raw_t'], 36)}", f"[{tr('MERGE', 'FUSIONNER')} #{b['id']}] {snip(b['raw_t'], 34)}")
            add_cat('pairs', 'Duplicate pairs (2x click = swap)', 'Paires de doublons (2x clic = inverser)', [(idx, *pair_cols(a, b)) for idx, (a, b) in enumerate(pairs)])
            if 'pairs' in cat_nodes:
                for _i in range(cat_nodes['pairs'].childCount()):
                    _ch = cat_nodes['pairs'].child(_i)
                    for _c in range(3): _ch.setToolTip(_c, tr('Double-click to swap which book is kept', 'Double-cliquez pour inverser le livre conservé'))
            def on_tree_dblclick(item, _col):
                ud = item.data(0, Qt.ItemDataRole.UserRole)
                if not ud or ud[0] != 'pairs': return
                idx = ud[1]; a, b = pairs[idx]; pairs[idx] = (b, a)
                manual_keep.discard(a['id']); manual_keep.add(b['id'])
                c0, c1, c2 = pair_cols(b, a)
                item.setText(0, c0); item.setText(1, c1); item.setText(2, c2)
            tree.itemDoubleClicked.connect(on_tree_dblclick)
            add_cat('lang', 'Languages', 'Langues', [(b, b_lbl(b), ', '.join(db.field_for('languages', b) or ()) or '—', ', '.join(v)) for b, v in sorted(lang_fix.items())])
            add_cat('pubdate', 'Publication dates', 'Dates de publication', [(b, b_lbl(b), (str(db.field_for('pubdate', b).year) if getattr(db.field_for('pubdate', b), 'year', 0) >= 1450 else '—'), str(v.year)) for b, v in sorted(pub_fix.items())])
            add_cat('series', 'Series merged', 'Séries fusionnées', [(b, b_lbl(b), db.field_for('series', b) or '—', v) for b, v in sorted(ser_upd.items())])
            add_cat('publisher', 'Publishers', 'Éditeurs', [(b, b_lbl(b), db.field_for('publisher', b) or '—', v or tr('(cleared)', '(effacé)')) for b, v in sorted(pub_clean.items())])
            add_cat('identifiers', 'Identifiers', 'Identifiants', [(b, b_lbl(b), snip(db.field_for('identifiers', b) or {}), snip(v)) for b, v in sorted(id_upd.items())])
            add_cat('tags', 'Tags', 'Tags', [(b, b_lbl(b), snip(', '.join(db.field_for('tags', b) or ())), snip(', '.join(v))) for b, v in sorted(tags_upd.items())])
            add_cat('comments', 'Summaries', 'Résumés', [(b, b_lbl(b), snip(db.field_for('comments', b)), snip(v) if v else tr('(fake summary cleared)', '(faux résumé effacé)')) for b, v in sorted(comm_upd.items())])
            add_cat('mobi', 'Redundant MOBI/PRC', 'MOBI/PRC redondants', [(b, b_lbl(b), ', '.join(fmts), tr('Remove MOBI/PRC (EPUB kept)', 'Supprimer MOBI/PRC (EPUB conservé)')) for b, fmts in sorted(mobi_candidates.items())])
            b_warn, b_info = QBrush(QColor('#e06d06')), QBrush(QColor('#2b7de9'))
            bad_lbl = {'no_fmt': tr('NO FORMAT', 'SANS FORMAT'), 'fake_mobi': tr('FAKE EPUB: MOBI', 'FAUX EPUB : MOBI'), 'fake_pdf': tr('FAKE EPUB: PDF', 'FAUX EPUB : PDF'), 'bad_zip': tr('CORRUPT EPUB', 'EPUB CORROMPU'), 'bad_xml': tr('CORRUPT XML', 'XML CORROMPU')}
            disk_lbl = {'missing_file': tr('MISSING FILE', 'FICHIER MANQUANT'), 'orphan_book': tr('ORPHAN FOLDER', 'DOSSIER ORPHELIN'), 'orphan_author': tr('EMPTY AUTHOR DIR', 'DOSSIER AUTEUR VIDE'), 'untracked_file': tr('UNTRACKED FILE', 'FICHIER NON RÉFÉRENCÉ')}
            alien_lbl = {'alien': tr('NON-BOOK', 'INTRUS'), 'swapped': tr('TITLE/AUTHOR SWAP', 'INVERSION TITRE/AUTEUR'), 'same_ta': tr('AUTHOR = TITLE', 'AUTEUR = TITRE')}
            info_groups = [
                ('Disk / SQLite integrity', 'Intégrité Disque / SQLite', b_warn, [(f"[{disk_lbl.get(k, k)}] {b_lbl(bid) if bid else path_str}", path_str, info_str, b_warn, f"[{disk_lbl.get(k, k)}]\n{path_str}\n{info_str}", [bid] if bid else [], disk_lbl.get(k, k)) for k, bid, path_str, info_str in disk_issues]),
                ('Empty books & invalid EPUBs', 'Fiches sans format & faux EPUB', b_warn, [(f"[{bad_lbl.get(k, k)}] {b_lbl(bid)}", astr, f"[{tr('Title', 'Titre')}] {t}", b_warn, f"{b_lbl(bid)}\n{tr('Author', 'Auteur')}: {astr}  |  {tr('Title', 'Titre')}: {t}", [bid], bad_lbl.get(k, k)) for k, bid, astr, t in bad_books]),
                ('Text / OCR glitches', 'Anomalies Texte / OCR', b_warn, [(b_lbl(bid), f"{cnt} glitches", ', '.join(ex), b_warn, f"{b_lbl(bid)} ({cnt} glitches)\n" + "\n".join(ex), [bid], None) for cnt, bid, astr, t, ex in broken_ocr]),
                ('Non-books & T/A swaps', 'Intrus & Inversions T/A', b_warn if any(k == 'alien' for k, *_ in aliens) else b_info, [(f"[{alien_lbl.get(k, k)}] {b_lbl(bid)}", astr, f"[{tr('Title', 'Titre')}] {t}", b_warn if k == 'alien' else b_info, f"{b_lbl(bid)}\n{tr('Author', 'Auteur')}: {astr}  |  {tr('Title', 'Titre')}: {t}", [bid], alien_lbl.get(k, k)) for k, bid, astr, t in aliens]),
                ('Series volume conflicts', 'Conflits de tomes', b_info, [(f"{sn} #{', '.join(f'{n:g}' for n in nums)}", f"IDs: {', '.join(map(str, ids))}", tr('Manual review', 'Vérification manuelle'), b_info, "", [[bid for n, bid, _ in items if n == num] for num in nums], None) for sn, nums, items in ser_dups for ids in [sorted(bid for n, bid, _ in items if n in nums)]]),
            ]
            info_rows = sum(len(g[3]) for g in info_groups)
            bad_node = {'pi': None, 'base': len(bad_books), 'sub': None}
            for le, lf, pbr, grows in info_groups:
                if not grows and le != 'Empty books & invalid EPUBs': continue
                pi = QTreeWidgetItem(tree, [f"{tr(le, lf)} ({len(grows)})", "", ""])
                if le == 'Empty books & invalid EPUBs': bad_node['pi'] = pi; pi.setHidden(not grows)
                fi = pi.font(0); fi.setBold(True); pi.setFont(0, fi); pi.setForeground(0, pbr)
                pi.setFlags(pi.flags() | Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsAutoTristate); pi.setCheckState(0, Qt.CheckState.Unchecked)
                kinds = {}  # a sub-heading per type, with its own tick box
                for c0, c1, c2, cbr, tip, ids, kind in grows:
                    parent = pi
                    if kind:
                        if kind not in kinds:
                            sub = kinds[kind] = QTreeWidgetItem(pi, [kind, "", ""]); sub.setForeground(0, cbr)
                            sub.setFlags(sub.flags() | Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsAutoTristate); sub.setCheckState(0, Qt.CheckState.Unchecked)
                        parent = kinds[kind]
                    ci = QTreeWidgetItem(parent, [c0, c1, c2])
                    ci.setData(0, Qt.ItemDataRole.UserRole + 1, ids)
                    ci.setFlags(ci.flags() | Qt.ItemFlag.ItemIsUserCheckable); ci.setCheckState(0, Qt.CheckState.Unchecked)
                    for col in range(3):
                        ci.setForeground(col, cbr)
                        if tip: ci.setToolTip(col, tip)
                for kind, sub in kinds.items(): sub.setText(0, f"{kind} ({sub.childCount()})")
            def get_checked_keys(cat):
                p = cat_nodes.get(cat)
                return {p.child(i).data(0, Qt.ItemDataRole.UserRole)[1] for i in range(p.childCount()) if p.child(i).checkState(0) == Qt.CheckState.Checked} if p else set()
            def books_named(field, names):
                found = set()
                for name in names:
                    item_id = db.get_item_id(field, name)
                    if item_id is not None: found |= set(db.books_for_field(field, item_id))
                return found
            def related_books(item):
                # The sets of books that belong together, and whether they are worth showing as groups
                ud = item.data(0, Qt.ItemDataRole.UserRole)
                if not ud:
                    ids = item.data(0, Qt.ItemDataRole.UserRole + 1) or []
                    if ids and isinstance(ids[0], list): return [set(g) for g in ids], True  # volume conflicts
                    return [set(ids)], False
                key, ik = ud
                if key == 'pairs': return [{b['id'] for b in pairs[ik]}], True
                if key == 'a_merges':
                    # Both spellings, plus any other spelling being merged into the same one
                    targets = {a_merges[ik], base_a_merges.get(ik, a_merges[ik])}
                    return [books_named('authors', targets | {src for src, dst in a_merges.items() if dst == a_merges[ik]})], True
                if key == 'series':
                    target = ser_upd[ik]
                    return [{ik} | books_named('series', {target} | {db.field_for('series', b) for b, v in ser_upd.items() if v == target and db.field_for('series', b)})], True
                return [{ik}], False
            def leaves(node):
                # The rows under a heading, however deeply they are nested
                return [row for i in range(node.childCount()) for row in (leaves(node.child(i)) or [node.child(i)])]
            def ticked(section):
                return [row for row in leaves(section) if row.checkState(0) == Qt.CheckState.Checked]
            def mark_books(items):
                existing = set(db.all_book_ids())
                found = [related_books(item) for item in items]
                groups = []  # groups that share a book become one
                for sets, _ in found:
                    for g in sets:
                        g = g & existing
                        if not g: continue
                        for other in [o for o in groups if o & g]:
                            g |= other; groups.remove(other)
                        groups.append(g)
                if not groups:
                    QMessageBox.information(dlg, 'Library Cleaner', tr('There are no books to mark.', 'Aucun livre à marquer.'))
                    return
                # As Find Duplicates does: one label per group gives each its own coloured mark, and
                # sorting by mark puts it together. Only within a single section that has groups
                grouped = all(g for _, g in found) and len({item.parent().text(0) for item in items}) == 1
                if grouped:
                    marks = {b: f'library_cleaner_{n:04d}' for n, g in enumerate(groups, 1) for b in g}
                else:
                    marks = {b: 'true' for g in groups for b in g}
                self.gui.current_db.set_marked_ids(marks)
                if grouped: self.gui.library_view.multisort((('marked', True), ('authors', True), ('title', True)))
                self.gui.search.set_search_string('marked:true')
            def show_mark_menu(pos):
                item = tree.itemAt(pos)
                if item is None: return
                heading = item.childCount() > 0 or item.parent() is None
                section = item if heading else item.parent()
                if not heading: this = (tr('Mark books for this entry', 'Marquer les livres de cette ligne'), [item])
                else: this = (tr('Mark books under this heading', 'Marquer les livres sous ce titre'), leaves(item) if item.parent() else [])
                every = [ch for i in range(tree.topLevelItemCount()) if not tree.topLevelItem(i).isHidden() for ch in ticked(tree.topLevelItem(i))]
                menu = QMenu(tree)
                for label, items in [
                        this,
                        (tr('Mark books for ticked entries in this section', 'Marquer les livres des lignes cochées de cette section'), ticked(section)),
                        (tr('Mark books for all ticked entries', 'Marquer les livres de toutes les lignes cochées'), every)]:
                    act = menu.addAction(label); act.setEnabled(bool(items))
                    act.triggered.connect(lambda _=False, items=items: mark_books(items))
                menu.exec(tree.viewport().mapToGlobal(pos))
            tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            tree.customContextMenuRequested.connect(show_mark_menu)
            def filter_rows(node, q):
                vis = 0
                for j in range(node.childCount()):
                    ch = node.child(j)
                    if ch.childCount():
                        vis += filter_rows(ch, q)
                        continue
                    hay = strip_accents(f"{ch.text(0)} {ch.text(1)} {ch.text(2)}".lower())
                    hide = bool(q) and (q not in hay)
                    ch.setHidden(hide)
                    if not hide: vis += 1
                node.setHidden(vis == 0)
                if q and vis > 0: node.setExpanded(True)
                return vis
            def apply_filter():
                q = strip_accents(txt_filter.text().strip().lower())
                for i in range(tree.topLevelItemCount()):
                    top = tree.topLevelItem(i)
                    if top is cat_nodes.get('mobi') and not self.chk_mobi.isChecked():
                        top.setHidden(True); continue
                    filter_rows(top, q)
            def set_visible_checks(state):
                tree.blockSignals(True)
                for p in (tree.topLevelItem(i) for i in range(tree.topLevelItemCount())):
                    if p.isHidden(): continue
                    for ch in leaves(p):
                        if not ch.isHidden(): ch.setCheckState(0, state)
                tree.blockSignals(False); update_summary()
            b_all.clicked.connect(lambda: set_visible_checks(Qt.CheckState.Checked))
            b_none.clicked.connect(lambda: set_visible_checks(Qt.CheckState.Unchecked))
            txt_filter.textChanged.connect(apply_filter)
            cov_state = {'data': None}
            def get_cov_upd():
                if cov_state['data'] is None:
                    pc = QProgressDialog(tr('Scanning EPUB covers...', 'Analyse des couvertures dans les EPUB...'), None, 0, 0, dlg)
                    pc.setWindowModality(Qt.WindowModality.WindowModal); pc.setMinimumDuration(0); QApplication.processEvents()
                    c1 = upgrade_covers_from_epub(db); _, c2 = polish_publishers_and_small_covers(db); c1.update(c2); cov_state['data'] = c1; pc.close()
                return cov_state['data']
            def update_summary():
                apply_filter()
                tot = sum(len(get_checked_keys(k)) for k in cat_nodes if k != 'mobi' or self.chk_mobi.isChecked())
                cs = tr('included (on apply)', 'incluses (au clic)') if self.chk_cov.isChecked() else tr('off', 'non')
                lbl_hdr.setText(tr(f"<b>Selected: {tot}</b> | Titles: {len(t_fix)} | Authors: {len(a_fix)}+{len(a_merges)} | Dups: {len(pairs)} | Lang: {len(lang_fix)} | Dates: {len(pub_fix)} | Series: {len(ser_upd)} | Pub: {len(pub_clean)} | IDs: {len(id_upd)} (recycled: {amz_recycled}) | Tags: {len(tags_upd)} | Summaries: {len(comm_upd)} | Covers: {cs} | Alerts: {info_rows}", f"<b>Sélectionnés : {tot}</b> | Titres : {len(t_fix)} | Auteurs : {len(a_fix)}+{len(a_merges)} | Doublons : {len(pairs)} | Langues : {len(lang_fix)} | Dates : {len(pub_fix)} | Séries : {len(ser_upd)} | Éditeurs : {len(pub_clean)} | IDs : {len(id_upd)} (recyclés : {amz_recycled}) | Tags : {len(tags_upd)} | Résumés : {len(comm_upd)} | Couvertures : {cs} | Alertes : {info_rows}"))
            base_a_merges = dict(a_merges)
            def rebuild_authors_for_initials():
                sp = self.chk_init.isChecked()
                sb = tree.verticalScrollBar(); scroll_pos = sb.value()
                exp_state = {k: nd.isExpanded() for k, nd in cat_nodes.items()}
                a_fix.clear(); a_merges.clear()
                for _b in db.all_book_ids():
                    _cur = db.field_for('authors', _b)
                    _nxt = tuple(clean_author_case(x, sp) for x in clean_authors(_cur, sp))
                    if _nxt != _cur: a_fix[_b] = _nxt
                for sr, ds in base_a_merges.items():
                    ds2 = ds if sp else re.sub(r'\b([A-Za-zÀ-ÿ])\.\s+(?=[A-Za-zÀ-ÿ]\.)', r'\1.', ds)
                    if sr != ds2: a_merges[sr] = ds2
                tree.blockSignals(True); tree.setUpdatesEnabled(False)
                for _k, _le, _lf, _rows in [('authors', 'Authors cleaned', 'Auteurs nettoyés', [(b, b_lbl(b), ', '.join(db.field_for('authors', b) or ()), ', '.join(v)) for b, v in sorted(a_fix.items())]), ('a_merges', 'Authors merged', 'Auteurs fusionnés', [(sr, f"{sr} -> {ds}", sr, ds) for sr, ds in sorted(a_merges.items())])]:
                    _p = cat_nodes.get(_k)
                    if not _p: continue
                    _unchecked = {_p.child(i).data(0, Qt.ItemDataRole.UserRole)[1] for i in range(_p.childCount()) if _p.child(i).checkState(0) == Qt.CheckState.Unchecked}
                    _p.takeChildren(); _p.setText(0, f"{tr(_le, _lf)} ({len(_rows)})"); _p.setHidden(len(_rows) == 0)
                    for ik, c0, c1, c2 in _rows:
                        ch = QTreeWidgetItem(_p, [c0, c1, c2]); ch.setFlags(ch.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                        ch.setCheckState(0, Qt.CheckState.Unchecked if ik in _unchecked else Qt.CheckState.Checked); ch.setData(0, Qt.ItemDataRole.UserRole, (_k, ik))
                tree.setUpdatesEnabled(True); tree.blockSignals(False); update_summary()
                for k, was_exp in exp_state.items():
                    if k in cat_nodes: cat_nodes[k].setExpanded(was_exp)
                QApplication.processEvents(); sb.setValue(scroll_pos)
            def rebuild_tags_for_subcoll():
                sb = tree.verticalScrollBar(); scroll_pos = sb.value()
                tags_upd.clear(); tags_upd.update(compute_tags_upd())
                _p = cat_nodes.get('tags')
                if _p:
                    was_exp = _p.isExpanded()
                    _unchecked = {_p.child(i).data(0, Qt.ItemDataRole.UserRole)[1] for i in range(_p.childCount()) if _p.child(i).checkState(0) == Qt.CheckState.Unchecked}
                    _rows = [(b, b_lbl(b), ', '.join(db.field_for('tags', b) or ()), ', '.join(v)) for b, v in sorted(tags_upd.items())]
                    tree.blockSignals(True); tree.setUpdatesEnabled(False)
                    _p.takeChildren(); _p.setText(0, f"{tr('Tags cleaned', 'Tags nettoyés')} ({len(_rows)})"); _p.setHidden(len(_rows) == 0)
                    for ik, c0, c1, c2 in _rows:
                        ch = QTreeWidgetItem(_p, [c0, c1, c2]); ch.setFlags(ch.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                        ch.setCheckState(0, Qt.CheckState.Unchecked if ik in _unchecked else Qt.CheckState.Checked); ch.setData(0, Qt.ItemDataRole.UserRole, ('tags', ik))
                    tree.setUpdatesEnabled(True); tree.blockSignals(False); _p.setExpanded(was_exp)
                update_summary(); QApplication.processEvents(); sb.setValue(scroll_pos)
            # Ticking a section emits itemChanged once per row, so refresh once after the last one
            summary_timer = QTimer(dlg); summary_timer.setSingleShot(True); summary_timer.timeout.connect(update_summary)
            tree.itemChanged.connect(lambda *_: summary_timer.start(0)); self.chk_subcoll.toggled.connect(rebuild_tags_for_subcoll); self.chk_init.toggled.connect(rebuild_authors_for_initials); self.chk_cov.toggled.connect(update_summary); self.chk_mobi.toggled.connect(update_summary); update_summary()
            xml_state = {'data': None}
            def toggle_xml_check():
                nonlocal info_rows
                pi = bad_node['pi']
                if self.chk_xml.isChecked():
                    if xml_state['data'] is None:
                        px = QProgressDialog(tr('Deep XML check inside EPUB/KEPUB...', 'Vérification XML approfondie des EPUB/KEPUB...'), tr('Cancel', 'Annuler'), 0, 100, dlg)
                        px.setWindowModality(Qt.WindowModality.WindowModal); px.setMinimumDuration(0); px.show(); QApplication.processEvents()
                        def _cb(cur, tot):
                            px.setValue(int(cur * 100 / max(1, tot))); QApplication.processEvents()
                            return not px.wasCanceled()
                        xml_state['data'] = check_epub_xml_deep(db, _cb); px.close()
                    if xml_state['data'] is None:
                        self.chk_xml.blockSignals(True); self.chk_xml.setChecked(False); self.chk_xml.blockSignals(False)
                        return
                    hits = xml_state['data']
                    if hits and bad_node['sub'] is None:
                        lbl_x = bad_lbl['bad_xml']
                        sub = bad_node['sub'] = QTreeWidgetItem(pi, [f'{lbl_x} ({len(hits)})', '', '']); sub.setForeground(0, b_warn)
                        sub.setFlags(sub.flags() | Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsAutoTristate); sub.setCheckState(0, Qt.CheckState.Unchecked)
                        for k, bid, astr, t in hits:
                            ci = QTreeWidgetItem(sub, [f'[{lbl_x}] {b_lbl(bid)}', astr, f"[{tr('Title', 'Titre')}] {t}"])
                            ci.setData(0, Qt.ItemDataRole.UserRole + 1, [bid]); ci.setFlags(ci.flags() | Qt.ItemFlag.ItemIsUserCheckable); ci.setCheckState(0, Qt.CheckState.Unchecked)
                            for col in range(3): ci.setForeground(col, b_warn); ci.setToolTip(col, f'{b_lbl(bid)}' + chr(10) + f'{astr} | {t}')
                        info_rows += len(hits)
                elif bad_node['sub'] is not None:
                    info_rows -= bad_node['sub'].childCount(); pi.removeChild(bad_node['sub']); bad_node['sub'] = None
                tot_b = bad_node['base'] + (bad_node['sub'].childCount() if bad_node['sub'] else 0)
                pi.setText(0, f"{tr('Empty books & invalid EPUBs', 'Fiches sans format & faux EPUB')} ({tot_b})"); pi.setHidden(tot_b == 0); update_summary()
            self.chk_xml.toggled.connect(toggle_xml_check)
            def export_dry_run():
                fn, _ = QFileDialog.getSaveFileName(dlg, tr('Export Dry-Run Report', 'Exporter le rapport Dry-Run'), os.path.expanduser('~/library_cleaner_dry_run.tsv'), 'TSV / Text (*.tsv *.txt)')
                if not fn: return
                lines = [f"# Library Cleaner v{ver_str}", "Category\tChecked\tItem\tCurrent\tProposed"]
                for i in range(tree.topLevelItemCount()):
                    top = tree.topLevelItem(i); cn = top.text(0)
                    is_off_mobi = (top is cat_nodes.get('mobi') and not self.chk_mobi.isChecked())
                    for ch in leaves(top):
                        cn = f"{top.text(0)} / {ch.parent().text(0)}" if ch.parent().parent() else top.text(0)
                        ck = 'NO' if is_off_mobi else (('YES' if ch.checkState(0) == Qt.CheckState.Checked else 'NO') if ch.data(0, Qt.ItemDataRole.UserRole) else 'INFO')
                        lines.append(f"{cn}\t{ck}\t{ch.text(0)}\t{ch.text(1)}\t{ch.text(2)}")
                open(fn, 'w', encoding='utf-8').write('\n'.join(lines) + '\n')
                QMessageBox.information(dlg, 'Library Cleaner', tr(f'Dry-run report exported to:\n{fn}', f'Rapport dry-run exporté vers :\n{fn}'))

            hb = QHBoxLayout()
            b_exp = QPushButton(tr('Export Dry-Run Report (.tsv)', 'Exporter le rapport Dry-Run (.tsv)')); b_exp.clicked.connect(export_dry_run); hb.addWidget(b_exp)
            b1 = QPushButton(tr('Back Up and Apply Selected Changes', 'Sauvegarder et Appliquer la Sélection')); hb.addWidget(b1); l1.addLayout(hb)
            _ld0 = getattr(db, 'library_path', None) or db.backend.library_path
            b_rest = QPushButton(tr('Restore Last Backup (DB + Trash + Covers)', 'Restaurer le Dernier Backup (Base + Corbeille + Couvertures)'))
            b_rest.setEnabled(bool(find_backups(backup_dir(db), _ld0))); l1.addWidget(b_rest)
            def restore_last_bak():
                lib_dir = getattr(db, 'library_path', None) or db.backend.library_path
                baks = find_backups(backup_dir(db), lib_dir)
                if not baks:
                    QMessageBox.information(dlg, 'Library Cleaner', tr('No backup found for this library.', 'Aucun backup trouvé pour cette bibliothèque.'))
                    return
                last_bak = baks[-1]
                bak_dir = os.path.dirname(last_bak)  # the other backup files sit beside it
                ans = QMessageBox.question(
                    dlg, 'Library Cleaner',
                    tr(f'Restore {os.path.basename(last_bak)} and recover deleted book folders from .caltrash? The library will be reloaded.',
                       f'Restaurer {os.path.basename(last_bak)} et replacer les dossiers supprimés depuis .caltrash ? La bibliothèque sera rechargée.')
                )
                if ans != QMessageBox.StandardButton.Yes:
                    return
                try: db.stop_metadata_backup()
                except Exception: pass
                p_rest = QProgressDialog(tr('1/3 Restoring metadata.db...', '1/3 Restauration de metadata.db...'), None, 0, 3, dlg)
                p_rest.setWindowTitle('Library Cleaner'); p_rest.setWindowModality(Qt.WindowModality.WindowModal); p_rest.setMinimumDuration(0); p_rest.setValue(0); p_rest.show(); QApplication.processEvents()
                # As calibre's own database restore does: stop everything that writes to
                # the database before closing it, then reload the library afterwards
                self.gui.library_view.model().stop_metadata_backup()
                db.backend.prefs.disable_setting = True
                try:
                    db.close()
                except Exception:
                    pass
                target_db = os.path.join(lib_dir, 'metadata.db')
                for suf in ('-wal', '-shm'):
                    if os.path.exists(target_db + suf):
                        os.remove(target_db + suf)
                shutil.copy2(last_bak, target_db)
                p_rest.setValue(1); p_rest.setLabelText(tr('2/3 Recovering books and formats from .caltrash...', '2/3 Récupération des livres et formats depuis .caltrash...')); QApplication.processEvents()
                con = sqlite3.connect(os.path.join(lib_dir, 'metadata.db'))
                trash_b = os.path.join(lib_dir, '.caltrash', 'b')
                trash_f = os.path.join(lib_dir, '.caltrash', 'f')
                disk_by_id = {}
                for auth_dir in os.listdir(lib_dir):
                    ap = os.path.join(lib_dir, auth_dir)
                    if auth_dir.startswith('.') or not os.path.isdir(ap):
                        continue
                    for book_dir in os.listdir(ap):
                        m_id = re.search(r'\((\d+)\)$', book_dir)
                        if m_id:
                            disk_by_id[int(m_id.group(1))] = os.path.join(ap, book_dir)
                restored = 0
                for bid, rel_path in con.execute('SELECT id, path FROM books').fetchall():
                    dest = os.path.join(lib_dir, rel_path)
                    src = os.path.join(trash_b, str(bid))
                    if not os.path.exists(dest):
                        if os.path.isdir(src):
                            os.makedirs(os.path.dirname(dest), exist_ok=True)
                            shutil.move(src, dest)
                            restored += 1
                        elif bid in disk_by_id and os.path.isdir(disk_by_id[bid]):
                            old_parent = os.path.dirname(disk_by_id[bid])
                            os.makedirs(os.path.dirname(dest), exist_ok=True)
                            shutil.move(disk_by_id[bid], dest)
                            restored += 1
                            try:
                                _ds = os.path.join(old_parent, '.DS_Store')
                                if os.path.exists(_ds): os.remove(_ds)
                                os.rmdir(old_parent)
                            except OSError:
                                pass
                ts_bak = os.path.basename(last_bak).split('_')[-1]
                fmt_bak_json = os.path.join(bak_dir, f'.library_cleaner_fmt_{ts_bak}.json')
                if os.path.isfile(fmt_bak_json):
                    try:
                        _jdata = json.loads(open(fmt_bak_json, encoding='utf-8').read())
                        _afmts = _jdata if isinstance(_jdata, list) else _jdata.get('added_fmts', [])
                        _mdirs = [] if isinstance(_jdata, list) else _jdata.get('moved_dirs', [])
                        _keep_tf = None if isinstance(_jdata, list) else set(_jdata.get('pre_trash_f', []))
                        for _bid_f, _fmt_f in _afmts:
                            _rp = con.execute('SELECT path FROM books WHERE id=?', (_bid_f,)).fetchone()
                            if _rp:
                                for _fp in glob.glob(os.path.join(lib_dir, _rp[0], f'*.{_fmt_f.lower()}')):
                                    if os.path.isfile(_fp): os.remove(_fp)
                        for _mv in _mdirs:
                            _src_d = os.path.join(lib_dir, _mv['new_path'])
                            _dst_d = os.path.join(lib_dir, _mv['old_path'])
                            if not os.path.isdir(_src_d):
                                _src_d = _dst_d
                            if not os.path.isdir(_src_d): continue
                            os.makedirs(_dst_d, exist_ok=True)
                            _cur_files = [f for f in os.listdir(_src_d) if f != '.DS_Store']
                            _old_by_ext = {}
                            for _of in _mv.get('old_files', []):
                                _ext = os.path.splitext(_of)[1].lower()
                                _old_by_ext.setdefault(_ext, []).append(_of)
                            for _cf in _cur_files:
                                _ext = os.path.splitext(_cf)[1].lower()
                                _target_name = _old_by_ext[_ext].pop(0) if _old_by_ext.get(_ext) else _cf
                                _sp = os.path.join(_src_d, _cf)
                                _dp = os.path.join(_dst_d, _target_name)
                                if os.path.isfile(_sp) and _sp != _dp:
                                    shutil.move(_sp, _dp)
                                    restored += 1
                            if _src_d != _dst_d:
                                try:
                                    _ds = os.path.join(_src_d, '.DS_Store')
                                    if os.path.exists(_ds): os.remove(_ds)
                                    os.removedirs(_src_d)
                                except OSError: pass
                    except Exception: pass
                    os.remove(fmt_bak_json)
                for fid, bid, fmt, fname in con.execute('SELECT d.id, d.book, d.format, d.name FROM data d').fetchall():
                    rel_p = con.execute('SELECT path FROM books WHERE id=?', (bid,)).fetchone()
                    if rel_p:
                        dest_file = os.path.join(lib_dir, rel_p[0], f"{fname}.{fmt.lower()}")
                        src_dir = os.path.join(trash_f, str(fid))
                        if not os.path.exists(dest_file) and os.path.isdir(src_dir):
                            for fn in os.listdir(src_dir):
                                src_f = os.path.join(src_dir, fn)
                                if os.path.isfile(src_f):
                                    os.makedirs(os.path.dirname(dest_file), exist_ok=True)
                                    shutil.move(src_f, dest_file)
                                    try: os.rmdir(src_dir)
                                    except OSError: pass
                                    restored += 1
                                    break
                for _mv in locals().get('_mdirs', []):
                    _dst_d = os.path.join(lib_dir, _mv['old_path'])
                    if not os.path.isdir(_dst_d): continue
                    _cur_files = [f for f in os.listdir(_dst_d) if f != '.DS_Store']
                    _old_by_ext = {}
                    for _of in _mv.get('old_files', []):
                        _ext = os.path.splitext(_of)[1].lower()
                        _old_by_ext.setdefault(_ext, []).append(_of)
                    for _cf in _cur_files:
                        _ext = os.path.splitext(_cf)[1].lower()
                        _target_name = _old_by_ext[_ext].pop(0) if _old_by_ext.get(_ext) else _cf
                        _sp = os.path.join(_dst_d, _cf)
                        _dp = os.path.join(_dst_d, _target_name)
                        if os.path.isfile(_sp) and _sp != _dp:
                            _tmp_p = _sp + '.tmp_case'
                            os.rename(_sp, _tmp_p)
                            os.rename(_tmp_p, _dp)
                    for _rel_part in (os.path.dirname(_mv['old_path']), _mv['old_path']):
                        if not _rel_part: continue
                        _abs_part = os.path.join(lib_dir, _rel_part)
                        _par = os.path.dirname(_abs_part)
                        _want = os.path.basename(_abs_part)
                        if os.path.isdir(_par):
                            for _actual in os.listdir(_par):
                                if _actual != _want and _actual.lower() == _want.lower():
                                    _a_cur = os.path.join(_par, _actual)
                                    _a_tmp = _a_cur + '.tmp_case'
                                    os.rename(_a_cur, _a_tmp)
                                    os.rename(_a_tmp, os.path.join(_par, _want))
                                    break
                if locals().get('_keep_tf') is not None and os.path.isdir(trash_f):
                    for _tf_id in os.listdir(trash_f):
                        if _tf_id not in _keep_tf:
                            shutil.rmtree(os.path.join(trash_f, _tf_id), ignore_errors=True)
                _purged_dir = os.path.join(bak_dir, f'.library_cleaner_purged_{ts_bak}')
                _purged_man = os.path.join(_purged_dir, 'manifest.json')
                if os.path.isfile(_purged_man):
                    for _item in json.loads(open(_purged_man, encoding='utf-8').read()):
                        _bn, _rel_f = _item[0], _item[1]
                        _sp = os.path.join(_purged_dir, _bn)
                        _dp = os.path.join(lib_dir, _rel_f)
                        if len(_item) >= 4:
                            _row_f = con.execute('SELECT b.path, d.name, d.format FROM books b JOIN data d ON b.id = d.book WHERE b.id = ? AND d.format = ?', (_item[2], _item[3])).fetchone()
                            if not _row_f:
                                continue
                            _dp = os.path.join(lib_dir, _row_f[0], f'{_row_f[1]}.{_row_f[2].lower()}')
                        if os.path.isfile(_sp):
                            os.makedirs(os.path.dirname(_dp), exist_ok=True)
                            if not os.path.exists(_dp) or os.path.getsize(_sp) != os.path.getsize(_dp):
                                shutil.copy2(_sp, _dp)
                                restored += 1
                p_rest.setValue(2); p_rest.setLabelText(tr('3/3 Restoring original covers...', '3/3 Restauration des couvertures...')); QApplication.processEvents()
                ts_bak = os.path.basename(last_bak).split('_')[-1]
                cov_bak_dir = os.path.join(bak_dir, f'.library_cleaner_cov_{ts_bak}')
                if os.path.isdir(cov_bak_dir):
                    for fn in os.listdir(cov_bak_dir):
                        if fn.endswith('.jpg') and fn[:-4].isdigit():
                            rel_c = con.execute('SELECT path FROM books WHERE id=?', (int(fn[:-4]),)).fetchone()
                            if rel_c:
                                dst_c = os.path.join(lib_dir, rel_c[0], 'cover.jpg')
                                os.makedirs(os.path.dirname(dst_c), exist_ok=True)
                                shutil.copy2(os.path.join(cov_bak_dir, fn), dst_c)
                                restored += 1
                    created_txt = os.path.join(cov_bak_dir, 'created.txt')
                    if os.path.isfile(created_txt):
                        for line in open(created_txt, encoding='utf-8'):
                            if line.strip().isdigit():
                                rel_c = con.execute('SELECT path FROM books WHERE id=?', (int(line.strip()),)).fetchone()
                                if rel_c:
                                    dst_c = os.path.join(lib_dir, rel_c[0], 'cover.jpg')
                                    if os.path.exists(dst_c): os.remove(dst_c)

                opf_bak_zip = os.path.join(bak_dir, f'.library_cleaner_opf_{ts_bak}.zip')
                if os.path.isfile(opf_bak_zip):
                    with zipfile.ZipFile(opf_bak_zip) as zf:
                        for fn in zf.namelist():
                            if fn.endswith('.opf') and fn[:-4].isdigit():
                                rel_o = con.execute('SELECT path FROM books WHERE id=?', (int(fn[:-4]),)).fetchone()
                                if rel_o and os.path.isdir(os.path.join(lib_dir, rel_o[0])):
                                    with open(os.path.join(lib_dir, rel_o[0], 'metadata.opf'), 'wb') as f: f.write(zf.read(fn))

                for (_bpath,) in con.execute('SELECT DISTINCT path FROM books').fetchall():
                    if not _bpath: continue
                    for _rel_part in (os.path.dirname(_bpath), _bpath):
                        if not _rel_part: continue
                        _abs_part = os.path.join(lib_dir, _rel_part)
                        _par = os.path.dirname(_abs_part)
                        _want = os.path.basename(_abs_part)
                        if os.path.isdir(_par):
                            for _actual in os.listdir(_par):
                                if _actual != _want and _actual.lower() == _want.lower():
                                    _a_cur = os.path.join(_par, _actual)
                                    _a_tmp = _a_cur + '.tmp_case'
                                    os.rename(_a_cur, _a_tmp)
                                    os.rename(_a_tmp, _abs_part)
                                    break
                _acounts = {}
                for (r,) in con.execute('SELECT path FROM books').fetchall():
                    _ad = os.path.dirname(r) if r else ''
                    if _ad:
                        _acounts[_ad] = _acounts.get(_ad, 0) + 1
                _by_low = {}
                for _ad, _cnt in _acounts.items():
                    _by_low.setdefault(_ad.lower(), []).append((-_cnt, _ad == _ad.lower(), _ad))
                _want_authors = []
                for _v in _by_low.values():
                    _, _, _best = min(_v)
                    _want_authors.append(_best)
                con.close(); p_rest.setValue(3); QApplication.processEvents(); p_rest.close()
                for _wa in _want_authors:
                    for _actual in os.listdir(lib_dir):
                        if _actual != _wa and _actual.lower() == _wa.lower():
                            _ac = os.path.join(lib_dir, _actual)
                            _at = _ac + '.tmp_case'
                            os.rename(_ac, _at)
                            os.rename(_at, os.path.join(lib_dir, _wa))
                            break
                dlg.accept()
                self.gui.library_moved(lib_dir)
                for _wa in _want_authors:
                    for _actual in os.listdir(lib_dir):
                        if _actual != _wa and _actual.lower() == _wa.lower():
                            _ac = os.path.join(lib_dir, _actual)
                            _at = _ac + '.tmp_case'
                            os.rename(_ac, _at)
                            os.rename(_at, os.path.join(lib_dir, _wa))
                            break
                QMessageBox.information(self.gui, 'Library Cleaner', tr(f'Backup restored ({restored} items recovered).', f'Backup restauré ({restored} éléments replacés).'))
            b_rest.clicked.connect(restore_last_bak)
            def run1():
                if lib_state() != scanned_state:
                    ans = QMessageBox.question(
                        dlg, 'Library Cleaner',
                        tr('The library has changed since it was scanned, so nothing was applied. Scan again now?',
                           'La bibliothèque a changé depuis l\'analyse, rien n\'a été appliqué. Relancer l\'analyse ?')
                    )
                    if ans == QMessageBox.StandardButton.Yes:
                        dlg.close(); self.show_dialog()
                    return
                p_apply = QProgressDialog(tr('1/6 Creating database backup...', '1/6 Sauvegarde de la base de données...'), None, 0, 6, dlg)
                p_apply.setWindowTitle('Library Cleaner'); p_apply.setWindowModality(Qt.WindowModality.WindowModal); p_apply.setMinimumDuration(0); p_apply.setValue(0); p_apply.show(); QApplication.processEvents()
                opf_zip = None
                removed_opfs = {}
                try:
                    # Read the tree once per category, not once per proposed change
                    checked = {c: get_checked_keys(c) for c in ('title', 'authors', 'a_merges', 'lang', 'pubdate', 'series', 'publisher', 'identifiers', 'tags', 'comments', 'mobi')}
                    sel_t = {k: v for k, v in t_fix.items() if k in checked['title']}
                    sel_a = {k: v for k, v in a_fix.items() if k in checked['authors']}
                    sel_am = {k: v for k, v in a_merges.items() if k in checked['a_merges']}
                    sel_pairs = [pairs[i] for i in sorted(get_checked_keys('pairs'))]
                    sel_lang = {k: v for k, v in lang_fix.items() if k in checked['lang']}
                    sel_pubd = {k: v for k, v in pub_fix.items() if k in checked['pubdate']}
                    sel_ser = {k: v for k, v in ser_upd.items() if k in checked['series']}
                    sel_pub = {k: v for k, v in pub_clean.items() if k in checked['publisher']}
                    sel_id = {k: v for k, v in id_upd.items() if k in checked['identifiers']}
                    sel_tags = {k: v for k, v in tags_upd.items() if k in checked['tags']}
                    sel_comm = {k: v for k, v in comm_upd.items() if k in checked['comments']}
                    sel_mobi = {k: v for k, v in mobi_candidates.items() if k in checked['mobi']} if self.chk_mobi.isChecked() else {}
                    QApplication.processEvents()
                    _lib = getattr(db, 'library_path', None) or db.backend.library_path; _ts = int(time.time())
                    _added_fmts = []
                    _pre_trash_f = sorted(os.listdir(os.path.join(_lib, '.caltrash', 'f'))) if os.path.isdir(os.path.join(_lib, '.caltrash', 'f')) else []
                    _init_paths = {}
                    for _b0 in db.all_book_ids():
                        _p0 = db.field_for('path', _b0)
                        if _p0 and os.path.isdir(os.path.join(_lib, _p0)):
                            _init_paths[_b0] = (_p0, sorted(f for f in os.listdir(os.path.join(_lib, _p0)) if f != '.DS_Store'))
                    _bdir = backup_dir(db); os.makedirs(_bdir, exist_ok=True)
                    with open(os.path.join(_bdir, 'library.txt'), 'w', encoding='utf-8') as f: f.write(_lib + '\n')
                    _bak_src = sqlite3.connect(os.path.join(_lib, 'metadata.db')); _bak_dst = sqlite3.connect(os.path.join(_bdir, f'metadata.db.bak_{_ts}'))
                    try: _bak_src.backup(_bak_dst)
                    finally: _bak_dst.close(); _bak_src.close()
                    _old_baks = find_backups(_bdir, _lib)
                    for _ob in _old_baks[:-5]:
                        _ots = _ob.rsplit('_', 1)[-1]; _odir = os.path.dirname(_ob)
                        try: os.remove(_ob)
                        except OSError: pass
                        shutil.rmtree(os.path.join(_odir, f'.library_cleaner_cov_{_ots}'), ignore_errors=True)
                        try: os.remove(os.path.join(_odir, f'.library_cleaner_opf_{_ots}.zip'))
                        except OSError: pass
                        try: os.remove(os.path.join(_odir, f'.library_cleaner_fmt_{_ots}.json'))
                        except OSError: pass
                        shutil.rmtree(os.path.join(_odir, f'.library_cleaner_purged_{_ots}'), ignore_errors=True)
                    # Pause calibre's OPF writer so the metadata.opf files stay as they are
                    # until the ones about to change have been copied
                    self.gui.library_view.model().stop_metadata_backup()
                    opf_zip = os.path.join(_bdir, f'.library_cleaner_opf_{_ts}.zip')
                    p_apply.setValue(1); p_apply.setLabelText(tr('2/6 Updating metadata fields...', '2/6 Mise à jour des métadonnées...')); QApplication.processEvents()
                    for fld, data in [('title', sel_t), ('languages', sel_lang), ('pubdate', sel_pubd), ('series', sel_ser), ('publisher', sel_pub), ('identifiers', sel_id), ('tags', sel_tags), ('comments', sel_comm)]:
                        if data:
                            db.set_field(fld, data)
                            QApplication.processEvents()
                    p_apply.setValue(2); p_apply.setLabelText(tr('3/6 Processing HD covers and formats...', '3/6 Traitement des couvertures HD et formats...')); QApplication.processEvents()
                    if self.chk_cov.isChecked():
                        c_map = get_cov_upd()
                        if c_map:
                            _cov_dir = os.path.join(_bdir, f'.library_cleaner_cov_{_ts}')
                            os.makedirs(_cov_dir, exist_ok=True)
                            _created = []
                            for _idx, _bid in enumerate(c_map):
                                if _idx % 25 == 0: QApplication.processEvents()
                                _rel = db.field_for('path', _bid)
                                if _rel:
                                    _cur_cov = os.path.join(_lib, _rel, 'cover.jpg')
                                    if os.path.isfile(_cur_cov): shutil.copy2(_cur_cov, os.path.join(_cov_dir, f'{_bid}.jpg'))
                                    else: _created.append(str(_bid))
                            if _created: open(os.path.join(_cov_dir, 'created.txt'), 'w', encoding='utf-8').write('\n'.join(_created))
                            db.set_cover(c_map)
                    post_mobi = {k: list(v) for k, v in sel_mobi.items()}
                    p_apply.setValue(3); p_apply.setLabelText(tr('4/6 Merging authors...', '4/6 Fusion des auteurs...')); QApplication.processEvents()
                    if sel_am:
                        for bid in db.all_book_ids():
                            cur = sel_a.get(bid, db.field_for('authors', bid))
                            nxt = tuple(dict.fromkeys(sel_am.get(a, a) for a in cur))
                            if nxt != db.field_for('authors', bid): sel_a[bid] = nxt
                    if sel_a: db.set_field('authors', sel_a)
                    p_apply.setValue(4); p_apply.setLabelText(tr('5/6 Merging duplicate books...', '5/6 Fusion des doublons...')); QApplication.processEvents()
                    parent = {b['id']: b['id'] for b in books}
                    def find(x):
                        while parent[x] != x: parent[x] = parent[parent[x]]; x = parent[x]
                        return x
                    for a, b in sel_pairs:
                        ra, rb = find(a['id']), find(b['id'])
                        if ra != rb: parent[ra] = rb
                    clusters = defaultdict(list)
                    for b in books: clusters[find(b['id'])].append(b)
                    to_del = set()
                    for _gidx, grp in enumerate(clusters.values()):
                        if _gidx % 25 == 0: QApplication.processEvents()
                        if len(grp) <= 1: continue
                        grp.sort(key=lambda x: (x['id'] in manual_keep,) + dup_rank(x), reverse=True)
                        keep = grp[0]['id']
                        for dup in grp[1:]:
                            did = dup['id']
                            for fmt in db.formats(did):
                                if fmt not in db.formats(keep):
                                    db.add_format(keep, fmt, db.format(did, fmt, as_file=True), run_hooks=False)
                                    _added_fmts.append((keep, fmt))
                            kt = list(db.field_for('tags', keep) or ())
                            nt = list(dict.fromkeys(kt + list(db.field_for('tags', did) or ())))
                            if len(nt) > len(kt): db.set_field('tags', {keep: nt})
                            if not db.field_for('comments', keep) and db.field_for('comments', did):
                                db.set_field('comments', {keep: db.field_for('comments', did)})
                            if not db.field_for('series', keep) and db.field_for('series', did):
                                db.set_field('series', {keep: db.field_for('series', did)})
                                db.set_field('series_index', {keep: db.field_for('series_index', did)})
                            ki = dict(db.field_for('identifiers', keep) or {})
                            di = dict(db.field_for('identifiers', did) or {})
                            if any(k not in ki for k in di):
                                di.update(ki); db.set_field('identifiers', {keep: di})
                            to_del.add(did)
                    p_apply.setValue(5); p_apply.setLabelText(tr('6/6 Moving merged duplicates to trash...', '6/6 Déplacement des doublons vers la corbeille...')); QApplication.processEvents()
                    # remove_books rewrites each metadata.opf before trashing the folder
                    for _bid in to_del:
                        _opf = os.path.join(_lib, db.field_for('path', _bid) or '', 'metadata.opf')
                        if os.path.isfile(_opf):
                            with open(_opf, 'rb') as f: removed_opfs[_bid] = f.read()
                    if to_del: db.remove_books(to_del)
                    if self.chk_mobi.isChecked():
                        for _bid_m, _fmts_m in find_redundant_mobi(db).items():
                            if _bid_m in post_mobi or any(_bid_m == _kb for _kb, _ in _added_fmts):
                                _cur_m = post_mobi.setdefault(_bid_m, [])
                                for _f in _fmts_m:
                                    if _f not in _cur_m: _cur_m.append(_f)
                        if post_mobi:
                            _purged_dir = os.path.join(_bdir, f'.library_cleaner_purged_{_ts}')
                            os.makedirs(_purged_dir, exist_ok=True)
                            _purged_manifest = []
                            for _bid_m, _fmts_m in post_mobi.items():
                                _orig_dir = _init_paths.get(_bid_m)
                                for _f in _fmts_m:
                                    _ap = db.format_abspath(_bid_m, _f)
                                    if _ap and os.path.isfile(_ap):
                                        _rel_f = os.path.join(_orig_dir[0], os.path.basename(_ap)) if _orig_dir else os.path.relpath(_ap, _lib)
                                        _dst_p = os.path.join(_purged_dir, f'{len(_purged_manifest)}_{os.path.basename(_ap)}')
                                        shutil.copy2(_ap, _dst_p)
                                        _purged_manifest.append((os.path.basename(_dst_p), _rel_f, _bid_m, _f))
                            if _purged_manifest:
                                open(os.path.join(_purged_dir, 'manifest.json'), 'w', encoding='utf-8').write(json.dumps(_purged_manifest))
                            db.remove_formats(post_mobi)
                    _moved_dirs = []
                    for _b1, (_p0, _f0) in _init_paths.items():
                        if _b1 in to_del:
                            _moved_dirs.append({'old_path': _p0, 'new_path': _p0, 'old_files': _f0, 'deleted': True})
                            continue
                        _p1 = db.field_for('path', _b1)
                        if _p1 and os.path.isdir(os.path.join(_lib, _p1)):
                            _f1 = sorted(f for f in os.listdir(os.path.join(_lib, _p1)) if f != '.DS_Store')
                            if _p1 != _p0 or _f1 != _f0:
                                _moved_dirs.append({'old_path': _p0, 'new_path': _p1, 'old_files': _f0})
                    if _added_fmts or _moved_dirs or _pre_trash_f:
                        open(os.path.join(_bdir, f'.library_cleaner_fmt_{_ts}.json'), 'w', encoding='utf-8').write(json.dumps({'added_fmts': _added_fmts, 'moved_dirs': _moved_dirs, 'pre_trash_f': _pre_trash_f}))
                    p_apply.setValue(6); QApplication.processEvents()
                finally:
                    if opf_zip:
                        try:
                            with zipfile.ZipFile(opf_zip, 'w', zipfile.ZIP_DEFLATED, strict_timestamps=False) as zf:
                                for _bid in (set(db.dirtied_cache) | set(sel_t) | set(sel_a) | set(sel_lang) | set(sel_pubd) | set(sel_ser) | set(sel_pub) | set(sel_id) | set(sel_tags) | set(sel_comm) | set(post_mobi) | {b for b, _ in _added_fmts}):
                                    _opf = os.path.join(_lib, db.field_for('path', _bid) or '', 'metadata.opf')
                                    if os.path.isfile(_opf): zf.write(_opf, f'{_bid}.opf')
                                for _bid, _raw in removed_opfs.items(): zf.writestr(f'{_bid}.opf', _raw)
                        finally:
                            self.gui.library_view.model().start_metadata_backup()
                    p_apply.close()
                self.gui.library_view.model().refresh()
                _cov_n = len(cov_state['data']) if self.chk_cov.isChecked() and cov_state['data'] else 0
                QMessageBox.information(dlg, 'Library Cleaner', tr(f"Done (backup created): {len(sel_t)} titles, {len(sel_a)} authors, {len(to_del)} duplicates merged, {_cov_n} HD covers!", f"Terminé (backup créé) : {len(sel_t)} titres, {len(sel_a)} auteurs, {len(to_del)} doublons fusionnés, {_cov_n} couvertures HD !"))
                dlg.accept()
            b1.clicked.connect(run1)
            lay.addWidget(w1)
            def forget_dialog(*_): self.dlg = None
            dlg.finished.connect(forget_dialog)
            self.dlg = dlg
            dlg.show(); QTimer.singleShot(50, lambda: (dlg.raise_(), dlg.activateWindow()))
        finally:
            prog.close()
