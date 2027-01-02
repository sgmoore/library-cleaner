import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from difflib import SequenceMatcher
import struct
from datetime import datetime, timezone
import html, os, zipfile
import re, unicodedata
from collections import Counter, defaultdict

BAD_RE = re.compile(r'^(?:team\s*alexandriz|alexandriz|dcp|b00k|v4v|gooner|d3ad|nogrp|sanet|mobilism|myanonamouse|mam|avaxhome|libgen|z-?library|anna\'?s\s*archive|inconnu(?:\(e\))?|unknown|anonymous|administrateur|admin|usager|user|owner|moi|winxp|pc|salutation|andro|fl|utilisateur|ta|jehan|737956)$', re.I)
GENERIC_FAKE_SER_RE = re.compile(r'^(?:documents?(?:\s*&\s*t\u00e9moignages?)?|essais?|romans?|policiers?|novels?|thrillers?|mysteries|folio|livre\s+de\s+poche|pocket|j\'ai\s+lu|penguin\s+classics|oxford\s+world\'?s\s+classics|vintage|bantam|harlequin|kindle\s+edition|\d[\d\.\-]{6,})$', re.I)
TAG_MAP = {
    'sf': 'Science-Fiction', 'science fiction': 'Science-Fiction', 'sci-fi': 'Science-Fiction', 'scifi': 'Science-Fiction',
    'genre:sciencefiction': 'Science-Fiction', 'genre : sf': 'Science-Fiction',
    'romans': 'Fiction', 'roman': 'Fiction', 'fiction': 'Fiction', 'general': 'Fiction',
    'literary': 'Literary Fiction', 'literary fiction': 'Literary Fiction', 'literature': 'Literature',
    'roman historique': 'Historical Fiction', 'histoire': 'History', 'history': 'History', 'historical': 'Historical Fiction', 'historical fiction': 'Historical Fiction',
    'roman fantastique': 'Fantasy', 'fantastique': 'Fantasy', 'fantasy': 'Fantasy',
    'policiers': 'Mystery & Thriller', 'polar': 'Mystery & Thriller', 'policier': 'Mystery & Thriller',
    'mystery': 'Mystery & Thriller', 'detective': 'Mystery & Thriller', 'crime': 'Mystery & Thriller', 'crime fiction': 'Mystery & Thriller',
    'thriller': 'Mystery & Thriller', 'thrillers': 'Mystery & Thriller', 'suspense': 'Mystery & Thriller',
    'biographie': 'Biography & Memoir', 'biography': 'Biography & Memoir', 'memoir': 'Biography & Memoir', 'autobiography': 'Biography & Memoir',
    'jeunesse': 'Young Adult', 'young adult': 'Young Adult', 'ya': 'Young Adult',
    'bande dessinee': 'Comics & Graphic Novels', 'bd': 'Comics & Graphic Novels', 'comics': 'Comics & Graphic Novels', 'graphic novel': 'Comics & Graphic Novels', 'graphic novels': 'Comics & Graphic Novels',
    'horreur': 'Horror', 'horror': 'Horror', 'romance': 'Romance',
    'essai': 'Non-Fiction', 'essais': 'Non-Fiction', 'non-fiction': 'Non-Fiction', 'nonfiction': 'Non-Fiction',
    'classique': 'Classics', 'classiques': 'Classics', 'classics': 'Classics',
    'cuisine': 'Cooking & Food', 'cooking': 'Cooking & Food', 'cookbook': 'Cooking & Food', 'cookbooks': 'Cooking & Food',
}
JUNK_TAG_RE = re.compile(r'^(?:from:|lang:|state:|length:|genre:|diffus\u00e9 par|team\s*alexandriz|alexandriz|dcp|b00k|v4v|gooner|d3ad|nogrp|sanet|mobilism|myanonamouse|libgen|z-?library|retail(?:\s*(?:epub|mobi|azw3?))?|fixed|repack|proper|unproofed|proofed|scanned|converted|non\s*lu|unread|to-?read|currently-?reading|rl\d+|\d{4}-\d{2}-\d{2}T\d{2}:\d{2}|epub|kepub|mobi|azw3?|pdf|ebooks?|ocr|calibre|kindle|kobo|nook|audible|kindle\s+unlimited|nyt\s+bestseller|new\s+york\s+times\s+bestseller|[a-z]{3}\d{6}|french|english|german|spanish|italian|fr$|en$|de$|es$|it$)', re.I)
ROMAN_RE = re.compile(r'\b(?:xvi?|xv|xiv|xiii|xii|xi|x|ix|viii|vii|vi|v|iv|iii|ii|i)\b', re.I)
SUFFIX_RE = re.compile(r'(?:\s*\((?:[^()]*(?:roman|nouvelle|r\u00e9cit|essai|thriller|policier|novel|tome|livre|book|part|vol|folio|poche|seuil|grasset|actes\s+sud|corrig|int\u00e9grale|retail|unabridged|\b(?:19|20)\d{2}\b)[^()]*)\))+\s*$|(?<!et autres)(?<!and other)\s*(?::\s*|\s+-\s+|,\s*)(?:roman|romans|nouvelles?|r\u00e9cit|essai|thriller|policier|a\s+novel|novel|novella|stories|short\s+stories|retail|unabridged|tome\s*\d+|livre\s*\d+|book\s*\d+|part\s*\d+|vol(?:ume)?\.?\s*\d+)\s*$', re.I)
PREFIX_RE = re.compile(r'^(?:det_|\d{1,3}-(?:19|20)\d{2}-|[A-Za-z\u00c0-\u00ff\'\s\.\-]+?\s*-\s*(?:T(?:ome)?|B(?:ook)?)?\s*\d+\s*-\s*|(?:T(?:ome|I)?|Book|Vol\.?)\s*\d*\s*[\-\u2013]\s*|\d+\s*-\s*)(.+)$', re.I)

def strip_accents(s):
    return ''.join(c for c in unicodedata.normalize('NFD', s or '') if unicodedata.category(c) != 'Mn')

def norm(s):
    return re.sub(r'[^a-z0-9]', '', strip_accents(html.unescape(s or '').lower()))

def is_mono_pseudo(auths, acounts=None):
    if len(auths) != 1: return False
    a = html.unescape(auths[0]).strip()
    if ' ' in a: return False
    return (acounts.get(auths[0], 0) <= 2) if acounts else True

