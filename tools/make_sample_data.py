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
    Comment,
    Equipment,
    EquipmentConfig,
    DEFAULT_TEST_STATES,
    EquipmentStatus,
    Project,
    ProjectConfig,
    Reservation,
    ReservationStatus,
    TestStateConfig,
    new_reservation_id,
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
USERS = ["novak", "dvorak", "svoboda", "cerna"]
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


def generate(out: Path, seed: int = 42, count: int = 30) -> None:
    """Vytvoří ve složce `out` kompletní datovou strukturu s ukázkovými daty kolem dnešního dne."""
    if out.exists():
        if not (out / MARKER).exists():
            raise SystemExit(f"{out} existuje a nebyla vytvořena generátorem – nepřepisuji.")
        shutil.rmtree(out)
    rng = random.Random(seed)
    for sub in ("config", "reservations", "archive", "audit_logs"):
        (out / sub).mkdir(parents=True)
    (out / MARKER).write_text("vygenerováno tools/make_sample_data.py\n", encoding="utf-8")

    items = [Equipment(i, n, c, cap, st) for i, n, c, cap, st in EQUIPMENT]
    _write(out / "config" / "equipment.json", EquipmentConfig(version=1, items=items))
    projects = [Project(i, n, c) for i, n, c in PROJECTS]
    _write(out / "config" / "projects.json", ProjectConfig(version=1, items=projects))
    _write(out / "config" / "test_states.json", TestStateConfig(version=1, items=DEFAULT_TEST_STATES))

    today = date.today()
    for _ in range(count):
        eq = rng.choice([e for e in items if e.status is not EquipmentStatus.RETIRED])
        start = today + timedelta(days=rng.randint(-21, 35))
        end = start + timedelta(days=rng.randint(0, 14))
        status = _status_for(start, end, today, rng)
        owner = rng.choice(USERS)
        stamp = now_local()
        project = rng.choice(projects)
        complete = rng.random() < 0.6  # část testů bez doporučených polí → odznak „!“
        res = Reservation(
            id=new_reservation_id(),
            equipment_id=eq.id,
            title=f"{project.name} – {rng.choice(TESTS)}",
            project_id=project.id,
            start_date=start,
            end_date=end,
            version=1,
            slots_used=rng.randint(1, eq.capacity),
            status=status,
            state_id=rng.choice(DEFAULT_TEST_STATES).id if status in _ACTIVE else "",
            responsible=rng.choice(USERS),
            data_folder=f"\\\\server\\mereni\\{start.year}\\{project.name.replace(' ', '_')}",
            order_number=f"Z-{rng.randint(1000, 9999)}" if complete else "",
            samples=f"{rng.randint(1, 12)} ks" if complete else "",
            procedure=rng.choice(["IEC 60068-2-1", "IEC 60068-2-14", "ISO 9227", "interní PP-12"]) if complete else "",
            owner=owner,
            updated_at=stamp,
            updated_by=owner,
            comments=[Comment(owner, stamp, "Ukázkový komentář.")] if rng.random() < 0.4 else [],
        )
        _write(out / "reservations" / f"{res.id}.json", res)


_ACTIVE = {ReservationStatus.RUNNING, ReservationStatus.PAUSED}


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
    parser.add_argument("--count", type=int, default=30, help="počet rezervací")
    args = parser.parse_args()
    generate(args.out, args.seed, args.count)
    print(f"Ukázková data vygenerována do {args.out.resolve()}")


if __name__ == "__main__":
    main()
