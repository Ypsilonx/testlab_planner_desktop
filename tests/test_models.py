"""Testy schématu a obecné serializace."""

from __future__ import annotations

import json
from datetime import date, datetime

import pytest

from factories import make_equipment, make_reservation
from lab_scheduler.models import (
    AuditEntry,
    EquipmentConfig,
    Reservation,
    ReservationStatus,
)
from lab_scheduler.serialization import ModelError, from_dict, to_dict


def _json_round_trip(obj):
    """Projde objekt celou cestou na disk a zpět (přes skutečný JSON text)."""
    return from_dict(type(obj), json.loads(json.dumps(to_dict(obj))))


def test_reservation_round_trip():
    res = make_reservation()
    assert _json_round_trip(res) == res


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
            "equipment_id": "eq_1",
            "title": "T",
            "start_date": "2026-12-01",
            "end_date": "2026-12-01",
            "future_field": 123,
        },
    )
    assert res.status is ReservationStatus.PLANNED
    assert res.comments == [] and res.updated_at is None


def test_naive_datetime_is_taken_as_local():
    data = to_dict(make_reservation())
    data["updated_at"] = "2026-12-10T18:15:00"
    res = from_dict(Reservation, data)
    assert res.updated_at.tzinfo is not None
    assert res.updated_at.replace(tzinfo=None) == datetime(2026, 12, 10, 18, 15)


@pytest.mark.parametrize(
    ("change", "expected_path"),
    [
        (lambda d: d.pop("title"), "Reservation.title"),
        (lambda d: d.update(slots_used="2"), "Reservation.slots_used"),
        (lambda d: d.update(slots_used=True), "Reservation.slots_used"),
        (lambda d: d.update(status="hotovo"), "Reservation.status"),
        (lambda d: d.update(start_date="14.12.2026"), "Reservation.start_date"),
        (lambda d: d["comments"][0].update(time=None), "Reservation.comments[0].time"),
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


def test_sample_data_generator(tmp_path):
    from make_sample_data import generate

    out = tmp_path / "devdata"
    generate(out, seed=1)
    cfg = from_dict(EquipmentConfig, json.loads((out / "config" / "equipment.json").read_text("utf-8")))
    files = list((out / "reservations").glob("res_*.json"))
    assert cfg.items and files
    for path in files:
        res = from_dict(Reservation, json.loads(path.read_text("utf-8")))
        assert res.equipment_id in {eq.id for eq in cfg.items}