def clean_title(t):
    t = html.unescape(t or '').strip()
    m_inv = re.match(r'^(.+?),\s*(Le|La|Les|L\'|Un|Une|The|A|An)$', t)
    if m_inv: t = (m_inv.group(2) + ('' if m_inv.group(2).endswith("'") else ' ') + m_inv.group(1)).strip()
    t = re.sub(r'^det_', '', t, flags=re.I)
    t = SUFFIX_RE.sub('', t)
    m_pre = PREFIX_RE.match(t)
    if m_pre and len(norm(m_pre.group(1))) >= 5: t = m_pre.group(1).strip()
    return t


def clean_authors(auths, space_initials=True):
    out = []
    for a in auths:
        raw_s = html.unescape(a)
        chunks = re.split(r'\s*[|;]\s*|\s+-\s+|-(?=[A-ZÀ-Ý][a-zà-ÿ]+,)|\s+(?:et|and)\s+', raw_s, flags=re.I) if ('|' in raw_s or ';' in raw_s or ' - ' in raw_s or re.search(r'\s+(?:et|and)\s+', raw_s, re.I)) else [raw_s]
        for part in chunks:
            part = re.sub(r'\s*\((?:Auteur|Traducteur|Dr)\)\s*$', '', part.strip(), flags=re.I)
            part = re.sub(r'\s+de\s+l\'acad\u00e9mie\s+Goncourt$', '', part, flags=re.I)
            if '(' not in part:
                part = part.replace(')', '')
            if ')' not in part:
                part = part.replace('(', '')
            part = re.sub(r',(?!\s)', ', ', part)
            part = (re.sub(r'\b([A-Za-zÀ-ÿ])\.(?=[A-Za-zÀ-ÿ])', r'\1. ', part) if space_initials else re.sub(r'\b([A-Za-zÀ-ÿ])\.\s+(?=[A-Za-zÀ-ÿ]\.)', r'\1.', part)).strip()
            if part and part not in out:
                out.append(part)
    return tuple(out) if out else auths

def analyze_series_dynamic(db):
    scounts, s_idxs, ser_groups = Counter(), defaultdict(set), defaultdict(Counter)
    for bid in db.all_book_ids():
        s = db.field_for('series', bid)
        if s:
            scounts[s] += 1; s_idxs[s].add(db.field_for('series_index', bid))
            core = re.sub(r'^(?:les|le|la|l|the)', '', norm(s)) or norm(s)
            ser_groups[core][s] += 1
    canon_map = {}
    for variants in ser_groups.values():
        if len(variants) > 1:
            best = max(variants.keys(), key=lambda x: (x != strip_accents(x), variants[x], x[0].isupper()))
            for v in variants:
                if v != best: canon_map[v] = best
    s_fix = {}
    for bid in db.all_book_ids():
        s = db.field_for('series', bid)
        if not s: continue
        auths = db.field_for('authors', bid)
        anorms = {norm(a) for a in auths} | {norm(a.split()[-1]) for a in auths if a.split() and len(norm(a.split()[-1])) >= 5}
        if GENERIC_FAKE_SER_RE.match(s.strip()) or (norm(s) in anorms and s_idxs[s] <= {1.0}):
            s_fix[bid] = None
        elif s in canon_map:
            s_fix[bid] = canon_map[s]
    return s_fix


AUTHOR_PARTICLES = {"de", "du", "des", "van", "von", "der", "den", "da", "del", "di", "la", "le", "les"}
ALIEN_AUTH_RE = re.compile(r"(?:\b(minist[eè]re|inspection\s+du\s+travail|d[eé]partemental|syndicat|secr[eé]tariat|pr[eé]fecture)\b|^(kindle|amazon|calibre|microsoft|adobe|apple|unknown|inconnu|auteur inconnu)$)", re.I)
ALIEN_TITLE_RE = re.compile(r"\b(accord national|convention collective|d[eé]cret\s+n°|arr[eê]t[eé]\s+du\b|circulaire\s+n°|guide d['’]utilisation\s+(?:du|de|des|pour)\b|comit[eé] de concertation|projet d'accord|propri[eé]t[eé] titre|votre kindle)\b", re.I)

def clean_author_case(name, space_initials=True):
    if not name or len(name) > 45 or "|" in name: return name
    s = re.sub(r"\s+\.([A-ZÀ-Ý])\.", r" \1.", name.strip())
    s = re.sub(r",(?!\s)", ", ", s)
    if space_initials:
        s = re.sub(r"\b([A-ZÀ-Ý])\.(?=[A-ZÀ-Ý])", r"\1. ", s)
        s = re.sub(r"\b([A-ZÀ-Ý])\.([A-ZÀ-Ý])\b", r"\1. \2.", s)
    else:
        s = re.sub(r"\b([A-ZÀ-Ý])\.\s+(?=[A-ZÀ-Ý]\.)", r"\1.", s)
    out = []
    parts = s.split()
    for i, part in enumerate(parts):
        subs = re.split(r"([-'])", part)
        fsub = []
        for si, tok in enumerate(subs):
            if not tok or tok in ("-", "'"):
                fsub.append(tok)
                continue
            pre_p = "(" if tok.startswith("(") else ""
            post_p = ")" if tok.endswith(")") else ""
            core = tok.strip("()")
            if len(core) == 1 and core.isalpha():
                next_is_apos = (si + 1 < len(subs) and subs[si + 1] == "'")
                prev_is_hyphen = (si > 0 and subs[si - 1] == "-")
                if next_is_apos:
                    c2 = 'd' if (core.lower() == 'd' and (i > 0 or ',' in name)) else core.upper()
                elif prev_is_hyphen:
                    c2 = core.upper() + "."
                elif i == 0 and len(parts) >= 3 and core.lower() in {'a', 'à', 'y', 'ô'}:
                    c2 = core.upper()
                elif core.lower() not in {'a', 'à', 'y', 'ô'} and (core.isupper() or (0 < i < len(parts) - 1)) and (i < len(parts) - 1 or len(parts) == 1):
                    c2 = core.upper() + "."
                else:
                    c2 = core
                fsub.append(pre_p + c2 + post_p)
            elif re.fullmatch(r'(?:[A-Za-zÀ-ÿ]\.)+[A-Za-zÀ-ÿ]?', core):
                letters = [c.upper() for c in core if c.isalpha()]
                fsub.append(pre_p + '.'.join(letters) + '.' + post_p)
            elif core.isupper() and len(core) == 2 and re.fullmatch(r"[BCDFGHJKLMNPQRSTVWXZ]{2}", core) and core not in {"MC", "ST", "NG"} and len(parts) >= 2 and (i < len(parts) - 1 or "," in name):
                sep_i = ". " if space_initials else "."
                fsub.append(pre_p + core[0] + sep_i + core[1] + "." + post_p)
                continue
            elif core.lower() == 'aka':
                fsub.append(pre_p + 'aka' + post_p)
            elif core.isupper() and 2 <= len(core) <= 3 and i < len(parts) - 1 and core.lower() not in AUTHOR_PARTICLES and any(c.islower() for c in name):
                # Short capitals before the surname in a mixed-case name are initials ("AG Barnett")
                fsub.append(tok)
            elif (core.isupper() or core.islower()) and len(core) >= 2 and any(c.isalpha() for c in core) and not any(c.isdigit() for c in core):
                c2 = core.lower() if (((i > 0 or ',' in name) and core.lower() in AUTHOR_PARTICLES) or (len(parts) >= 4 and core.lower() in {'nos','vos','ses','le','la','les','un','une','et','ou'})) else core.capitalize()
                fsub.append(pre_p + c2 + post_p)
            else:
                fsub.append(tok)
        out.append("".join(fsub))
    return " ".join(out)

