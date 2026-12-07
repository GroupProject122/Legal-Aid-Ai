
import json
import sqlite3
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "legal_aid.db"
OUTPUT_PATH = BASE_DIR / "lawyer_directory_seed.json"


def export_lawyers():
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row

    try:
        lawyers = connection.execute("""
            SELECT
                id,
                full_name,
                enrollment_number,
                enrollment_year,
                state_bar_council,
                state,
                district,
                city,
                credential_status,
                practice_status
            FROM lawyers
            ORDER BY id
        """).fetchall()

        result = []

        for lawyer in lawyers:
            lawyer_id = lawyer["id"]

            specializations = connection.execute("""
                SELECT specialization
                FROM lawyer_specializations
                WHERE lawyer_id = ?
            """, (lawyer_id,)).fetchall()

            sources = connection.execute("""
                SELECT
                    source_name,
                    source_url,
                    source_type,
                    source_record_date
                FROM lawyer_sources
                WHERE lawyer_id = ?
            """, (lawyer_id,)).fetchall()

            result.append({
                "full_name": lawyer["full_name"],
                "enrollment_number": lawyer["enrollment_number"],
                "enrollment_year": lawyer["enrollment_year"],
                "state_bar_council": lawyer["state_bar_council"],
                "state": lawyer["state"],
                "district": lawyer["district"],
                "city": lawyer["city"],
                "credential_status": lawyer["credential_status"],
                "practice_status": lawyer["practice_status"],
                "specializations": [
                    row["specialization"] for row in specializations
                ],
                "sources": [dict(row) for row in sources]
            })

        with OUTPUT_PATH.open("w", encoding="utf-8") as file:
            json.dump(result, file, ensure_ascii=False, indent=2)

        print(f"Exported {len(result)} lawyer profiles.")
        print(f"Output: {OUTPUT_PATH}")

    finally:
        connection.close()


if __name__ == "__main__":
    export_lawyers()
