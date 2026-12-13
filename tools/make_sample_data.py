"""Generátor ukázkové datové složky pro vývoj a ruční zkoušení GUI.

Po změně schématu v `models.py` stačí data vygenerovat znovu (místo ručních úprav JSON).
Zapisuje přímo přes `json` – jde o lokální vývojovou složku, ne o sdílený disk; proto
odmítne zapisovat do složky, kterou sám nevytvořil (značka `.sample_data`).

Použití:  uv run python tools/make_sample_data.py [--out .devdata] [--seed 42]
"""

from __future__ import annotations

import argparse
import json
import random
import shutil
from datetime import date, timedelta
from pathlib import Path

from lab_scheduler.models import (
    DEFAULT_DOWNTIME_KINDS,
    DEFAULT_PURPOSES,
    DEFAULT_TEST_STATES,
    Comment,
    Downtime,
    DowntimeKindConfig,
    Equipment,
    EquipmentConfig,
    EquipmentStatus,
    PeopleConfig,
    Person,
    Project,
    ProjectConfig,
    PurposeConfig,
    Reservation,
    ReservationStatus,
    Test,
    TestStateConfig,
    TimeRange,
    new_downtime_id,
    new_reservation_id,
    new_test_id,
    now_local,
)
from lab_scheduler.serialization import to_dict

MARKER = ".sample_data"

# Ukázková zařízení: (id, název, kategorie, kapacita, stav) – upravte dle potřeby
EQUIPMENT = [
    ("eq_klima_01", "Klimakomora Vötsch #1", "Klima", 4, EquipmentStatus.ACTIVE),
    ("eq_klima_02", "Klimakomora Vötsch #2", "Klima", 4, EquipmentStatus.ACTIVE),
    ("eq_teplo_01", "Teplotní šok TS-1", "Klima", 2, EquipmentStatus.ACTIVE),
    ("eq_vib_01", "Vibrační stůl V1", "Mechanika", 1, EquipmentStatus.ACTIVE),
    ("eq_stav_01", "Zkušební stav A1", "Životnost", 1, EquipmentStatus.ACTIVE),
    ("eq_stav_02", "Zkušební stav A2", "Životnost", 1, EquipmentStatus.BROKEN),
    ("eq_stav_03", "Zkušební stav A3", "Životnost", 1, EquipmentStatus.MAINTENANCE),
    ("eq_solna_01", "Solná komora", "Koroze", 6, EquipmentStatus.ACTIVE),
]
# Hodinová zařízení (pohled Den): (id, název, kategorie, kapacita) – krátká měření rozvržená po hodinách
HOURLY_EQUIPMENT = [
    ("eq_mer_01", "Měřicí pracoviště M1", "Měření", 10),
    ("eq_mer_02", "Optický měřicí stůl", "Měření", 2),
]
MEASUREMENTS_PER_DAY = (3, 6)  # rozsah počtu měření na hodinové zařízení a den (včera až pozítří)
USERS = ["novak", "dvorak", "svoboda", "cerna"]  # přihlašovací jména (owner / updated_by)
# Ukázkové osoby: (id, jméno)
PEOPLE = [
    ("os_novak", "Jan Novák"),
    ("os_dvorak", "Petr Dvořák"),
    ("os_svoboda", "Eva Svobodová"),
    ("os_cerna", "Lucie Černá"),
    ("os_kral", "Martin Král"),
]
# Ukázkové projekty: (id, název, barva)
PROJECTS = [
    ("prj_x", "Projekt X", "#2563eb"),
    ("prj_y", "Projekt Y", "#7c3aed"),
    ("prj_b7", "Brzdy B7", "#0d9488"),
    ("prj_s2", "Sensor S2", "#ea580c"),
    ("prj_k1", "Kabeláž K1", "#db2777"),
    ("prj_p4", "Pouzdro P4", "#facc15"),  # záměrně světlá – ověření automatického kontrastu textu
]
TESTS = ["Cyklování -40/+85 °C", "Vlhké teplo", "Vibrace sinus", "Životnost 10k", "Solná mlha 96 h"]
MAIN_EQUIPMENT = ["eq_klima_01", "eq_klima_02", "eq_stav_01", "eq_stav_02", "eq_stav_03", "eq_solna_01", "eq_vib_01"]
MEASURE_EQUIPMENT = ["eq_vib_01", "eq_stav_01", "eq_teplo_01"]  # kde se měří před / po
CLIMATE_EQUIPMENT = ["eq_klima_01", "eq_klima_02", "eq_teplo_01"]


