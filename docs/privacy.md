# Privacy Design

This project is designed as a local-first object memory system.

## Current behavior

- The web app and CLI store observations in `backend/memory.db` on this computer. SQLite may also create `memory.db-wal` and `memory.db-shm` files. These files can contain private data and are excluded from Git.
- A new database starts empty. The optional CLI `import` command loads fictional example observations only when the database is empty; the examples are not real camera detections.
- Observations can be deleted from their detail page. This removes the database record but does not remove a snapshot file that may be associated with it.
- The current prototype does not capture camera footage, detect objects, enforce a confidence threshold, or automatically delete old records. The settings page only saves values for future features. Manual confidence is the user's own estimate.
- The documented backend command binds to `127.0.0.1`, and browser cross-origin access is limited to the local development frontend. The API has no authentication: anyone with access to the local machine can use it. Do not expose it to a network without adding appropriate access controls.
- Snapshots, if placed in `backend/storage/`, remain on disk and are excluded from Git. Back up or delete local database and snapshot files deliberately; deleting a record is not a complete data-erasure feature.

## Principles

- No cloud upload by default
- No remote camera streaming by default
- All object observations should be stored locally
- Users should be able to delete memory records
- The system should explain what it saw and when it saw it
- The project should avoid collecting unnecessary personal information

## Future direction

The first version may use simple image input instead of always-on cameras.

The goal is not to monitor people. The goal is to help users find misplaced everyday items.
