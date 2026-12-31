# Security Policy

## Local-Only & Non-Destructive Design
- **100% Offline:** Library Cleaner makes zero network requests, collects no telemetry, and sends no library metadata to external services.
- **Atomic Backups:** Before modifying any data, the plugin creates a timestamped SQLite backup (`metadata.db.bak_*`), snapshots replaced covers, logs merged formats, and moves deleted books to `.caltrash`.
- **Official Calibre API:** All database writes go through Calibre official `new_api` methods.

## Supported Versions
- Only the latest release (`v3.14.1592`) is actively maintained.

## Reporting a Vulnerability
If you discover a bug that could affect library integrity or data safety, please open an issue or a private security advisory on the GitHub repository with steps to reproduce.
