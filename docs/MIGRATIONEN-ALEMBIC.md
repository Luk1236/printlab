# Datenbank-Migrationen: Alembic als einziger Weg

Stand 06.12.2026.

## Bestand (vorher)

`init_db()` in `backend/app/core/database.py` lief bei jedem Start so:

1. `Base.metadata.create_all` legt fehlende Tabellen nach dem aktuellen Modell an.
2. `run_migrations()` (`db_migrations_legacy.py`, `db_migrations_legacy_b.py`, `db_migrations_helpers.py`,
   `migrations_finance.py`) führt rund 1.000 idempotente `ALTER TABLE`/Backfill-Schritte aus, jedes Mal.
3. `apply_pending_migrations()` (`schema_migrations.py`) trägt eine leere Baseline in die eigene Tabelle
   `schema_migrations` ein.
4. Danach Verschlüsselung alter Secrets und Seeder.

`lifespan_flow` ruft `init_db()` vor dem Verbindungsaufbau zu den Druckern. Der Backup-Restore und `cli.py` rufen es
ebenfalls auf.

Unter `backend/alembic/` gab es eine Baseline-Revision `20261205_001`. Alembic stand aber nicht in
`requirements.txt`, war nicht installiert und wurde nie aufgerufen.

Messung mit einer echten Alt-DB (Upstream v0.2.4.7, 61 Tabellen, 792 Spalten) gegen eine frische DB:

- Gleiche Tabellen und Spalten.
- 54 Abweichungen. Die meisten betreffen NOT NULL und Defaults, weil SQLite das per `ALTER` nicht ändern kann.
- Darunter echte Fehler:
  - `active_print_spoolman.filament_usage` bleibt NOT NULL. Der Legacy-Fix sucht `TEXT NOT NULL`, die Tabelle hat
    aber `JSON NOT NULL`.
  - `print_queue.bed_levelling`/`flow_cali`/`nozzle_offset_cali` sind noch BOOLEAN statt VARCHAR(8).
  - `print_archives.bambuddy_forced_timelapse` bleibt als NOT-NULL-Spalte übrig.
  - Der Fremdschlüssel `print_archives.library_file_id` fehlt.

## Ziel

- Schemaänderungen nur noch als Alembic-Revision.
- Der Legacy-Pfad ist eingefroren und läuft genau einmal je Datenbank, als Brücke.
- SQLite und PostgreSQL bleiben unterstützt.

## Ablauf (nachher)

`migrate_schema(conn)` in `backend/app/core/schema_upgrade.py`, aufgerufen von `init_db()`:

1. **Brücke, nur wenn `alembic_version` fehlt** (frische DB, jeder Altstand, Restore eines alten Backups):
   1. `create_all`.
   2. Eingefrorene Legacy-Migrationen.
   3. Nur SQLite: Tabellen, deren Spalten oder Fremdschlüssel vom Modell abweichen, werden nach dem Modell neu
      aufgebaut, die Daten kopiert.
   4. Alte Tabelle `schema_migrations` entfernen.
   5. `alembic stamp 20261205_001` (Baseline).
2. **Immer:** `alembic upgrade head` auf derselben Verbindung (async über `run_sync`, kein zweiter Treiber nötig).

Danach laufen auf einer DB mit `alembic_version` weder `create_all` noch Legacy-Schritte.

## Regeln für neue Änderungen

- Neue Revision unter `backend/alembic/versions/` mit `down_revision` = bisheriger Head.
- Die Brücke legt eine frische oder alte DB mit `create_all` nach dem *aktuellen* Modell an und läuft danach alle
  Revisionen ab der Baseline. Deshalb müssen Revisionen idempotent sein. Dafür gibt es die Helfer in
  `backend/app/core/migration_ops.py`: `add_column_if_missing`, `create_table_if_missing`,
  `create_index_if_missing`.
- In `db_migrations_legacy*.py` kommt nichts mehr dazu.

## Tests

`backend/tests/integration/test_alembic_migration_paths.py`:

| Fall | Erwartung |
|---|---|
| Frische DB | Revision = Head |
| Altstand v0.2.4.7 (Schema-Fixture plus Datenzeilen) | Schema identisch zur frischen DB, Daten erhalten, Revision = Head |
| Baseline-Stand mit `alembic_version` = Baseline | Nur `upgrade head`, Schema identisch zur frischen DB. Fängt vergessene Revisionen ab. |
| Zweiter Start | Ändert nichts |
| Revisionskette | Genau ein Head |

Der Schemavergleich ist exakt: Spalten (Typ, NOT NULL, Default, PK), Indizes, Fremdschlüssel, Trigger.

## Grenzen

- Der Neuaufbau in Brückenschritt 3 gibt es nur für SQLite. PostgreSQL ändert Typen und NOT NULL schon per
  `ALTER` in den Legacy-Schritten.
- Für PostgreSQL gibt es keinen Test in der Suite: Es läuft dort kein Server.
