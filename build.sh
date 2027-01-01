#!/usr/bin/env bash
set -euo pipefail
OUT="Library_Cleaner${1:+-$1}.zip"
rm -f "$OUT" plugin-import-name-library_cleaner.txt
touch plugin-import-name-library_cleaner.txt
zip -qr "$OUT" plugin-import-name-library_cleaner.txt __init__.py rules.py dedup.py ui.py images/icon.png LICENSE README.md
rm -f plugin-import-name-library_cleaner.txt
echo "Archive générée : $(pwd)/$OUT"
