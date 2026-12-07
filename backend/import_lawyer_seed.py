
import json
import sys
from pathlib import Path

from lawyer_directory import db

BASE_DIR = Path(__file__).resolve().parent
SEED_PATH = BASE_DIR / "lawyer_directory_seed.json"


def import_lawyers(db_path=None):
    if not SEED_PATH.exists():
        raise FileNotFoundError(f"Seed file not found: {SEED_PATH}")

    with SEED_PATH.open("r", encoding="utf-8") as file:
        lawyers = json.load(file)

    if not isinstance(lawyers, list):
        raise ValueError("Invalid seed file format.")

    # Validate all records before changing the database.
    for lawyer in lawyers:
        if not lawyer.get("full_name"):
            raise ValueError("A lawyer record is missing its name.")

        if not db.normalize_enrollment(lawyer.get("enrollment_number")):
            raise ValueError(
                f"Missing enrollment number: {lawyer['full_name']}"
            )

        if lawyer.get("credential_status") not in db.STATUSES:
            raise ValueError(
                f"Invalid credential status: {lawyer['full_name']}"
            )

    db.init_db(db_path)

    created = 0
    existing = 0
    specs_added = 0
    sources_added = 0

    with db.connection(db_path) as conn:

        for lawyer in lawyers:
            enrollment = db.normalize_enrollment(
                lawyer.get("enrollment_number")
            )
            council = db.clean(lawyer.get("state_bar_council")) or ""

            # Match an existing lawyer.
            row = conn.execute(
                """
                SELECT id FROM lawyers
                WHERE enrollment_number_normalized = ?
                AND LOWER(COALESCE(state_bar_council, '')) = LOWER(?)
                LIMIT 1
                """,
                (enrollment, council),
            ).fetchone()

            if row:
                lawyer_id = row["id"]
                existing += 1

            else:
                now = db.utc_now()

                cursor = conn.execute(
                    """
                    INSERT INTO lawyers (
                        full_name,
                        enrollment_number,
                        enrollment_number_normalized,
                        enrollment_year,
                        state_bar_council,
                        state,
                        district,
                        city,
                        office_address,
                        professional_phone,
                        professional_email,
                        phone_public,
                        email_public,
                        credential_status,
                        practice_status,
                        created_at,
                        updated_at
                    )
                    VALUES (
                        ?, ?, ?, ?, ?, ?, ?, ?,
                        NULL, NULL, NULL, 0, 0, ?, ?, ?, ?
                    )
                    """,
                    (
                        db.clean(lawyer.get("full_name")),
                        db.clean(lawyer.get("enrollment_number")),
                        enrollment,
                        lawyer.get("enrollment_year"),
                        council or None,
                        db.clean(lawyer.get("state")),
                        db.clean(lawyer.get("district")),
                        db.clean(lawyer.get("city")),
                        lawyer["credential_status"],
                        db.clean(lawyer.get("practice_status")) or "unknown",
                        now,
                        now,
                    ),
                )

                lawyer_id = cursor.lastrowid
                created += 1

            # Import specializations without duplicates.
            for specialization in lawyer.get("specializations", []):
                specialization = db.clean(specialization)

                if specialization:
                    cursor = conn.execute(
                        """
                        INSERT OR IGNORE INTO lawyer_specializations
                        (lawyer_id, specialization)
                        VALUES (?, ?)
                        """,
                        (lawyer_id, specialization),
                    )
                    specs_added += cursor.rowcount

            # Import source records without duplicates.
            for source in lawyer.get("sources", []):
                source_name = db.clean(source.get("source_name"))

                if not source_name:
                    continue

                source_url = db.clean(source.get("source_url"))
                source_type = db.clean(source.get("source_type"))
                source_date = db.clean(source.get("source_record_date"))

                duplicate = conn.execute(
                    """
                    SELECT id FROM lawyer_sources
                    WHERE lawyer_id = ?
                    AND source_name = ?
                    AND source_url IS ?
                    AND source_type IS ?
                    AND source_record_date IS ?
                    LIMIT 1
                    """,
                    (
                        lawyer_id,
                        source_name,
                        source_url,
                        source_type,
                        source_date,
                    ),
                ).fetchone()

                if duplicate:
                    continue

                conn.execute(
                    """
                    INSERT INTO lawyer_sources (
                        lawyer_id,
                        source_name,
                        source_url,
                        source_type,
                        source_record_date,
                        imported_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        lawyer_id,
                        source_name,
                        source_url,
                        source_type,
                        source_date,
                        db.utc_now(),
                    ),
                )

                sources_added += 1

    print("Lawyer directory import completed.")
    print(f"Profiles in seed file: {len(lawyers)}")
    print(f"Profiles created: {created}")
    print(f"Existing profiles matched: {existing}")
    print(f"Specializations added: {specs_added}")
    print(f"Source records added: {sources_added}")


if __name__ == "__main__":
    test_db = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    import_lawyers(test_db)