def find_alien_books(db):
    aliens = []
    author_counts = defaultdict(int)
    for bid in db.all_book_ids():
        for a in (db.field_for('authors', bid) or ()):
            na_item = norm(a)
            if na_item:
                author_counts[na_item] += 1
    established_authors = {na_item for na_item, cnt in author_counts.items() if cnt >= 2 and len(na_item) >= 6 and not re.search(r'\b(a|d|de|le|la|les|un|une|des|du|dans|sur|pour|lettre|tome|livre)\b', na_item)}
    for bid in db.all_book_ids():
        title = db.field_for('title', bid) or ''
        auths = db.field_for('authors', bid) or ()
        astr = ', '.join(auths)
        nt = norm(title)
        na = norm(astr)
        same_ta = bool(title and astr and nt == na)
        swapped_ta = bool(nt and ' ' in title.strip() and nt in established_authors and nt != na and not any(norm(a) in established_authors for a in auths))
        is_non_book = any(len(a) > 65 for a in auths) or any(ALIEN_AUTH_RE.search(a.strip()) for a in auths) or bool(ALIEN_TITLE_RE.search(title))
        if is_non_book:
            aliens.append(('alien', bid, astr, title))
        elif swapped_ta:
            aliens.append(('swapped', bid, astr, title))
        elif same_ta:
            aliens.append(('same_ta', bid, astr, title))
    return aliens


HEAD_RE = re.compile(r"<head[^>]*>.*?</head>", re.I | re.S)
STYLE_RE = re.compile(r"<style[^>]*>.*?</style>", re.I | re.S)
TRUNC_HEAD_STYLE_RE = re.compile(r"<(?:head|style)\b.*$", re.I | re.S)
TAG_HTML_RE = re.compile(r"<[^>]+>")
OCR_GLITCH_RE = re.compile(r"\ufffd|[A-Za-zÀ-ÿ][~`¤§¬¦\\|][A-Za-zÀ-ÿ0-9]|[A-Za-zÀ-ÿ]{2,}[@$%+][A-Za-zÀ-ÿ]{2,}|(?<![0-9])[A-Za-zÀ-ÿ]\d[A-Za-zÀ-ÿ]{2,}")
SHIFTED_GLYPH_RE = re.compile(r"\b[A-Z]{2,}[a-zà-ÿ][A-Z]{2,}\b|[A-Za-zÀ-ÿ]+[\[\]\\·][A-Za-zÀ-ÿ]+")
# Email and web addresses look like OCR damage ("name@host"), so they are removed first.
# The lengths are bounded to keep the search fast on long runs without spaces.
ADDRESS_RE = re.compile(r"(?:https?://|ftp://|www\.)\S+|[\w.+-]{1,64}@[\w-]{1,63}(?:\.[\w-]{1,63})+|\b[\w-]{1,63}(?:\.[\w-]{1,63}){0,4}\.(?:com|org|net|edu|gov|uk|fr|de|io)\b(?:/\S*)?", re.I)
FR_STOP_RE = re.compile(r"\b(le|la|les|des|une|dans|pour|avec|sur|sans|sous|entre|chez|vers|aux|du|au|est|sont|mais|ou|donc|or|ni|car|que|qui|quoi|dont|où|il|elle|ils|elles|nous|vous|je|tu|pas|plus|comme|tout|tous|cette|ces)\b", re.I)
EN_STOP_RE = re.compile(r"\b(the|of|and|with|from|into|for|about|that|this|have|had|was|were|are|his|her|their|they|she|he|you|not|but|what|which|when|where|who)\b", re.I)
OPF_DATE_RE = re.compile(r"<dc:date[^>]*>\s*(\d{4})", re.I)
OPF_LANG_RE = re.compile(r"<dc:language[^>]*>\s*([a-z]{2,3})(?:-[a-z0-9]+)?\s*</dc:language>", re.I)
LANG_MAP = {"fr": "fra", "fra": "fra", "fre": "fra", "en": "eng", "eng": "eng", "es": "spa", "spa": "spa", "de": "deu", "ger": "deu", "deu": "deu", "it": "ita", "ita": "ita", "pt": "por", "por": "por", "nl": "nld", "dut": "nld", "nld": "nld"}
COPY_DATE_RE = re.compile(r"(?:©|copyright|d[ée]p[ôo]t\s+l[ée]gal|paru\s+en|[ée]ditions?[^0-9]{0,25})\D{0,15}((?:18|19|20)\d{2})", re.I)
TITLE_YEAR_RE = re.compile(r"\b((?:18|19|20)\d{2})\b")
DESC_DATE_RE = re.compile(r"(?:paru\s+en|publi[ée]\s+en|[ée]dition\s+de|copyright|©)\s*((?:18|19|20)\d{2})", re.I)

