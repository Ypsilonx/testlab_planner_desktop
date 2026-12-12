"""Testy schématu a obecné serializace."""

from __future__ import annotations

import json
from datetime import date, datetime

import pytest

from factories import make_equipment, make_reservation, make_test
from lab_scheduler.models import (
    DEFAULT_PURPOSES,
    DEFAULT_TEST_STATES,
    RESERVATION_FIELD_LABELS,
    RESERVATION_RECOMMENDED,
    RESERVATION_REQUIRED,
    TEST_FIELD_LABELS,
    TEST_RECOMMENDED,
    TEST_REQUIRED,
    AuditEntry,
    EquipmentConfig,
    PeopleConfig,
    Person,
    Project,
    ProjectConfig,
    PurposeConfig,
    Reservation,
    ReservationStatus,
    Test,
    TestStateConfig,
    missing_fields,
)
from lab_scheduler.serialization import ModelError, from_dict, to_dict


def _json_round_trip(obj):
    """Projde objekt celou cestou na disk a zpět (přes skutečný JSON text)."""
    return from_dict(type(obj), json.loads(json.dumps(to_dict(obj))))


def test_test_and_reservation_round_trip():
    res = make_reservation()
    assert _json_round_trip(res) == res
    test = make_test()
    assert _json_round_trip(test) == test


def test_equipment_config_and_audit_round_trip():
    cfg = EquipmentConfig(version=3, items=[make_equipment(), make_equipment(id="eq_2", capacity=1)])
    assert _json_round_trip(cfg) == cfg
    entry = AuditEntry(
        time=make_reservation().updated_at,
        user="novak",
        pc="PC01",
        action="update",
        target_id="res_1",
        changes={"end_date": ["2026-12-22", "2026-12-23"]},
    )
    assert _json_round_trip(entry) == entry


def test_project_and_state_configs_round_trip():
    projects = ProjectConfig(version=2, items=[Project("prj_x", "Projekt X", "#2563eb", active=False)])
    states = TestStateConfig(version=1, items=list(DEFAULT_TEST_STATES))
    assert _json_round_trip(projects) == projects
    assert _json_round_trip(states) == states
    purposes = PurposeConfig(version=1, items=list(DEFAULT_PURPOSES))
    people = PeopleConfig(version=1, items=[Person("os_novak", "Jan Novák", active=False)])
    assert _json_round_trip(purposes) == purposes
    assert _json_round_trip(people) == people


def test_missing_fields():
    test = make_test(processor="", order_number="Z-1", samples="", procedure="", data_folder="")
    assert missing_fields(test, TEST_REQUIRED) == []
    assert missing_fields(test, TEST_RECOMMENDED) == ["processor", "samples", "procedure", "data_folder"]
    assert missing_fields(make_test(project_id=""), TEST_REQUIRED) == ["project_id"]
    assert missing_fields(make_reservation(), RESERVATION_RECOMMENDED) == ["responsible"]
    assert missing_fields(make_reservation(purpose_id=""), RESERVATION_REQUIRED) == ["purpose_id"]
    assert set(TEST_REQUIRED + TEST_RECOMMENDED) <= TEST_FIELD_LABELS.keys()
    assert set(RESERVATION_REQUIRED + RESERVATION_RECOMMENDED) <= RESERVATION_FIELD_LABELS.keys()


def test_serialized_form():
    data = to_dict(make_reservation())
    assert data["start_date"] == "2026-12-14"
    assert data["status"] == "tentative"
    assert data["updated_at"] == "2026-12-10T18:15:00+01:00"


def test_defaults_and_unknown_keys():
    res = from_dict(
        Reservation,
        {
            "id": "res_1",
            "test_id": "test_1",
            "equipment_id": "eq_1",
            "start_date": "2026-12-01",
            "end_date": "2026-12-01",
            "future_field": 123,
        },
    )
    assert res.status is ReservationStatus.PLANNED
    assert res.purpose_id == "" and res.updated_at is None


def test_naive_datetime_is_taken_as_local():
    data = to_dict(make_reservation())
    data["updated_at"] = "2026-12-10T18:15:00"
    res = from_dict(Reservation, data)
    assert res.updated_at.tzinfo is not None
    assert res.updated_at.replace(tzinfo=None) == datetime(2026, 12, 10, 18, 15)


@pytest.mark.parametrize(
    ("change", "expected_path"),
    [
        (lambda d: d.pop("test_id"), "Reservation.test_id"),
        (lambda d: d.update(slots_used="2"), "Reservation.slots_used"),
        (lambda d: d.update(slots_used=True), "Reservation.slots_used"),
        (lambda d: d.update(status="hotovo"), "Reservation.status"),
        (lambda d: d.update(start_date="14.12.2026"), "Reservation.start_date"),
        (lambda d: d.update(end_date="2026-12-01"), "Reservation: end_date"),
        (lambda d: d.update(slots_used=0), "Reservation: slots_used"),
    ],
)
def test_invalid_input_reports_path(change, expected_path):
    data = to_dict(make_reservation())
    change(data)
    with pytest.raises(ModelError) as exc:
        from_dict(Reservation, data)
    assert str(exc.value).startswith(expected_path)


def test_invariants_in_code():
    with pytest.raises(ModelError):
        make_equipment(capacity=0)
    with pytest.raises(ModelError):
        make_reservation(start_date=date(2026, 12, 2), end_date=date(2026, 12, 1))
    with pytest.raises(ModelError):  # regrese: dialog „sirotka“ by spadl na Test(id="")
        make_reservation(test_id="")


def test_sample_data_generator(tmp_path):
    from make_sample_data import generate

    out = tmp_path / "devdata"
    generate(out, seed=1)
    cfg = from_dict(EquipmentConfig, json.loads((out / "config" / "equipment.json").read_text("utf-8")))
    projects = from_dict(ProjectConfig, json.loads((out / "config" / "projects.json").read_text("utf-8")))
    states = from_dict(TestStateConfig, json.loads((out / "config" / "test_states.json").read_text("utf-8")))
    purposes = from_dict(PurposeConfig, json.loads((out / "config" / "purposes.json").read_text("utf-8")))
    tests = {t.id: t for t in (from_dict(Test, json.loads(p.read_text("utf-8")))
                               for p in (out / "tests").glob("test_*.json"))}
    files = list((out / "reservations").glob("res_*.json"))
    assert cfg.items and projects.items and states.items and tests and len(files) > len(tests)
    assert {t.project_id for t in tests.values()} <= {p.id for p in projects.items}
    for path in files:
        res = from_dict(Reservation, json.loads(path.read_text("utf-8")))
        assert res.test_id in tests
        assert res.equipment_id in {eq.id for eq in cfg.items}
        assert res.purpose_id in {p.id for p in purposes.items}
        assert res.state_id in {s.id for s in states.items} | {""}
