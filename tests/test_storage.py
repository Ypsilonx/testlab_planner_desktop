"""Testy doménového úložiště – dva „klienti“ (různí uživatelé/PC) nad stejnou dočasnou složkou."""

from __future__ import annotations

import dataclasses
import threading
from datetime import date

import pytest

from factories import make_downtime, make_equipment, make_reservation, make_test
from lab_scheduler.models import Comment, EquipmentConfig, Project, ProjectConfig, ReservationStatus, now_local
from lab_scheduler.storage import ConflictError, NotFoundError, Storage


@pytest.fixture
def clients(tmp_path):
    """Dva klienti nad stejnou datovou složkou."""
    novak = Storage(tmp_path, "novak", "PC1")
    dvorak = Storage(tmp_path, "dvorak", "PC2")
    novak.ensure_layout()
    return novak, dvorak


def _add_comment(user: str, text: str):
    """Vrátí mutaci pro `update("test", …)`, která přidá komentář."""
    return lambda test: test.comments.append(Comment(user, now_local(), text))


def test_create_and_load(clients):
    novak, dvorak = clients
    saved = novak.create_reservation(make_reservation(owner="", version=0))
    assert saved.version == 1 and saved.owner == "novak" and saved.updated_by == "novak"
    assert dvorak.load_reservation(saved.id) == saved


def test_second_writer_gets_conflict(clients):
    novak, dvorak = clients
    res = novak.create_reservation(make_reservation())
    mine = novak.load_reservation(res.id)
    theirs = dvorak.load_reservation(res.id)

    dvorak.save_reservation(dataclasses.replace(theirs, end_date=date(2026, 12, 23)))
    with pytest.raises(ConflictError) as exc:
        novak.save_reservation(dataclasses.replace(mine, slots_used=3))
    assert exc.value.current.end_date == date(2026, 12, 23)
    assert exc.value.current.updated_by == "dvorak"


def test_unchanged_save_does_not_bump_version(clients):
    novak, _ = clients
    res = novak.create_reservation(make_reservation())
    assert novak.save_reservation(res).version == 1


def test_comments_from_both_users_survive(clients):
    novak, dvorak = clients
    test = novak.create("test", make_test(comments=[]))
    stale = dvorak.load("test", test.id)
    novak.update("test", test.id, _add_comment("novak", "A"))
    # dvorak má zastaralou kopii, ale update pracuje nad čerstvým stavem
    assert stale.version == 1
    dvorak.update("test", test.id, _add_comment("dvorak", "B"))
    assert [c.text for c in novak.load("test", test.id).comments] == ["A", "B"]


def test_test_conflict_and_reservations_are_independent(clients):
    """Souběžná změna testu (společné údaje) a jeho rezervace se navzájem neblokují."""
    novak, dvorak = clients
    test = novak.create("test", make_test())
    res = novak.create_reservation(make_reservation(test_id=test.id))
    dvorak.save("test", dataclasses.replace(test, samples="5 ks"))
    novak.save_reservation(dataclasses.replace(res, end_date=date(2026, 12, 30)))  # jiný soubor → bez konfliktu
    with pytest.raises(ConflictError) as exc:
        novak.save("test", dataclasses.replace(test, title="jiný název"))
    assert exc.value.current.samples == "5 ks"


def test_concurrent_updates_lose_nothing(clients):
    """2 vlákna × 50 komentářů přes update → 100 komentářů, verze 101."""
    novak, dvorak = clients
    res = novak.create("test", make_test(comments=[]))
    errors: list[BaseException] = []

    def worker(storage: Storage):
        try:
            for i in range(50):
                storage.update("test", res.id, _add_comment(storage.user, str(i)), retries=50)
        except BaseException as exc:  # noqa: BLE001 – předat chybu hlavnímu vláknu
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(c,)) for c in clients]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert not errors, errors
    final = novak.load("test", res.id)
    assert len(final.comments) == 100
    assert final.version == 101


def test_load_all_skips_broken_file(clients):
    novak, _ = clients
    novak.create_reservation(make_reservation())
    (novak.reservations_dir / "res_broken.json").write_text("{nedopsáno", encoding="utf-8")
    reservations, errors = novak.load_all_reservations()
    assert list(reservations) == ["res_test000001"]
    assert len(errors) == 1 and errors[0].startswith("res_broken.json")


def test_archive_moves_only_finished_old(clients):
    novak, dvorak = clients
    old_done = novak.create_reservation(
        make_reservation(id="res_old", status=ReservationStatus.DONE, end_date=date(2026, 11, 1),
                         start_date=date(2026, 10, 20))
    )
    novak.create_reservation(
        make_reservation(id="res_recent", status=ReservationStatus.DONE, end_date=date(2026, 12, 5),
                         start_date=date(2026, 12, 1))
    )
    novak.create_reservation(make_reservation(id="res_running", status=ReservationStatus.RUNNING))

    assert novak.archive_finished(today=date(2026, 12, 11)) == ["res_old"]
    assert dvorak.archive_finished(today=date(2026, 12, 11)) == []  # druhý klient nic nezdvojí
    assert (novak.archive_dir / "2026" / "res_old.json").exists()
    with pytest.raises(NotFoundError):
        dvorak.save_reservation(dataclasses.replace(old_done, note="pozdě"))


