# Contributors & Community Feedback

Thank you to everyone in the Calibre community who tested **Library Cleaner**, reported edge cases, and suggested improvements!

## Golden Code Contributors (GitHub)
- **[@sgmoore](https://github.com/sgmoore) / GitHub** — Contributed 7 pull requests (#3–#9): non-modal dialog workflow with live library-change guard, hot library reload on backup restore, external backup isolation with `metadata.opf` snapshot/restore, author uppercase initials & lowercase `aka` preservation, single-pass fixed-point publisher cleanup, `O(N)` UI tree ticking & batch-apply optimizations, and right-click context menu to mark related books in Calibre.

## MobileRead (`MobileRead Forums`)
- **Terisa de morgan / MobileRead** — Suggested the interactive item-by-item before/after preview tree, optional author initial spacing (`H.Y.` vs `H. Y.`), optional publisher sub-collection tag extraction (`Hardcover` / `Books`), and shared feedback on summary `<style>` tags and identifiers.
- **BetterRed / MobileRead** — Caught the initial toolbar/menu registration issue (`action_type = 'current'`), suggested removing the redundant single-item submenu, prompted keyboard shortcut support (`Preferences -> Shortcuts`), and shared forum guidance.
- **DNSB / MobileRead** — Diagnosed the initial `ModuleNotFoundError` packaging traceback (`plugin-import-name-library_cleaner.txt`), advised keeping Kobo progress backup out of scope in favor of *Kobo Utilities*, and tested on curated libraries.
- **Loom / MobileRead** — Pointed out the icon collision with Calibre's built-in *Polish books* action, leading to a dedicated plugin icon.

## Reddit (`r/Calibre`)
- **dickison123 / Reddit** — Detailed large-library testing in English that caught author initial punctuation/order edge cases (`A. Bertram Chandler`, `J. N. Chaney`), clarified EPUB text/OCR alert wording, and motivated full diff auditing.
- **l00ky_here / Reddit** — Critical feedback on comments/ISBN safety, non-destructive workflows, and complementary positioning alongside *Quality Check* and *Find Duplicates*.
- **Pretend-Bus-1083 / Reddit** — Suggested the interactive dry-run preview mode before applying batch changes to `metadata.db`.
- **Educational_Being161 / Reddit** — Reported the initial `ModuleNotFoundError` packaging issue on Calibre 9.21 (fixed in `v3.14.9`).
- **Admirable-Success-13 / Reddit** — Early community testing and encouragement.
