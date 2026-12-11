import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone

DEFAULT_DB_PATH = os.getenv("DATABASE_PATH", "data/museum_provenance.db")


@contextmanager
def get_connection(db_path: str = DEFAULT_DB_PATH):
    os.makedirs(os.path.dirname(db_path) or ".", exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db(db_path: str = DEFAULT_DB_PATH) -> None:
    with get_connection(db_path) as conn:
        cur = conn.cursor()

        cur.executescript(
            """
            CREATE TABLE IF NOT EXISTS artifacts (
                artifact_id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                creator TEXT NOT NULL,
                period TEXT NOT NULL,
                acquisition_date TEXT NOT NULL,
                donor TEXT NOT NULL,
                origin TEXT NOT NULL,
                valuation_tier TEXT NOT NULL,
                location TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS provenance_conflicts (
                conflict_id INTEGER PRIMARY KEY AUTOINCREMENT,
                artifact_id TEXT NOT NULL,
                field_name TEXT NOT NULL,
                catalogue_value TEXT NOT NULL,
                archival_value TEXT NOT NULL,
                source_ref TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'OPEN',
                FOREIGN KEY (artifact_id) REFERENCES artifacts(artifact_id)
            );

            CREATE TABLE IF NOT EXISTS correction_history (
                correction_id INTEGER PRIMARY KEY AUTOINCREMENT,
                artifact_id TEXT NOT NULL,
                field_name TEXT NOT NULL,
                old_value TEXT NOT NULL,
                new_value TEXT NOT NULL,
                justification TEXT NOT NULL,
                updated_by TEXT NOT NULL,
                action_status TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (artifact_id) REFERENCES artifacts(artifact_id)
            );

            CREATE TABLE IF NOT EXISTS conservation_intakes (
                intake_id INTEGER PRIMARY KEY AUTOINCREMENT,
                artifact_id TEXT NOT NULL,
                condition_issue TEXT NOT NULL,
                priority TEXT NOT NULL,
                reported_by TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'LOGGED',
                created_at TEXT NOT NULL,
                FOREIGN KEY (artifact_id) REFERENCES artifacts(artifact_id)
            );

            CREATE TABLE IF NOT EXISTS conversation_turns (
                turn_id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL,
                role TEXT NOT NULL,
                message TEXT NOT NULL,
                active_artifact_id TEXT,
                action_status TEXT,
                created_at TEXT NOT NULL
            );
            """
        )

        count = cur.execute("SELECT COUNT(*) FROM artifacts").fetchone()[0]
        if count == 0:
            _seed_synthetic_data(cur)


def _seed_synthetic_data(cur: sqlite3.Cursor) -> None:
    artifacts = [
        (
            "ART-1042",
            "Gilded Bronze Bodhisattva",
            "Unknown (Pala Workshop)",
            "11th Century CE",
            "1928-04-12",
            "Estate of Sir R. Mehta",
            "Eastern India",
            "HIGH_VALUE",
            "Gallery 4 - South Asian Bronzes",
        ),
        (
            "ART-2085",
            "Blue-and-White Porcelain Ewer",
            "Jingdezhen Kilns",
            "16th Century CE",
            "1954-11-03",
            "Bequest of M. Deshmukh",
            "Jiangxi, China",
            "STANDARD",
            "Storage Vault B - Shelf 12",
        ),
        (
            "ART-3110",
            "Illuminated Folio: Court Scene",
            "Attributed to Deccan School",
            "17th Century CE",
            "1961-07-19",
            "Purchased via London Auction House",
            "Golconda, India",
            "STANDARD",
            "Conservation Lab Queue",
        ),
    ]
    cur.executemany(
        """
        INSERT INTO artifacts (
            artifact_id, title, creator, period, acquisition_date,
            donor, origin, valuation_tier, location
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        artifacts,
    )

    conflicts = [
        (
            "ART-1042",
            "acquisition_date",
            "1928-04-12",
            "1924-09-18",
            "Registrar Ledger Vol. II, p. 44",
            "OPEN",
        ),
        (
            "ART-1042",
            "donor",
            "Estate of Sir R. Mehta",
            "Mehta Charitable Trust",
            "1924 Deed of Gift #88",
            "OPEN",
        ),
        (
            "ART-2085",
            "origin",
            "Jiangxi, China",
            "Fujian Export Kilns",
            "1989 Curatorial Note #12",
            "OPEN",
        ),
    ]
    cur.executemany(
        """
        INSERT INTO provenance_conflicts (
            artifact_id, field_name, catalogue_value, archival_value, source_ref, status
        ) VALUES (?, ?, ?, ?, ?, ?)
        """,
        conflicts,
    )

    now = datetime.now(timezone.utc).isoformat()
    cur.execute(
        """
        INSERT INTO correction_history (
            artifact_id, field_name, old_value, new_value,
            justification, updated_by, action_status, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            "ART-3110",
            "period",
            "18th Century CE",
            "17th Century CE",
            "Pigment analysis confirmed 17th-century lapis lazuli binding.",
            "Dr. A. Kapoor (Chief Curator)",
            "SUCCESS",
            now,
        ),
    )