def _inspect_single_epub(item):
    bid, ep_path, need_lang, need_date = item
    glitches, sample, yr, opf_lang = [], "", None, None
    try:
        with zipfile.ZipFile(ep_path) as z:
            names = z.namelist()
            htmls = [n for n in names if n.endswith(("html", "htm", "xhtml"))]
            for idx_h, h in enumerate(htmls[:4]):
                with z.open(h) as fp:
                    raw = fp.read(25000).decode("utf-8", "ignore")
                    raw = HEAD_RE.sub(" ", raw)
                    raw = STYLE_RE.sub(" ", raw)
                    raw = TRUNC_HEAD_STYLE_RE.sub(" ", raw)
                    clean_h = ADDRESS_RE.sub(" ", html.unescape(TAG_HTML_RE.sub(" ", raw)))
                    if idx_h < 3:
                        for m_g in OCR_GLITCH_RE.findall(" ".join(clean_h.split())[:3500]):
                            glitches.append(f"{os.path.basename(h)}: {m_g}")
                    if len(sample) < 3500: sample += " " + clean_h
                if len(sample) >= 3500 and idx_h >= 2: break
            opf = next((n for n in names if n.endswith(".opf")), None)
            if opf and (need_lang or need_date):
                opf_txt = z.read(opf).decode("utf-8", "ignore")
                if need_lang:
                    ml = OPF_LANG_RE.search(opf_txt)
                    if ml: opf_lang = LANG_MAP.get(ml.group(1).lower())
                if need_date:
                    md = OPF_DATE_RE.search(opf_txt)
                    if md and 1450 <= int(md.group(1)) <= 2037: yr = int(md.group(1))
            if need_date and not yr:
                dtxt = sample
                for h in sorted(htmls)[-2:]:
                    if h not in htmls[:4]:
                        with z.open(h) as fp:
                            dtxt += " " + html.unescape(TAG_HTML_RE.sub(" ", fp.read(4000).decode("utf-8", "ignore")))
                m = COPY_DATE_RE.search(dtxt)
                if m and 1800 <= int(m.group(1)) <= 2037: yr = int(m.group(1))
    except Exception:
        try:
            with open(ep_path, 'rb') as _f: _h = _f.read(80)
            bad_kind = 'fake_mobi' if _h[60:68] == b'BOOKMOBI' else ('fake_pdf' if _h.startswith(b'%PDF-') else 'bad_zip')
        except Exception:
            bad_kind = 'bad_zip'
        return bid, glitches, "", None, None, bad_kind
    return bid, glitches, sample[:3000], yr, opf_lang, None

def scan_epubs_parallel(db):
    tasks, meta = [], {}
    for bid in db.all_book_ids():
        langs = tuple(db.field_for("languages", bid) or ())
        need_lang = (not langs) or ("und" in langs) or any(l in ("eng", "fra") for l in langs)
        pub = db.field_for("pubdate", bid)
        need_date = not (pub and pub.year >= 1450)
        title = db.field_for("title", bid) or ""
        auths = ", ".join(db.field_for("authors", bid) or ())
        desc = db.field_for("comments", bid) or ""
        meta[bid] = (title, auths, langs, need_lang, need_date, desc)
        if "EPUB" in db.formats(bid):
            ep = db.format_abspath(bid, "EPUB")
            if ep and os.path.exists(ep): tasks.append((bid, ep, need_lang, need_date))
    epub_res, bad_books = {}, []
    with ThreadPoolExecutor(max_workers=min(8, max(2, os.cpu_count() or 4))) as ex:
        for bid, glitches, sample, yr, opf_lang, bad_kind in ex.map(_inspect_single_epub, tasks):
            epub_res[bid] = (glitches, sample, yr, opf_lang, bad_kind)
    broken, lang_upd, pub_upd = [], {}, {}
    for bid, (title, auths, langs, need_lang, need_date, desc) in meta.items():
        if not db.formats(bid): bad_books.append(('no_fmt', bid, auths, title))
        glitches, sample, yr, opf_lang, bad_kind = epub_res.get(bid, ([], "", None, None, None))
        if bad_kind: bad_books.append((bad_kind, bid, auths, title))
        sh = SHIFTED_GLYPH_RE.findall(sample)
        if len(glitches) >= 8 or len(sh) >= 6:
            tot_g = max(len(glitches), len(sh))
            ex_g = glitches[:4] if len(glitches) >= 8 else [f"shifted-glyph: {w}" for w in sh[:4]]
            broken.append((tot_g, bid, auths, title, ex_g))
        if need_lang:
            txt = (title + " " + sample).strip()
            f, e = len(FR_STOP_RE.findall(txt)), len(EN_STOP_RE.findall(txt))
            det = "fra" if (f >= 15 and f > e * 3) else ("eng" if (e >= 15 and e > f * 3) else None)
            if (not langs or "und" in langs) and (det or opf_lang):
                lang_upd[bid] = (det or opf_lang,)
            elif det and langs == ("eng",) and det == "fra" and opf_lang != "eng":
                lang_upd[bid] = ("fra",)
            elif det and langs == ("fra",) and det == "eng" and opf_lang != "fra":
                lang_upd[bid] = ("eng",)
        if need_date:
            if not yr:
                m_t = TITLE_YEAR_RE.search(title)
                if m_t and 1800 <= int(m_t.group(1)) <= 2037: yr = int(m_t.group(1))
            if not yr and desc:
                md = DESC_DATE_RE.search(TAG_HTML_RE.sub(" ", desc))
                if md and 1800 <= int(md.group(1)) <= 2037: yr = int(md.group(1))
            if yr: pub_upd[bid] = datetime(yr, 1, 1, 12, 0, tzinfo=timezone.utc)
    broken.sort(reverse=True)
    return broken, lang_upd, pub_upd, bad_books

def _has_palmdoc_drm(path):
    try:
        with open(path, 'rb') as f:
            head = f.read(0x52)
            if len(head) >= 0x52:
                rec0 = int.from_bytes(head[0x4E:0x52], 'big')
                f.seek(rec0)
                rec = f.read(0x0E)
                if len(rec) >= 0x0E:
                    return int.from_bytes(rec[0x0C:0x0E], 'big') != 0
    except Exception:
        return True
    return False

def find_redundant_mobi(db):
    to_remove = {}
    for bid in db.all_book_ids():
        fmts = set(db.formats(bid))
        if 'EPUB' not in fmts:
            continue
        cand = []
        for fmt in ('MOBI', 'PRC'):
            if fmt in fmts:
                fp = db.format_abspath(bid, fmt)
                if fp and os.path.exists(fp) and not _has_palmdoc_drm(fp):
                    cand.append(fmt)
        if cand:
            to_remove[bid] = cand
    return to_remove


def _canon_series_key(s):
    s = unicodedata.normalize('NFKD', s.lower()).encode('ascii', 'ignore').decode()
    s = re.sub(r"^(le|la|les|l|the|a|an|un|une)\b[\s'’-]*", '', s)
    return re.sub(r'[^a-z0-9]', '', s)

