import glob, html, os, re, shutil, sqlite3, time
from collections import defaultdict
from qt.core import QApplication, QCheckBox, QDialog, QVBoxLayout, QWidget, QTextEdit, QPushButton, QMessageBox, QProgressDialog, Qt
from calibre.gui2.actions import InterfaceAction
from calibre.utils.localization import get_lang
from calibre_plugins.library_cleaner.rules import BAD_RE, norm, strip_accents, is_mono_pseudo, clean_title, clean_authors, clean_author_case, find_alien_books, scan_epubs_parallel, find_redundant_mobi, find_series_merges, find_duplicate_series_indices, clean_publishers_and_isbns, clean_library_tags, upgrade_covers_from_epub, clean_comments_and_recycle_asins, polish_publishers_and_small_covers
from calibre_plugins.library_cleaner.dedup import find_duplicates, find_author_merges

IS_FR = (get_lang() or '').lower().startswith('fr')
def tr(en, fr): return fr if IS_FR else en

class LibraryCleanerAction(InterfaceAction):
    name = 'Library Cleaner'
    action_spec = ('Library Cleaner', 'polish.png', tr('Library Cleaner: Calibre Library Hygiene', 'Library Cleaner : Hygiène de Bibliothèque Calibre'), ())
    action_type = 'current'
    action_add_menu = False
    def genesis(self): self.qaction.triggered.connect(self.show_dialog)

    def show_dialog(self):
        db = self.gui.current_db.new_api
        prog = QProgressDialog(tr('1/6 Scanning titles and authors...', '1/6 Analyse des titres et auteurs...'), None, 0, 6, self.gui)
        prog.setWindowTitle('Library Cleaner')
        prog.setWindowModality(Qt.WindowModality.WindowModal)
        prog.setMinimumDuration(0)
        prog.setValue(0)
        QApplication.processEvents()
        try:
            dlg = QDialog(self.gui); dlg.setWindowTitle('Library Cleaner'); dlg.resize(820, 560)
            lay = QVBoxLayout(dlg)
            w1 = QWidget(); l1 = QVBoxLayout(w1); log1 = QTextEdit(readOnly=True); l1.addWidget(log1)
            self.chk_cov = QCheckBox(tr('Also replace missing or low-res covers (< 300x450) from EPUB', 'Remplacer aussi les couvertures manquantes ou basse résolution (< 300x450) depuis l\'EPUB'))
            l1.addWidget(self.chk_cov)
            self.chk_mobi = QCheckBox(tr('Also remove unencrypted redundant MOBI/PRC when EPUB exists', 'Purger aussi les MOBI/PRC non chiffrés redondants si un EPUB existe'))
            l1.addWidget(self.chk_mobi)
            t_fix = {b: clean_title(db.field_for('title', b)) for b in db.all_book_ids() if clean_title(db.field_for('title', b)) != db.field_for('title', b)}
            a_fix = {b: tuple(clean_author_case(x) for x in clean_authors(db.field_for('authors', b))) for b in db.all_book_ids() if tuple(clean_author_case(x) for x in clean_authors(db.field_for('authors', b))) != db.field_for('authors', b)}
            aliens = find_alien_books(db)
            prog.setValue(1)
            prog.setLabelText(tr('2/6 Parallel EPUB scan (OCR, languages, dates)...', '2/6 Analyse parallèle des EPUB (OCR, langues, dates)...'))
            QApplication.processEvents()
            broken_ocr, lang_fix, pub_fix = scan_epubs_parallel(db)
            prog.setValue(3)
            prog.setLabelText(tr('4/6 Analyzing series, publishers and tags...', '4/6 Analyse des séries, éditeurs et tags...'))
            QApplication.processEvents()
            ser_upd, ser_map = find_series_merges(db)
            ser_dups = find_duplicate_series_indices(db)
            pub_clean, subcoll_tags, isbn_upd, isbn_fix_cnt, isbn_purge_cnt = clean_publishers_and_isbns(db)
            tags_upd, tag_merges = clean_library_tags(db)
            if subcoll_tags:
                for b_id, t_list in subcoll_tags.items():
                    base_t = list(tags_upd.get(b_id, db.field_for('tags', b_id) or []))
                    for t_item in t_list:
                        if t_item not in base_t: base_t.append(t_item)
                    tags_upd[b_id] = base_t
            prog.setValue(4)
            prog.setLabelText(tr('5/6 Checking comments and identifiers...', '5/6 Vérification des résumés et identifiants...'))
            QApplication.processEvents()
            comm_upd, amz_id_upd, amz_recycled = clean_comments_and_recycle_asins(db)
            mobi_candidates = find_redundant_mobi(db)
            id_fix = {bid: {k: re.sub(r'\.(epub|pdf|mobi)$', '', v, flags=re.I) for k, v in (db.field_for('identifiers', bid) or {}).items()} for bid in db.all_book_ids()}
            id_fix = {bid: v for bid, v in id_fix.items() if v != (db.field_for('identifiers', bid) or {})}
            prog.setValue(5)
            prog.setLabelText(tr('6/6 Detecting duplicates and author merges...', '6/6 Détection des doublons et fusions d\'auteurs...'))
            QApplication.processEvents()
            books, pairs, acounts = find_duplicates(db)
            a_merges = find_author_merges(db)
            preview = [f"{s} -> {d}" for s, d in list(a_merges.items())[:25]] + [f"[{', '.join(a['auths'])}] {a['id']} '{a['raw_t']}' <-> {b['id']} '{b['raw_t']}'" for a, b in pairs[:30]]
            ocr_lines = [f"[{tr('BROKEN OCR', 'OCR CASSÉ')}] {bid} ({astr}) : {t} — {cnt} glitches {ex}" for cnt, bid, astr, t, ex in broken_ocr[:15]]
            kind_lbl = {'alien': tr('NON-BOOK', 'INTRUS'), 'swapped': tr('TITLE/AUTHOR SWAP', 'INVERSION TITRE/AUTEUR'), 'same_ta': tr('AUTHOR = TITLE', 'AUTEUR = TITRE')}
            alien_lines = [
                f"[{kind_lbl.get(kind, kind)}] {bid} ({astr}) : {t}"
                for kind, bid, astr, t in aliens[:15]
            ]
            cov_state = {'data': None}
            def get_cov_upd():
                if cov_state['data'] is None:
                    p_cov = QProgressDialog(tr('Scanning EPUB covers...', 'Analyse des couvertures dans les EPUB...'), None, 0, 0, dlg)
                    p_cov.setWindowModality(Qt.WindowModality.WindowModal)
                    p_cov.setMinimumDuration(0)
                    QApplication.processEvents()
                    c1 = upgrade_covers_from_epub(db)
                    p_pol, c2 = polish_publishers_and_small_covers(db)
                    pub_clean.update(p_pol)
                    c1.update(c2)
                    cov_state['data'] = c1
                    p_cov.close()
                return cov_state['data']

            def update_log1():
                if self.chk_cov.isChecked():
                    cov_str_en = "included (on apply)"
                    cov_str_fr = "incluses (au clic sur Appliquer)"
                else:
                    cov_str_en = "off"
                    cov_str_fr = "non"
                mcnt = sum(len(v) for v in mobi_candidates.values()) if self.chk_mobi.isChecked() else 0
                n_alien = sum(1 for k, _, _, _ in aliens if k == 'alien')
                n_swap = sum(1 for k, _, _, _ in aliens if k == 'swapped')
                hdr = tr(
                    f"Titles: {len(t_fix)} | Authors cleaned: {len(a_fix)} | Authors merged: {len(a_merges)} | Duplicate pairs: {len(pairs)} | Non-books: {n_alien} | Swapped T/A: {n_swap} | Broken OCR: {len(broken_ocr)} | Languages: {len(lang_fix)} | Dates: {len(pub_fix)} | Series merged: {len(ser_map)} | Volume conflicts: {len(ser_dups)} | Publishers: {len(pub_clean)} | ISBN: {isbn_fix_cnt + isbn_purge_cnt} | Tags: {len(tags_upd)} | HD Covers: {cov_str_en} | Summaries: {len(comm_upd)} (Recycled IDs: {amz_recycled}) | Redundant MOBI/PRC: {mcnt}",
                    f"Titres : {len(t_fix)} | Auteurs nettoyés : {len(a_fix)} | Auteurs fusionnés : {len(a_merges)} | Paires doublons : {len(pairs)} | Intrus : {n_alien} | Inversions T/A : {n_swap} | OCR cassés : {len(broken_ocr)} | Langues : {len(lang_fix)} | Dates : {len(pub_fix)} | Séries fusionnées : {len(ser_map)} | Conflits tomes : {len(ser_dups)} | Éditeurs : {len(pub_clean)} | ISBN : {isbn_fix_cnt + isbn_purge_cnt} | Tags : {len(tags_upd)} | Couvertures HD : {cov_str_fr} | Résumés : {len(comm_upd)} (IDs recyclés : {amz_recycled}) | MOBI/PRC redondants : {mcnt}",
                )
                warn_html = "<br>".join(f"<span style='color:#e06d06;'><b>[WARN]</b></span> {html.escape(x)}" for x in preview)
                info_html = "<br>".join(f"<span style='color:#2b7de9;'><b>[INFO]</b></span> {html.escape(x)}" for x in (ocr_lines + alien_lines))
                sec_w = f"<br><br><b>{tr('Automatic fixes (applied on click):', 'Corrections automatiques (appliquées au clic) :')}</b><br>{warn_html}" if warn_html else ""
                sec_i = f"<br><br><b>{tr('Manual alerts (read-only):', 'Alertes manuelles (lecture seule) :')}</b><br>{info_html}" if info_html else ""
                log1.setHtml(f"<div><b>{html.escape(hdr)}</b>{sec_w}{sec_i}</div>")
            self.chk_cov.toggled.connect(update_log1)
            self.chk_mobi.toggled.connect(update_log1); update_log1()
            b1 = QPushButton(tr('Back Up and Apply Full Library Cleanup', 'Sauvegarder et Appliquer le Nettoyage Intégral')); l1.addWidget(b1)
            _ld0 = getattr(db, 'library_path', None) or db.backend.library_path
            b_rest = QPushButton(tr('Restore Last Backup (DB + Trash + Covers)', 'Restaurer le Dernier Backup (Base + Corbeille + Couvertures)'))
            b_rest.setEnabled(bool(glob.glob(os.path.join(_ld0, 'metadata.db.bak_[0-9]*'))))
            l1.addWidget(b_rest)
            def restore_last_bak():
                lib_dir = getattr(db, 'library_path', None) or db.backend.library_path
                baks = sorted(glob.glob(os.path.join(lib_dir, 'metadata.db.bak_[0-9]*')))
                if not baks:
                    QMessageBox.information(dlg, 'Library Cleaner', tr('No timestamped backup found in library folder.', 'Aucun backup horodaté trouvé dans le dossier de la bibliothèque.'))
                    return
                last_bak = baks[-1]
                ans = QMessageBox.question(
                    dlg, 'Library Cleaner',
                    tr(f'Restore {os.path.basename(last_bak)} and recover deleted book folders from .caltrash? Calibre will restart.',
                       f'Restaurer {os.path.basename(last_bak)} et replacer les dossiers supprimés depuis .caltrash ? Calibre va redémarrer.')
                )
                if ans != QMessageBox.StandardButton.Yes:
                    return
                p_rest = QProgressDialog(tr('1/3 Restoring metadata.db...', '1/3 Restauration de metadata.db...'), None, 0, 3, dlg)
                p_rest.setWindowTitle('Library Cleaner'); p_rest.setWindowModality(Qt.WindowModality.WindowModal); p_rest.setMinimumDuration(0); p_rest.setValue(0); p_rest.show(); QApplication.processEvents()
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
                                os.rmdir(old_parent)
                            except OSError:
                                pass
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
                                    restored += 1
                                    break
                p_rest.setValue(2); p_rest.setLabelText(tr('3/3 Restoring original covers...', '3/3 Restauration des couvertures...')); QApplication.processEvents()
                ts_bak = os.path.basename(last_bak).split('_')[-1]
                cov_bak_dir = os.path.join(lib_dir, f'.library_cleaner_cov_{ts_bak}')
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
                con.close(); p_rest.setValue(3); QApplication.processEvents(); p_rest.close()
                QMessageBox.information(dlg, 'Library Cleaner', tr(f'Backup restored ({restored} items recovered). Calibre will now restart.', f'Backup restauré ({restored} éléments replacés). Calibre va redémarrer.'))
                dlg.accept()
                self.gui.quit(restart=True)
            b_rest.clicked.connect(restore_last_bak)
            def run1():
                p_apply = QProgressDialog(tr('1/4 Creating database backup...', '1/4 Sauvegarde de la base de données...'), None, 0, 4, dlg)
                p_apply.setWindowTitle('Library Cleaner'); p_apply.setWindowModality(Qt.WindowModality.WindowModal); p_apply.setMinimumDuration(0); p_apply.setValue(0); p_apply.show(); QApplication.processEvents()
                try:
                    _lib = getattr(db, 'library_path', None) or db.backend.library_path
                    _ts = int(time.time())
                    _bak_src = sqlite3.connect(os.path.join(_lib, 'metadata.db'))
                    _bak_dst = sqlite3.connect(os.path.join(_lib, f'metadata.db.bak_{_ts}'))
                    try:
                        _bak_src.backup(_bak_dst)
                    finally:
                        _bak_dst.close()
                        _bak_src.close()
                    p_apply.setValue(1); p_apply.setLabelText(tr('2/4 Updating metadata fields...', '2/4 Mise à jour des métadonnées...')); QApplication.processEvents()
                    for fld, data in [('title', t_fix), ('languages', lang_fix), ('pubdate', pub_fix), ('series', ser_upd), ('publisher', pub_clean), ('identifiers', isbn_upd), ('tags', tags_upd), ('comments', comm_upd), ('identifiers', amz_id_upd), ('identifiers', id_fix)]:
                        if data: db.set_field(fld, data)
                    p_apply.setValue(2); p_apply.setLabelText(tr('3/4 Processing HD covers and formats...', '3/4 Traitement des couvertures HD et formats...')); QApplication.processEvents()
                    if self.chk_cov.isChecked():
                        c_map = get_cov_upd()
                        if c_map:
                            _cov_dir = os.path.join(_lib, f'.library_cleaner_cov_{_ts}')
                            os.makedirs(_cov_dir, exist_ok=True)
                            _created = []
                            for _bid in c_map:
                                _rel = db.field_for('path', _bid)
                                if _rel:
                                    _cur_cov = os.path.join(_lib, _rel, 'cover.jpg')
                                    if os.path.isfile(_cur_cov): shutil.copy2(_cur_cov, os.path.join(_cov_dir, f'{_bid}.jpg'))
                                    else: _created.append(str(_bid))
                            if _created: open(os.path.join(_cov_dir, 'created.txt'), 'w', encoding='utf-8').write('\n'.join(_created))
                            db.set_cover(c_map)
                    if self.chk_mobi.isChecked() and mobi_candidates: db.remove_formats(mobi_candidates)
                    p_apply.setValue(3); p_apply.setLabelText(tr('4/4 Merging authors and duplicates...', '4/4 Fusion des auteurs et doublons...')); QApplication.processEvents()
                    if a_merges:
                        for bid in db.all_book_ids():
                            cur = a_fix.get(bid, db.field_for('authors', bid))
                            nxt = tuple(dict.fromkeys(a_merges.get(a, a) for a in cur))
                            if nxt != db.field_for('authors', bid): a_fix[bid] = nxt
                    if a_fix: db.set_field('authors', a_fix)
                    parent = {b['id']: b['id'] for b in books}
                    def find(x):
                        while parent[x] != x: parent[x] = parent[parent[x]]; x = parent[x]
                        return x
                    for a, b in pairs:
                        ra, rb = find(a['id']), find(b['id'])
                        if ra != rb: parent[ra] = rb
                    clusters = defaultdict(list)
                    for b in books: clusters[find(b['id'])].append(b)
                    to_del = set()
                    for grp in clusters.values():
                        if len(grp) <= 1: continue
                        grp.sort(key=lambda x: (not (len(x['auths'])==1 and BAD_RE.match(x['auths'][0])), not is_mono_pseudo(x['auths'], acounts), max((acounts[a] for a in x['auths']), default=0), 'KEPUB' in x['fmts'], x['raw_t'] != strip_accents(x['raw_t']), len(x['fmts']), -x['id']), reverse=True)
                        keep = grp[0]['id']
                        for dup in grp[1:]:
                            for fmt in db.formats(dup['id']):
                                if fmt not in db.formats(keep): db.add_format(keep, fmt, db.format(dup['id'], fmt, as_file=True), run_hooks=False)
                            to_del.add(dup['id'])
                    if to_del: db.remove_books(to_del)
                    p_apply.setValue(4); QApplication.processEvents()
                finally:
                    p_apply.close()
                self.gui.library_view.model().refresh()
                _cov_n = len(cov_state['data']) if self.chk_cov.isChecked() and cov_state['data'] else 0
                QMessageBox.information(dlg, 'Library Cleaner', tr(f"Done (backup created): {len(t_fix)} titles, {len(a_fix)} authors, {len(to_del)} duplicates merged, {_cov_n} HD covers!", f"Terminé (backup créé) : {len(t_fix)} titres, {len(a_fix)} auteurs, {len(to_del)} doublons fusionnés, {_cov_n} couvertures HD !"))
                dlg.accept()
            b1.clicked.connect(run1)
            lay.addWidget(w1)
            dlg.exec()
        finally:
            prog.close()