def generate(out: Path, seed: int = 42, count: int = 16) -> None:
    """Vytvoří ve složce `out` datovou strukturu s `count` ukázkovými testy kolem dnešního dne.

    Každý test má hlavní rezervaci a podle náhody měření před / po, klima a měření během.
    """
    if out.exists():
        if not (out / MARKER).exists():
            raise SystemExit(f"{out} existuje a nebyla vytvořena generátorem – nepřepisuji.")
        shutil.rmtree(out)
    rng = random.Random(seed)
    for sub in ("config", "tests", "reservations", "downtimes", "archive", "audit_logs"):
        (out / sub).mkdir(parents=True)
    (out / MARKER).write_text("vygenerováno tools/make_sample_data.py\n", encoding="utf-8")

    items = [Equipment(i, n, c, cap, st) for i, n, c, cap, st in EQUIPMENT]
    items += [Equipment(i, n, c, cap, hourly=True) for i, n, c, cap in HOURLY_EQUIPMENT]
    capacity = {e.id: e.capacity for e in items}
    _write(out / "config" / "equipment.json", EquipmentConfig(version=1, items=items))
    projects = [Project(i, n, c) for i, n, c in PROJECTS]
    _write(out / "config" / "projects.json", ProjectConfig(version=1, items=projects))
    _write(out / "config" / "test_states.json", TestStateConfig(version=1, items=DEFAULT_TEST_STATES))
    _write(out / "config" / "purposes.json", PurposeConfig(version=1, items=DEFAULT_PURPOSES))
    people = [Person(i, n) for i, n in PEOPLE]
    _write(out / "config" / "people.json", PeopleConfig(version=1, items=people))
    person_ids = [p.id for p in people]
    _write(out / "config" / "downtime_kinds.json", DowntimeKindConfig(version=1, items=DEFAULT_DOWNTIME_KINDS))

    today = date.today()
    _write_downtimes(out, today, [e.id for e in items if not e.hourly])
    test_ids: list[str] = []
    for _ in range(count):
        owner = rng.choice(USERS)
        stamp = now_local()
        project = rng.choice(projects)
        complete = rng.random() < 0.6  # část testů bez doporučených polí → odznak „!“
        test = Test(
            id=new_test_id(),
            title=f"{project.name} – {rng.choice(TESTS)}",
            version=1,
            project_id=project.id,
            requester=rng.choice(person_ids),
            processor=rng.choice(person_ids) if complete else "",
            order_number=f"Z-{rng.randint(1000, 9999)}" if complete else "",
            samples=f"{rng.randint(1, 12)} ks" if complete else "",
            procedure=rng.choice(["IEC 60068-2-1", "IEC 60068-2-14", "ISO 9227", "interní PP-12"]) if complete else "",
            data_folder=f"\\\\server\\mereni\\{today.year}\\{project.name.replace(' ', '_')}",
            owner=owner,
            updated_at=stamp,
            updated_by=owner,
            comments=[Comment(owner, stamp, "Ukázkový komentář.")] if rng.random() < 0.4 else [],
        )
        _write(out / "tests" / f"{test.id}.json", test)
        test_ids.append(test.id)

        def book(purpose: str, equipment_id: str, start: date, end: date) -> None:
            status = _status_for(start, end, today, rng)
            res = Reservation(
                id=new_reservation_id(),
                test_id=test.id,
                equipment_id=equipment_id,
                start_date=start,
                end_date=end,
                version=1,
                purpose_id=purpose,
                slots_used=rng.randint(1, capacity[equipment_id]),
                status=status,
                state_id=rng.choice(DEFAULT_TEST_STATES).id if status in _ACTIVE else "",
                responsible=rng.choice(person_ids) if rng.random() < 0.8 else "",
                owner=owner,
                updated_at=stamp,
                updated_by=owner,
            )
            _write(out / "reservations" / f"{res.id}.json", res)

        start = today + timedelta(days=rng.randint(-21, 30))
        end = start + timedelta(days=rng.randint(4, 21))
        book("pu_hlavni", rng.choice(MAIN_EQUIPMENT), start, end)
        if rng.random() < 0.6:
            day = start - timedelta(days=rng.randint(1, 3))
            book("pu_pred", rng.choice(MEASURE_EQUIPMENT), day, day + timedelta(days=rng.randint(0, 1)))
        if rng.random() < 0.6:
            day = end + timedelta(days=rng.randint(1, 3))
            book("pu_po", rng.choice(MEASURE_EQUIPMENT), day, day + timedelta(days=rng.randint(0, 1)))
        if rng.random() < 0.3:
            day = start + timedelta(days=(end - start).days // 2)
            book("pu_behem", rng.choice(MEASURE_EQUIPMENT), day, day)
        if rng.random() < 0.35:
            day = start + timedelta(days=rng.randint(1, 3))
            book("pu_klima", rng.choice(CLIMATE_EQUIPMENT), day, day + timedelta(days=rng.randint(2, 5)))
    _write_measurements(out, today, test_ids, person_ids, rng)


def _write_measurements(out: Path, today: date, test_ids: list[str], person_ids: list[str],
                        rng: random.Random) -> None:
    """Jednodenní měření na hodinových zařízeních (včera až pozítří); zhruba dvě třetiny s přiděleným časem."""
    stamp = now_local()
    for equipment_id, _name, _category, capacity in HOURLY_EQUIPMENT:
        for offset in range(-1, 3):
            day = today + timedelta(days=offset)
            for _ in range(rng.randint(*MEASUREMENTS_PER_DAY)):
                times = {}
                if rng.random() < 0.67:
                    start = rng.randint(6 * 4, 15 * 4) * 15  # 6:00–15:00 po čtvrthodinách
                    times[day] = TimeRange(start, start + rng.choice([30, 45, 60, 90, 120]))
                owner = rng.choice(USERS)
                res = Reservation(
                    id=new_reservation_id(),
                    test_id=rng.choice(test_ids),
                    equipment_id=equipment_id,
                    start_date=day,
                    end_date=day,
                    version=1,
                    purpose_id=rng.choice(["pu_pred", "pu_behem", "pu_po"]),
                    slots_used=rng.randint(1, min(2, capacity)),
                    status=_status_for(day, day, today, rng),
                    responsible=rng.choice(person_ids),
                    day_times=times,
                    owner=owner,
                    updated_at=stamp,
                    updated_by=owner,
                )
                _write(out / "reservations" / f"{res.id}.json", res)


_ACTIVE = {ReservationStatus.RUNNING, ReservationStatus.PAUSED}


def _write_downtimes(out: Path, today: date, equipment_ids: list[str]) -> None:
    """Ukázkové nedostupnosti: vánoční dovolená celé zkušebny, kalibrace komory, servis vibračního stolu."""
    christmas = date(today.year, 12, 23) if today.month == 12 else today + timedelta(days=30)
    samples = [
        (equipment_ids, christmas, christmas + timedelta(days=9), "dk_dovolena", "Celozávodní dovolená"),
        (["eq_klima_02"], today + timedelta(days=3), today + timedelta(days=5), "dk_kalibrace", "Kalibrace čidel"),
        (["eq_vib_01", "eq_stav_01"], today - timedelta(days=2), today + timedelta(days=1), "dk_servis", ""),
    ]
    stamp = now_local()
    for ids, start, end, kind, note in samples:
        dt = Downtime(new_downtime_id(), list(ids), start, end, kind, note, version=1, owner="novak",
                      updated_at=stamp, updated_by="novak")
        _write(out / "downtimes" / f"{dt.id}.json", dt)


def _status_for(start: date, end: date, today: date, rng: random.Random) -> ReservationStatus:
    """Zvolí věrohodný stav podle toho, zda je test v minulosti, běží, nebo je v budoucnu."""
    if end < today:
        return rng.choice([ReservationStatus.DONE] * 4 + [ReservationStatus.CANCELLED])
    if start <= today:
        return rng.choice([ReservationStatus.RUNNING] * 3 + [ReservationStatus.PAUSED])
    return rng.choice([ReservationStatus.PLANNED, ReservationStatus.TENTATIVE])


def _write(path: Path, obj: object) -> None:
    """Uloží dataclass jako čitelný JSON (UTF-8, odsazení 2)."""
    path.write_text(json.dumps(to_dict(obj), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> None:
    """Vstupní bod CLI."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=Path(".devdata"), help="cílová složka (výchozí .devdata)")
    parser.add_argument("--seed", type=int, default=42, help="seed náhodného generátoru")
    parser.add_argument("--count", type=int, default=16, help="počet testů (každý má 1–5 rezervací)")
    args = parser.parse_args()
    generate(args.out, args.seed, args.count)
    print(f"Ukázková data vygenerována do {args.out.resolve()}")


if __name__ == "__main__":
    main()
