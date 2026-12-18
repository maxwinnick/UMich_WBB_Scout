"""Club-program matching and the class year an age group implies (no network, no database)."""

from app.circuits import same_program
from app.pathways import age_group, class_year


def test_same_program_ignores_age_group_and_circuit_suffixes():
    assert same_program("Houston Hoops 17U", "Houston Hoops")
    assert same_program("Central Florida Elite 2022 Select 17U", "Central Florida Elite")
    assert not same_program("Texas LoneStar", "Cal Stars")


def test_age_group_and_class_year():
    assert [age_group(d) for d in ("17U", "Girls EYBL 16U", "15U", "Girls EYBL", "", None)] == [17, 16, 15, None, None, None]
    assert age_group("Girls EYBL", "Tennessee Flight 17U") == 17          # Synergy files the top tier without an age
    assert class_year(2025, "17U") == 2026 and class_year(2025, "15U") == 2028
    assert class_year(2025, "High School Girls", "Bishop Lynch Friars (TX)") is None