def find_series_merges(db):
    counts = Counter()
    for bid in db.all_book_ids():
        s = db.field_for('series', bid)
        if s:
            counts[s] += 1
    buckets = defaultdict(list)
    for s, cnt in counts.items():
        k = _canon_series_key(s)
        if k:
            buckets[k].append((cnt, s))
    rename_map = {}
    def _series_rank(item):
        cnt, s = item
        has_acc = s != unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
        no_curly = "’" not in s and "‘" not in s
        has_dots = bool(re.search(r"\b[A-ZÀ-Ý]\.", s))
        words = [w for w in re.split(r"[\s'’\-]+", s) if w]
        cap_ratio = sum(1 for w in words if w[0].isupper()) / len(words) if words else 0.0
        return (-int(has_acc), -int(no_curly), -int(has_dots), -round(cap_ratio, 2), -cnt, -len(s), s)

    for items in buckets.values():
        if len(items) > 1:
            items.sort(key=_series_rank)
            target = items[0][1]
            for _, src in items[1:]:
                rename_map[src] = target
    upd = {}
    for bid in db.all_book_ids():
        s = db.field_for('series', bid)
        if s in rename_map:
            upd[bid] = rename_map[s]
    return upd, rename_map


def find_duplicate_series_indices(db):
    by_ser = defaultdict(list)
    for bid in db.all_book_ids():
        s = db.field_for('series', bid)
        if s:
            by_ser[s].append((db.field_for('series_index', bid), bid, db.field_for('title', bid) or ''))
    conflicts = []
    for s, items in sorted(by_ser.items()):
        cnt = Counter(idx for idx, _, _ in items)
        dups = sorted(idx for idx, c in cnt.items() if c > 1)
        if dups:
            conflicts.append((s, dups, items))
    return conflicts


def _clean_pub_display(s):
    s = re.sub(r'[\u200e\u200f\u2005\xa0]+', ' ', s).strip()
    s = re.sub(r'^©\s*', '', s)
    s = re.sub(r'^(?:[ée]ditions?|[ée]d\.?|groupe|librairie)\s+', '', s, flags=re.I)
    s = re.sub(r'\s*\((?:[ée]ditions?|[ée]diteur)\)\s*$', '', s, flags=re.I)
    s = re.sub(r'(?:,\s*S\.?A\.?)?(?:,\s*Paris)?\s*[\.,]?\s*$', '', s, flags=re.I)
    s = re.sub(r'\s+', ' ', s).strip()
    if s.isupper() and len(s) > 4:
        s = s.title()
    return s

def _canon_pub_key(s):
    s = re.sub(r'\b(\d+)\s*[xX/\-]\s*(\d+)\b', r'\1\2', s)
    s = unicodedata.normalize('NFKD', s.lower()).encode('ascii', 'ignore').decode()
    s = re.sub(r'\b(editions?|ed|publishing|press|librairie|groupe|france|paris|sa|editeur)\b', ' ', s)
    return re.sub(r'[^a-z0-9]', '', s)

def _is_valid_isbn(raw):
    s = re.sub(r'[^0-9Xx]', '', raw).upper()
    if len(s) == 10:
        tot = sum((10 - i) * (10 if c == 'X' else int(c)) for i, c in enumerate(s) if c.isdigit() or (i == 9 and c == 'X'))
        return tot % 11 == 0
    if len(s) == 13 and s.isdigit():
        tot = sum((1 if i % 2 == 0 else 3) * int(c) for i, c in enumerate(s))
        return tot % 10 == 0
    return False

def _publisher_pass(db, current, subcoll_tags):
    """One round of publisher cleaning over {book_id: publisher}. Returns only what changes."""
    counts = Counter(p for p in current.values() if p)
    buckets = defaultdict(list)
    for p, cnt in counts.items():
        k = _canon_pub_key(p)
        if k:
            buckets[k].append((cnt, p))
    rename_pub = {}
    for items in buckets.values():
        if len(items) > 1:
            items.sort(key=lambda x: (-x[0], len(_clean_pub_display(x[1])), x[1]))
            target = _clean_pub_display(items[0][1])
            for _, src in items:
                if src != target:
                    rename_pub[src] = target
    pub_upd = {}
    for bid, p in current.items():
        if not p:
            continue
        ps = p.strip()
        if not re.search(r'[A-Za-zÀ-ÿ0-9]', ps) or re.fullmatch(r'[A-Za-zÀ-ÿ0-9][,\.\-_:;/]+', ps):
            pub_upd[bid] = None
        elif p in rename_pub:
            pub_upd[bid] = rename_pub[p]
    # Rattacher les variantes '<Editeur connu> <Sous-collection>' a l'editeur racine et sauver la sous-collection en tag
    known_pubs = {rename_pub.get(p, p): cnt for p, cnt in counts.items() if cnt >= 5 and len(p.strip()) >= 4}
    for bid, old in current.items():
        p = pub_upd.get(bid, old)
        if not p:
            continue
        for root_p in sorted(known_pubs, key=len, reverse=True):
            if p != root_p and p.lower().startswith(root_p.lower() + ' '):
                coll = p[len(root_p):].strip(' -–:/()')
                if len(coll) >= 4:
                    pub_upd[bid] = root_p
                    if not re.fullmatch(r'(?:books?|press|publish(?:ing|ers?|er)?|[ée]ditions?|[ée]diteur|hardcover|paperback|mass\s+market|trade\s+paperback|kindle|e-?books?|digital|audio(?:books?)?|large\s+print|imprint|ltd|inc|llc|co|corp|group|groupe|france|uk|usa?|canada|international|classics?)', coll, re.I):
                        cur_t = list(subcoll_tags.get(bid) or db.field_for('tags', bid) or [])
                        if coll not in cur_t:
                            cur_t.append(coll)
                            subcoll_tags[bid] = cur_t
                break
    return {bid: v for bid, v in pub_upd.items() if v != current[bid]}