def test_archive_test_without_active_reservations(clients):
    novak, _ = clients
    old = novak.create("test", make_test(id="test_old"))
    novak.create("test", make_test(id="test_busy"))
    novak.create_reservation(make_reservation(test_id="test_busy", status=ReservationStatus.RUNNING))
    late = date(2027, 6, 1)  # dávno po poslední změně testů
    assert novak.archive_finished(today=late) == ["test_old"]
    assert (novak.archive_dir / str(old.updated_at.year) / "test_old.json").exists()
    assert novak.archive_finished(today=old.updated_at.date()) == []  # čerstvý test bez rezervací zůstává


def test_archive_keeps_tests_when_a_reservation_is_unreadable(clients):
    """Poškozená rezervace může odkazovat na kterýkoli test → testy se tentokrát nearchivují."""
    novak, _ = clients
    novak.create("test", make_test(id="test_old"))
    (novak.reservations_dir / "res_broken.json").write_text("{nedočteno", encoding="utf-8")
    assert novak.archive_finished(today=date(2027, 6, 1)) == []
    assert novak.load("test", "test_old").id == "test_old"


def test_downtime_roundtrip_and_archive(clients):
    novak, dvorak = clients
    saved = novak.create("downtime", make_downtime(owner="", version=0))
    assert dvorak.load("downtime", saved.id) == saved and saved.equipment_ids == ["eq_klima_01", "eq_vib_01"]
    dvorak.save("downtime", dataclasses.replace(saved, cancelled=True))
    snap = novak.load_snapshot()
    assert snap.downtimes[saved.id].cancelled and snap.errors == []
    assert [k.name for k in snap.downtime_kinds.items] == ["Dovolená", "Kalibrace", "Servis"]

    novak.create("downtime", make_downtime(id="dt_future", start_date=date(2027, 6, 1), end_date=date(2027, 6, 5)))
    assert novak.archive_finished(today=date(2027, 2, 1)) == [saved.id]
    assert (novak.archive_dir / "2027" / f"{saved.id}.json").exists()

    # statistiky čtou archiv po letech; chybějící rok nevadí, aktivní záznamy se nepletou
    (novak.archive_dir / "2027" / "dt_broken.json").write_text("{", encoding="utf-8")
    archived, errors = dvorak.load_archived("downtime", [2026, 2027])
    assert list(archived) == [saved.id] and archived[saved.id].cancelled
    assert len(errors) == 1 and errors[0].startswith("archive/2027/dt_broken.json")
    assert dvorak.load_archived("reservation", [2027]) == ({}, [])


def test_config_versioning(clients):
    novak, dvorak = clients
    saved = novak.save_config("equipment", EquipmentConfig(version=0, items=[make_equipment()]))
    assert saved.version == 1
    with pytest.raises(ConflictError):
        dvorak.save_config("equipment", EquipmentConfig(version=0, items=[]))
    dvorak.save_config("equipment", dataclasses.replace(saved, items=[make_equipment(capacity=6)]))
    assert novak.load_config("equipment").items[0].capacity == 6


def test_config_defaults_and_order_change(clients):
    novak, _ = clients
    states = novak.load_config("test_states")
    assert states.version == 0 and [s.name for s in states.items][:2] == ["Příprava", "Měření"]
    saved = novak.save_config("test_states", states)  # uloží výchozí seznam na disk
    assert saved.version == 1

    reordered = dataclasses.replace(saved, items=list(reversed(saved.items)))
    novak.save_config("test_states", reordered)
    month = now_local()
    last = novak.audit.read_month(month.year, month.month)[-1]
    assert last.target_id == "config:test_states" and "_order" in last.changes


def test_snapshot(clients):
    novak, _ = clients
    novak.save_config("projects", ProjectConfig(version=0, items=[Project("prj_x", "Projekt X", "#2563eb")]))
    novak.create("test", make_test())
    novak.create_reservation(make_reservation())
    snap = novak.load_snapshot()
    assert snap.projects.items[0].name == "Projekt X"
    assert list(snap.tests) == ["test_000000000001"]
    assert list(snap.reservations) == ["res_test000001"] and snap.errors == []
    assert snap.purposes.items[0].name == "Hlavní test" and snap.people.items == []
    assert snap.equipment.version == 0  # zatím neuloženo


def test_audit_log_contains_both_users(clients):
    novak, dvorak = clients
    test = novak.create("test", make_test())
    res = novak.create_reservation(make_reservation())
    dvorak.save_reservation(dataclasses.replace(res, slots_used=3))
    dvorak.update("test", test.id, _add_comment("dvorak", "hotovo"))

    month = now_local()
    entries = novak.audit.read_month(month.year, month.month)
    assert [(e.user, e.action) for e in entries] == [
        ("novak", "create"),
        ("novak", "create"),
        ("dvorak", "update"),
        ("dvorak", "update"),
    ]
    assert entries[2].changes == {"slots_used": [2, 3]}
    assert entries[3].changes["comments"][0] is None  # jen nově přidaný komentář
    assert len(entries[3].changes["comments"][1]) == 1
    assert {p.name for p in novak.audit.directory.iterdir()} == {
        f"{month:%Y-%m}_novak_PC1.jsonl",
        f"{month:%Y-%m}_dvorak_PC2.jsonl",
    }
