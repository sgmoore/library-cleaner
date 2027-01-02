![Library Cleaner](assets/logo.svg)

![License: MIT](https://img.shields.io/badge/License-MIT-0277bd) ![Calibre 5.0+](https://img.shields.io/badge/Calibre-5.0%2B-0097a7) ![Platform](https://img.shields.io/badge/Platform-Windows%20%7C%20macOS%20%7C%20Linux-10b981)

> [🇬🇧 English](#english) · [🇫🇷 Français](#francais)

<a id="english"></a>
## 🇬🇧 English

**Library Cleaner** is a fast, non-destructive Calibre plugin designed to clean up large ebook libraries, detect duplicates in linear time, and fix metadata issues.

![Library Cleaner Workflow](assets/workflow.svg)

### Key Features

- **Smart Title & Author Cleanup**: Removes file extensions, trailing bracketed tags, genre subtitles (`: roman`, `: thriller`), leading/trailing inverted articles (`, The`, `, A`, `, An`, `, Le`, `, La`, `, Les`), and `(YYYY)` year suffixes; normalizes `Last, First` author names, fixes uppercase/lowercase drift, and splits concatenated co-authors, and lets you choose between spaced (`H. Y.`) or compact (`H.Y.`) author initials.
- **Smart Tag Cleanup & Canonical Deduplication**: Strips noisy metadata prefixes (`Genre :`, `Cycle :`), ISO timestamps, trailing ISBNs/ASINs, summary fragments, and duplicate author-name tags; merges accent, case, hyphen, and singular/plural tag variants (`Thriller` / `Thrillers`) in `O(N)`; optionally extracts publisher sub-collections as tags (unchecked by default, filtering generic terms like `Books`, `Hardcover`, `Press`, `Paperback`).
- **Canonical Publisher Merging & ISBN Validation**: Deduplicates publisher variants (`Acme Press` / `Acme Publishing`, `Publisher-A` / `Publisher A`) in `O(N)`, normalizes valid ISBN-10/13 checksums, extracts embedded ISBN-13s, and purges fake hash/internal IDs.
- **Canonical Series Merging & Conflict Detection**: Automatically merges series split by leading articles (`The`/`A`/`An`), accents, case, or hyphens, and flags series with duplicate volume numbers (`series_index`).
- **Missing Publication Date Recovery**: Restores missing (`0101`) publication dates offline from internal EPUB `.opf` headers, copyright/colophon pages, book summaries, or `(YYYY)` title suffixes, and strips file extensions from ISBN identifiers.
- **Summary Cleanup & ISBN/ASIN Recycling**: Strips messy Word/HTML stylesheets (`MsoNormal`, `<style>`), clears stub summaries (`< 15` chars), removes trailing store URLs, and recycles valid ISBN-10 / ASIN codes embedded in those URLs into `identifiers`.
- **Disk vs. SQLite Integrity Audit (`O(N)`)**: Fast read-only filesystem scan (with Unicode NFC normalization) detecting missing format files, orphaned folders, and untracked files.
- **Empty Books, Fake EPUBs & Broken OCR Detection**: Automatically scans internal EPUB/KEPUB archives in parallel during analysis to flag corrupted ZIP files, unreadable OCR scans, and mislabeled languages (symmetric `eng` ↔ `fra`).
- **Optional HD Cover Upgrade**: Safely replaces missing or low-resolution (`< 300x450 px`) covers with high-resolution cover images embedded inside the book's EPUB when enabled (unchecked by default).
- **Optional Redundant MOBI/PRC Purge**: Safely removes unencrypted `.mobi` and `.prc` files (checked via PalmDOC header `rec0 + 0x0C`, unchecked by default) only when a clean `.epub` source already exists, while strictly preserving `100 %` of Amazon `AZW`/`AZW3` files.
- **Interactive Tree Preview & Dry-Run TSV Export**: Inspect every proposed change grouped by category or individual book with tri-state checkboxes, colorblind-friendly warning/info badges, live search/filter bar, **Check All / Uncheck All** buttons, right-click any entry or heading to mark related books in Calibre (`marked:true`), and export a full `.tsv` dry-run audit report before modifying anything.
- **Fast Duplicate Detection & Author Canonicalization**: Finds exact and fuzzy book/author duplicates in `O(N)` linear time, lets you double-click any duplicate pair to swap which book is kept (`[KEEP #ID]` vs `[MERGE #ID]`), automatically transfers missing formats, tags, summaries, series, and ISBNs to the kept book before removal, and merges author variants without false positives.
- **Dedicated Plugin Icon**: Includes a custom toolbar badge (`images/icon.png`) so it never collides with Calibre's built-in *Polish books* icon.

### Installation

1. Download the latest `Library_Cleaner.zip` from the [Releases](https://github.com/xma/library-cleaner/releases) page.
2. Open **Calibre** -> **Preferences** -> **Plugins** -> **Load plugin from file** and select `Library_Cleaner.zip`.
3. Restart Calibre (or install via CLI: `calibre-customize -a Library_Cleaner.zip`).

### Safety First

Every destructive action in Calibre automatically creates a timestamped backup (`metadata.db.bak_*`) and snapshots modified covers and OPF files before writing any changes. Backups are kept outside the library, in the `plugins/library_cleaner_backups` folder of Calibre's configuration directory. Automatic rotation keeps the 5 most recent backups. The built-in **Restore Last Backup** button restores `metadata.db`, recovers deleted books from `.caltrash`, removes formats added during duplicate merges, and reverts replaced `cover.jpg` files.

### Community & Contributors

Special thanks to all testers and community members on MobileRead and Reddit — see [CONTRIBUTORS.md](CONTRIBUTORS.md).

---

<a id="francais"></a>
## 🇫🇷 Français

Plugin Calibre rapide et non destructif d'entretien de bibliothèque : normalisation des titres et auteurs, déduplication canonique des séries/éditeurs/tags, récupération des dates, contrôle d'intégrité EPUB et détection des doublons en temps linéaire.

### Fonctionnalités

- **Nettoyage des résumés & recyclage d'ISBN/ASIN** : purge des feuilles de style Word/HTML sales (`MsoNormal`, `<style>`), suppression des faux résumés (`< 15` car.) et des URLs marchandes en fin de résumé tout en recyclant les ISBN-10 / ASIN valides qu'elles contiennent.
- **Contrôle d'intégrité Disque / SQLite en `O(N)`** : audit rapide en lecture seule (avec normalisation Unicode NFC) détectant les fichiers manquants, dossiers orphelins et fichiers non référencés.
- **Fiches sans format, faux EPUB & détection OCR** : contrôle parallèle de l'intégrité ZIP de tous les EPUB/KEPUB durant l'analyse, détection des scans OCR cassés (avec décodage des entités HTML) et correction hybride des langues (symétrique `eng` ↔ `fra`).
- **Amélioration optionnelle des couvertures HD** : remplace les couvertures manquantes ou basse résolution (`< 300x450 px`) par l'image haute définition embarquée dans l'EPUB (case optionnelle, décochée par défaut).
- **Purge optionnelle des formats MOBI/PRC redondants** : suppression sécurisée (décochée par défaut) des fichiers `.mobi` et `.prc` non chiffrés (vérification de l'en-tête PalmDOC `rec0 + 0x0C`) uniquement lorsqu'un `.epub` source est déjà présent sur le livre, tout en préservant `100 %` des fichiers Amazon `AZW`/`AZW3`.
- **Nettoyage intelligent & déduplication des tags** : purge des étiquettes parasites (horodatages ISO, fragments de résumés > 55 car., ISBN/ASIN collés, préfixes `Genre :`/`Cycle :` et tags identiques aux noms d'auteurs) et fusion en `O(N)` des variantes d'accents, casse, tirets et singulier/pluriel (`Thriller` / `Thrillers`), et option (décochée par défaut) pour extraire les sous-collections d'éditeurs en tags en filtrant les termes génériques (`Books`, `Hardcover`, `Press`...).
- **Fusion canonique des éditeurs & validation des ISBN** : déduplication en `O(N)` des variantes d'éditeurs (`Acme Press` / `Acme Publishing`, `Publisher-A` / `Publisher A`), normalisation et contrôle checksum modulo 10/11 des ISBN-10/13, extraction des ISBN-13 encapsulés et purge des faux ISBN (hashs/IDs internes).
- **Fusion canonique des séries & détection des conflits de tomes** : regroupement automatique en `O(N)` des séries scindées par une variante d'article initial (`The`/`A`/`An`), d'accent, de casse ou de tiret, et signalement des séries ayant plusieurs livres sur le même numéro de tome (`series_index`).
- **Restauration des dates de publication** : extraction de l'année réelle depuis l'en-tête `.opf`, les pages de copyright/colophon des EPUB, le résumé (`comments`) ou l'année entre parenthèses dans le titre (`(YYYY)`), ainsi que le nettoyage des extensions de fichiers dans les identifiants ISBN.
- **Normalisation de la casse & détection d'intrus** : correction de la casse (`Prénom NOM` → `Prénom Nom`), choix optionnel de l'espacement des initiales (`H.Y.` vs `H. Y.`), et signalement des fichiers système, administratifs, pages Wikipédia, notices de couverture ou inversions Titre/Auteur.
- **Aperçu interactif & Export Dry-Run (`.tsv`)** : arbre tri-état dépliable par catégorie et par livre avec badges d'alerte accessibles (daltoniens) permettant de tout inspecter ou décocher avant application, avec barre de recherche en direct, boutons **Tout cocher / Tout décocher**, menu contextuel clic-droit pour marquer les livres liés dans Calibre (`marked:true`), et export d'un rapport d'audit complet au format `.tsv`.
- **Déduplication d'auteurs & de livres en `O(N)`** : fusion canonique des variantes d'accents, casse, inversions `Nom, Prénom`, initiales (`J.R.R.` ↔ `J. R. R.`) et ordre des prénoms, et fusion sécurisée des doublons avec inversion par double-clic (`[GARDER #ID]` vs `[FUSIONNER #ID]`) avec rapatriement automatique des formats, tags, résumés, séries et ISBN manquants vers le livre conservé.
- **Vérification XML approfondie des EPUB/KEPUB (optionnelle)** : case à cocher à la demande avec progression annulable inspectant la structure XML interne (`container.xml`, `.opf`, `.ncx`, chapitres XHTML) afin de signaler les vraies corruptions structurelles (`[XML CORROMPU]`, balises non fermées, contenu parasite après `</html>`) sans faux positifs sur les entités HTML classiques.
- **Icône dédiée** : badge propre (`images/icon.png`) évitant toute confusion avec l'icône native *Polir des livres*.

### Installation

1. Télécharger la dernière archive `Library_Cleaner.zip` depuis la page [Releases](https://github.com/xma/library-cleaner/releases).
2. Ouvrir **Calibre** > *Préférences > Extensions > Charger une extension à partir d'un fichier*.
3. Sélectionner `Library_Cleaner.zip` puis redémarrer Calibre.

### Sécurité & Restauration

Chaque nettoyage crée automatiquement une sauvegarde horodatée (`metadata.db.bak_*`) ainsi qu'un instantané des couvertures remplacées et des fichiers OPF. Les sauvegardes sont conservées hors de la bibliothèque, dans le dossier `plugins/library_cleaner_backups` du répertoire de configuration de Calibre. Une rotation automatique conserve les 5 sauvegardes les plus récentes. Le bouton **Restaurer le Dernier Backup** rétablit `metadata.db`, replace les livres supprimés depuis `.caltrash`, retire les formats ajoutés lors des fusions de doublons et restaure les fichiers `cover.jpg` d'origine.

### Communauté & Contributeurs

Merci à tous les testeurs des forums MobileRead et Reddit — voir [CONTRIBUTORS.md](CONTRIBUTORS.md).

### Licence

Sources du plugin sous licence **MIT** (voir `LICENSE`). L'ensemble combiné chargé dans Calibre relève de la **GNU GPL v3**.

### Crédits

Conçu et développé par **xma** avec l'assistance de **Gemini** (Google).