def clean_publishers_and_isbns(db):
    original = {bid: db.field_for('publisher', bid) for bid in db.all_book_ids()}
    current = dict(original)
    subcoll_tags = {}
    # A round can create the conditions for another (a shortened name joins a
    # publisher that then has enough books), so repeat until nothing changes
    for _ in range(5):
        changed = _publisher_pass(db, current, subcoll_tags)
        if not changed:
            break
        current.update(changed)
    pub_upd = {bid: v for bid, v in current.items() if v != original[bid]}
    id_upd = {}
    isbn_fixed = 0
    isbn_purged = 0
    for bid in db.all_book_ids():
        if not original[bid]:
            continue
        ids = dict(db.field_for('identifiers', bid) or {})
        if 'isbn' in ids:
            raw = ids['isbn']
            m = re.search(r'(97[89]\d{10})', raw)
            if not _is_valid_isbn(raw) and m and _is_valid_isbn(m.group(1)):
                ids['isbn'] = m.group(1)
                id_upd[bid] = ids
                isbn_fixed += 1
            elif _is_valid_isbn(raw):
                norm = re.sub(r'[^0-9Xx]', '', raw).upper()
                if norm != raw:
                    ids['isbn'] = norm
                    id_upd[bid] = ids
                    isbn_fixed += 1
            else:
                del ids['isbn']
                id_upd[bid] = ids
                isbn_purged += 1
    return pub_upd, subcoll_tags, id_upd, isbn_fixed, isbn_purged


TAG_NOISE_RE = re.compile(
    r"^(?:ebook|ebooks|epub|pdf|mobi|fran[çc]ais|french|anglais|english|inconnu|unknown|"
    r"general|g[ée]n[ée]ral|divers|autre|autres|livre|livres|calibre|a_poster|det_|vofr:readinfr)$",
    re.I,
)
TAG_ISO_TS_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}")
TAG_META_PREFIX_RE = re.compile(r"^(?:titre original|date originale|traducteur|cycle|interest|collection)\s*:", re.I)
TAG_PURE_NUM_RE = re.compile(r"^[\d\s\-\.\*=/]+$")
TAG_BIO_DATES_RE = re.compile(r"\(\d{4}\s*[-–]\s*\d{4}\)$|^\d{4}\s*[-–]\s*\d{4}$")

def _norm_alnum(s):
    return re.sub(r'[^a-z0-9]', '', unicodedata.normalize('NFKD', s.lower()).encode('ascii', 'ignore').decode())

def clean_library_tags(db):
    author_keys = set()
    for bid in db.all_book_ids():
        auths = db.field_for('authors', bid) or ()
        for a in auths:
            k = _norm_alnum(a)
            if len(k) >= 6:
                author_keys.add(k)

    def _transform_tag(t):
        t = t.strip().strip('[]').strip()
        if not t or len(t) <= 1 or len(t) > 55:
            return []
        if (TAG_NOISE_RE.match(t) or TAG_ISO_TS_RE.match(t) or TAG_META_PREFIX_RE.match(t)
                or TAG_PURE_NUM_RE.match(t) or TAG_BIO_DATES_RE.search(t)):
            return []
        if _norm_alnum(t) in author_keys:
            return []
        m_g = re.match(r'^genre\s*:\s*(.+)$', t, re.I)
        if m_g:
            t = m_g.group(1).strip()
        t = re.sub(r'^\d+\s+pages?\s+', '', t, flags=re.I)
        t = re.sub(r'\s+(?:97[89]\d{10}|\d{9}[\dXx]|B0[A-Z0-9]{8})\s*\*?$', '', t).strip()
        if not t or len(t) <= 1 or TAG_PURE_NUM_RE.match(t):
            return []
        if t.lower() in ('polar', 'roman historique', 'roman'):
            return [t[:1].upper() + t[1:].lower()]
        return [t]

    cleaned_per_book = {}
    freq = Counter()
    for bid in db.all_book_ids():
        orig = list(db.field_for('tags', bid) or [])
        new_list = []
        for raw in orig:
            for res in _transform_tag(raw):
                if res not in new_list:
                    new_list.append(res)
                    freq[res] += 1
        cleaned_per_book[bid] = new_list

    buckets = defaultdict(list)
    for tag, cnt in freq.items():
        k = _norm_alnum(tag)
        if len(k) > 4 and k.endswith('s') and k != 'americans':
            k = k[:-1]
        if k:
            buckets[k].append((cnt, sum(1 for c in tag if ord(c) > 127), tag))

    canon_map = {}
    for items in buckets.values():
        if len(items) > 1:
            items.sort(key=lambda x: (-x[0], -x[1], x[2]))
            target = items[0][2]
            for _, _, src in items[1:]:
                canon_map[src] = target

    tags_upd = {}
    for bid in db.all_book_ids():
        orig = list(db.field_for('tags', bid) or [])
        final = []
        for t in cleaned_per_book[bid]:
            t2 = canon_map.get(t, t)
            if t2 not in final:
                final.append(t2)
        if final != orig:
            tags_upd[bid] = final
    return tags_upd, len(canon_map)


def _real_img_size(head):
    if head.startswith(b'\x89PNG\r\n\x1a\n') and len(head) >= 24:
        return struct.unpack('>II', head[16:24])
    if head.startswith(b'\xff\xd8'):
        i, best = 2, None
        while i + 9 < len(head):
            if head[i] != 0xff:
                break
            marker = head[i + 1]
            if marker in (0xc0, 0xc1, 0xc2):
                h, w = struct.unpack('>HH', head[i + 5 : i + 9])
                if not best or w * h > best[0] * best[1]:
                    best = (w, h)
            if marker in (0xd9, 0xda):
                break
            seg_len = struct.unpack('>H', head[i + 2 : i + 4])[0]
            i += 2 + seg_len
        return best
    return None

def _scan_one_cover(item):
    bid, ep, has_cov, cpath = item
    if not ep or not os.path.exists(ep):
        return None
    cur_area = 0
    if has_cov:
        if not os.path.exists(cpath) or os.path.getsize(cpath) >= 15360:
            return None
        with open(cpath, 'rb') as f:
            dims = _real_img_size(f.read(131072))
        if not dims or (dims[0] >= 300 and dims[1] >= 450):
            return None
        cur_area = dims[0] * dims[1]
    try:
        with zipfile.ZipFile(ep) as z:
            best = None
            for n in z.namelist():
                if n.lower().endswith(('.jpg', '.jpeg', '.png')):
                    with z.open(n) as zf:
                        d = _real_img_size(zf.read(131072))
                    if d and d[0] * d[1] > cur_area * 1.5 and d[0] >= 300 and d[1] >= 400:
                        if not best or d[0] * d[1] > best[1][0] * best[1][1]:
                            best = (n, d)
            if best:
                return (bid, z.read(best[0]))
    except Exception:
        pass
    return None


def upgrade_covers_from_epub(db):
    items = [(bid, db.format_abspath(bid, 'EPUB'), bool(db.field_for('has_cover', bid)), os.path.join(os.path.dirname(db.format_abspath(bid, 'EPUB') or ''), 'cover.jpg')) for bid in db.all_book_ids() if 'EPUB' in db.formats(bid)]
    with ThreadPoolExecutor(max_workers=8) as ex:
        return dict(r for r in ex.map(_scan_one_cover, items) if r)


