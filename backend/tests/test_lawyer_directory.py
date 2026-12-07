import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from lawyer_directory import db


def test_create_search_and_duplicate(tmp_path):
    test_db = tmp_path / "test_lawyers.sqlite"
    db.init_db(test_db)
    lawyer_id = db.add_lawyer({
        "full_name": "Sample Advocate",
        "enrollment_number": "ABC/123/2023",
        "state_bar_council": "Delhi Bar Council",
        "state": "Delhi",
        "city": "New Delhi",
        "specializations": ["Consumer Law", "Civil Law"],
        "professional_email": "private@example.com",
        "email_public": False,
    }, test_db)
    result = db.search_lawyers(search="Sample", state="Delhi", db_path=test_db)
    assert result["total"] == 1
    profile = db.get_lawyer(lawyer_id, test_db)
    assert profile["specializations"] == ["Civil Law", "Consumer Law"]
    assert profile["professional_email"] is None
    try:
        db.add_lawyer({
            "full_name": "Duplicate",
            "enrollment_number": "ABC-123-2023",
            "state_bar_council": "Delhi Bar Council",
        }, test_db)
    except ValueError:
        pass
    else:
        raise AssertionError("Duplicate enrollment should be rejected")


def test_contact_visible_only_with_opt_in(tmp_path):
    test_db = tmp_path / "test_lawyers.sqlite"
    db.init_db(test_db)
    lawyer_id = db.add_lawyer({
        "full_name": "Public Contact Advocate",
        "professional_email": "public@example.com",
        "email_public": True,
    }, test_db)
    assert db.get_lawyer(lawyer_id, test_db)["professional_email"] == "public@example.com"