AMZ_URL_RE = re.compile(
    r"\s*(?:<a\b[^>]*>)?\s*https?://(?:www\.)?amazon\.[a-z\.]+/[^\s<\"']*/dp/([0-9A-Z]{10})(?:[^\s<\"']*)\s*(?:</a>)?\s*",
    re.I,
)
STYLE_BLOCK_RE = re.compile(r"<style\b[^>]*>.*?</style>|<!--.*?-->", re.I | re.S)
ATTR_STRIP_RE = re.compile(r"<(p|div|span|font|b|strong|i|em|br)\b[^>]*>", re.I)
FAKE_COMM_RE = re.compile(
    r"^(?:(?:version|build|rev(?:ision)?)\s*#?\d+(?:\s*[-–—]\s*\d{4}-\d{2}-\d{2}[^\n]*)?|"
    r"(?:generated|created|converted|digitized|scanned|processed|produced)\s+(?:by|with|using)\s+[^\n]{2,50}|"
    r"(?:converti|num[ée]ris[ée]|g[ée]n[ée]r[ée]|cr[ée][ée])\s+(?:par|avec)\s+[^\n]{2,50}|"
    r"(?:epub2go\.com|calibre|sigil|pandoc|kindlegen|feedbooks|manybooks)[^\n]{0,40}|"
    r"language\s+notes\s*text\s*:[^\n]*|"
    r"(?:no\s+(?:description|summary|synopsis|overview)|aucune?\s+(?:description|r[ée]sum[ée])|"
    r"sin\s+(?:descripci[óo]n|resumen)|keine\s+beschreibung|nessuna\s+descrizione)(?:\s+(?:available|disponible|verf[üu]gbar))?\.?|"
    r"n/?a|tbd|none|unknown|inconnu)$",
    re.I,
)
COMM_PREFIX_RE = re.compile(r"^(?:summary|synopsis|description|overview|blurb|r[ée]sum[ée]|sinopsis|beschreibung|descrizione)\s*:\s*", re.I)
JUNK_ID_KEYS = frozenset({"uri", "urn", "guid", "imrid", "noid", "epubbud", "calibre", "uuid"})
UUID_VAL_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.I)

def clean_comments_and_recycle_asins(db):
    comm_upd, id_upd, recycled = {}, {}, 0
    for bid in db.all_book_ids():
        raw = db.field_for("comments", bid)
        if not raw: continue
        txt = raw
        m_amz = AMZ_URL_RE.search(txt)
        if m_amz:
            code = m_amz.group(1).upper()
            ids = dict(db.field_for("identifiers", bid) or {})
            if _is_valid_isbn(code) and "isbn" not in ids:
                ids["isbn"] = code; id_upd[bid] = ids; recycled += 1
            elif code.startswith("B0") and "amazon" not in ids:
                ids["amazon"] = code; id_upd[bid] = ids; recycled += 1
            txt = AMZ_URL_RE.sub(" ", txt)
        if re.search(r'MsoNormal|<style\b|font-family\s*:|margin-(?:top|bottom)\s*:|<!--|class="?Mso', txt, re.I):
            txt = STYLE_BLOCK_RE.sub("", txt)
            txt = ATTR_STRIP_RE.sub(lambda m: "<br>" if m.group(1).lower() == "br" else ("<p>" if m.group(1).lower() in ("p", "div") else ""), txt)
            txt = re.sub(r"</(?:div|span|font)>", lambda m: "</p>" if "div" in m.group(0).lower() else "", txt, flags=re.I)
            txt = re.sub(r"<p>\s*</p>", "", txt, flags=re.I)
        plain = " ".join(TAG_HTML_RE.sub(" ", html.unescape(txt)).split()).strip()
        p_core = COMM_PREFIX_RE.sub("", plain).strip()
        t_norm = " ".join((db.field_for("title", bid) or "").split()).strip().lower()
        a_norm = {" ".join(a.split()).strip().lower() for a in (db.field_for("authors", bid) or ())}
        if len(plain) < 15 or FAKE_COMM_RE.match(plain) or (p_core and (p_core.lower() == t_norm or p_core.lower() in a_norm)):
            comm_upd[bid] = None
        elif txt.strip() != raw.strip():
            comm_upd[bid] = txt.strip()
    return comm_upd, id_upd, recycled

def clean_all_identifiers(db, isbn_upd, amz_id_upd):
    merged = {}
    for bid in (set(db.all_book_ids()) | set(isbn_upd) | set(amz_id_upd)):
        orig = dict(db.field_for("identifiers", bid) or {})
        cur = dict(isbn_upd[bid]) if bid in isbn_upd else dict(orig)
        if bid in amz_id_upd: cur.update(amz_id_upd[bid])
        nxt = {}
        for k, v in cur.items():
            kl = k.strip().lower()
            if kl in JUNK_ID_KEYS: continue
            val = re.sub(r"\.(epub|pdf|mobi|azw3?)$", "", (v or "").strip(), flags=re.I)
            if not val or (kl == "mobi-asin" and UUID_VAL_RE.match(val)): continue
            if kl == "e-isbn":
                if _is_valid_isbn(val) and "isbn" not in nxt and "isbn" not in cur:
                    nxt["isbn"] = re.sub(r"[^0-9X]", "", val.upper())
                continue
            nxt[kl] = val
        if nxt != orig: merged[bid] = nxt
    return merged

SELF_PUB_RE = re.compile(
    r"^\s*\(?\s*(?:auto[\s\-]?[ée]dit(?:ion|[ée])|self[\s\-]?(?:published|publishing|edited)|"
    r"createspace(?:\s+independent\s+publishing\s+platform)?|kindle\s+direct\s+publishing|kdp)\s*\)?\s*$",
    re.I,
)
PUB_NOISE_RE = re.compile(r"\s*(?:\((?:https?://[^)]+|fait\s+par[^)]+|ebook\s+de[^)]+)\)|/\s*epub-online)\s*$", re.I)

def polish_publishers_and_small_covers(db):
    counts = Counter()
    for bid in db.all_book_ids():
        p = db.field_for('publisher', bid)
        if p:
            counts[p] += 1
    majors = [p for p, c in counts.items() if c >= 5 and len(p.strip()) >= 5]
    fuzzy_map = {}
    for p, c in counts.items():
        if c < 5 and len(p.strip()) >= 6:
            nk = _canon_pub_key(p)
            for m in majors:
                mk = _canon_pub_key(m)
                if nk and mk and nk != mk and abs(len(nk) - len(mk)) <= 2 and SequenceMatcher(None, nk, mk).ratio() >= 0.88:
                    fuzzy_map[p] = m
                    break
    pub_upd, cov_upd = {}, {}
    for bid in db.all_book_ids():
        p = (db.field_for('publisher', bid) or '').strip()
        if p:
            cleaned = PUB_NOISE_RE.sub('', p).strip()
            if re.fullmatch(r'\d{4}', cleaned):
                pub_upd[bid] = None
            elif SELF_PUB_RE.match(cleaned):
                au = db.field_for('authors', bid) or ()
                if au:
                    pub_upd[bid] = au[0]
            elif cleaned in fuzzy_map:
                pub_upd[bid] = fuzzy_map[cleaned]
            elif cleaned != p:
                pub_upd[bid] = cleaned
        if 'EPUB' in db.formats(bid) and not db.field_for('has_cover', bid):
            ep = db.format_abspath(bid, 'EPUB')
            csz = 0
            if ep and zipfile.is_zipfile(ep):
                try:
                    with zipfile.ZipFile(ep) as z:
                        cs = [(z.getinfo(n).file_size, n) for n in z.namelist() if n.lower().endswith(('.jpg', '.jpeg', '.png')) and 'cover' in os.path.basename(n).lower() and 'back' not in os.path.basename(n).lower()]
                        if cs and max(cs)[0] > max(csz * 2, 20480):
                            cov_upd[bid] = z.read(max(cs)[1])
                except Exception:
                    pass
    return pub_upd, cov_upd

def _check_single_xml_archive(item):
    bid, fmt, path, auths, title = item
    try:
        with zipfile.ZipFile(path) as z:
            names = set(z.namelist())
            if "META-INF/container.xml" not in names:
                return ("bad_xml", bid, auths, f"[{fmt}] {title} (missing container.xml)")
            c_root = ET.fromstring(z.read("META-INF/container.xml"))
            rf = next((el.attrib.get("full-path") for el in c_root.iter() if el.tag.endswith("rootfile")), None)
            if not rf or rf not in names:
                return ("bad_xml", bid, auths, f"[{fmt}] {title} (missing OPF)")
            for n in sorted(names):
                if n.lower().endswith(("html", "htm", "xhtml", "opf", "ncx")):
                    try:
                        ET.fromstring(z.read(n))
                    except ET.ParseError as e:
                        if "undefined entity" not in str(e):
                            return ("bad_xml", bid, auths, f"[{fmt}] {title} ({os.path.basename(n)}: {e})")
    except ET.ParseError as e:
        return ("bad_xml", bid, auths, f"[{fmt}] {title} (container.xml: {e})")
    except Exception:
        pass
    return None

def check_epub_xml_deep(db, progress_cb=None):
    tasks = []
    for bid in db.all_book_ids():
        fmts = set(db.formats(bid))
        if not (fmts & {"EPUB", "KEPUB"}): continue
        title = db.field_for("title", bid) or ""
        auths = ", ".join(db.field_for("authors", bid) or ())
        for fmt in ("EPUB", "KEPUB"):
            if fmt in fmts:
                fp = db.format_abspath(bid, fmt)
                if fp and os.path.exists(fp): tasks.append((bid, fmt, fp, auths, title))
    hits, tot = [], len(tasks)
    if not tot: return hits
    ex = ThreadPoolExecutor(max_workers=min(8, max(2, os.cpu_count() or 4)))
    try:
        for i, res in enumerate(ex.map(_check_single_xml_archive, tasks), 1):
            if res: hits.append(res)
            if progress_cb and (i % 25 == 0 or i == tot):
                if progress_cb(i, tot) is False:
                    ex.shutdown(wait=False, cancel_futures=True)
                    return None
    finally:
        ex.shutdown(wait=False)
    return hits

def check_disk_integrity(db):
    lib_dir = getattr(db, 'library_path', None) or db.backend.library_path
    if not lib_dir or not os.path.isdir(lib_dir): return []
    nfc = lambda x: unicodedata.normalize('NFC', x)
    expected_books, expected_files, meta = {}, {}, {}
    for bid in db.all_book_ids():
        rel = nfc((db.field_for('path', bid) or '').replace('\\', '/').strip('/'))
        if rel: expected_books[bid] = rel
        t = db.field_for('title', bid) or ''; au = ', '.join(db.field_for('authors', bid) or ())
        meta[bid] = (t, au)
        for fmt in db.formats(bid):
            ap = db.format_abspath(bid, fmt)
            rf = nfc(os.path.relpath(ap, lib_dir).replace('\\', '/')) if ap else (f"{rel}/{os.path.basename(rel)}.{fmt.lower()}" if rel else "")
            if rf: expected_files[rf] = (bid, fmt)
    issues, seen_files = [], set()
    for a_ent in os.scandir(lib_dir):
        if a_ent.name.startswith('.') or not a_ent.is_dir(follow_symlinks=False): continue
        book_dirs = [b_ent for b_ent in os.scandir(a_ent.path) if not b_ent.name.startswith('.') and b_ent.is_dir(follow_symlinks=False)]
        if not book_dirs:
            issues.append(('orphan_author', 0, nfc(a_ent.name), '—'))
            continue
        for b_ent in book_dirs:
            rel_b = nfc(f"{a_ent.name}/{b_ent.name}")
            m = re.search(r'\((\d+)\)$', nfc(b_ent.name))
            bid = int(m.group(1)) if m else 0
            if not bid or expected_books.get(bid) != rel_b:
                issues.append(('orphan_book', bid, rel_b, '—'))
                continue
            for f_ent in os.scandir(b_ent.path):
                if f_ent.name.startswith('.') or not f_ent.is_file(follow_symlinks=False): continue
                if f_ent.name.lower() in ('cover.jpg', 'metadata.opf'): continue
                rel_f = nfc(f"{rel_b}/{f_ent.name}")
                if rel_f in expected_files: seen_files.add(rel_f)
                else: issues.append(('untracked_file', bid, rel_f, f"[{bid}] {meta[bid][0]} ({meta[bid][1]})"))
    for rf, (bid, fmt) in sorted(expected_files.items()):
        if rf not in seen_files:
            issues.append(('missing_file', bid, f"{fmt}: {rf}", f"[{bid}] {meta[bid][0]} ({meta[bid][1]})"))
    return issues
