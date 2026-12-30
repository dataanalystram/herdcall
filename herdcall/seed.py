"""Synthetic demo herd: a Limerick dairy + suckler farm, 41 animals.

Everything here is invented and marked demo. No real herd's AIM data is used.
"""

from __future__ import annotations

import random
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from .db import Animal, Base, Call, Event, Herd, ScheduledCall, Sms, Treatment, Turn
from .rules import TZ, compute_withdrawal, medicines, unit_for

HERD_NO = "R1550017"  # invented
DAIRY_NOS = [41, 42, 43, 44, 45, 46, 47, 48, 49, 50, 51, 52, 53, 54, 55, 56]
SUCKLER = [(31, "Limousin x"), (32, "Limousin x"), (33, "Angus x"), (34, "Simmental x"), (35, "Charolais x"),
           (36, "Limousin x"), (37, "Hereford x"), (38, "Angus x")]
HEIFERS = [(61, "Friesian"), (62, "Friesian"), (63, "Limousin x"), (64, "Angus x")]
NAMES = {44: "Daisy", 52: "Bridie", 33: "Nell", 47: "Molly"}
CALVINGS = [(41, 26, "M", "Angus"), (43, 22, "F", "Friesian"), (45, 18, "F", "Angus"),
            (46, 15, "M", "Hereford"), (31, 13, "M", "Limousin"), (32, 11, "F", "Limousin"),
            (48, 9, "F", "Friesian"), (34, 7, "M", "Charolais"), (49, 5, "M", "Angus"),
            (35, 3, "F", "Charolais"), (50, 2, "F", "Friesian"), (36, 1, "M", "Limousin")]
HISTORY = [(47, "synulox_lc", 3, 2, 18), (33, "betamox_la", 10, 15, 8), (44, "pen_strep", 12, 1, 19),
           (36, "closamectin_pour_on", 25, 20, 11)]


def _tag(n: int, rnd: random.Random) -> str:
    return f"IE 155001{rnd.randint(0, 9)} {n:04d}"


def reset_demo(s: Session, today: date | None = None) -> int:
    """Wipe everything and rebuild the demo herd. Returns the herd id."""
    for table in reversed(Base.metadata.sorted_tables):
        s.execute(table.delete())
    s.commit()
    return seed_herd(s, today)


def delete_herd(s: Session, herd_id: int) -> None:
    """Remove one herd and everything that hangs off it (its calls, turns, texts, records, animals)."""
    call_ids = select(Call.id).where(Call.herd_id == herd_id)
    s.execute(delete(Turn).where(Turn.call_id.in_(call_ids)))
    s.execute(delete(Sms).where(Sms.herd_id == herd_id))
    s.execute(delete(Sms).where(Sms.call_id.in_(call_ids)))
    s.execute(delete(Treatment).where(Treatment.herd_id == herd_id))
    s.execute(update(Event).where(Event.herd_id == herd_id).values(supersedes_id=None))
    s.execute(delete(Event).where(Event.herd_id == herd_id))
    s.execute(delete(ScheduledCall).where(ScheduledCall.herd_id == herd_id))
    s.execute(delete(Call).where(Call.herd_id == herd_id))
    s.execute(update(Animal).where(Animal.herd_id == herd_id).values(dam_id=None))
    s.execute(delete(Animal).where(Animal.herd_id == herd_id))
    s.execute(delete(Herd).where(Herd.id == herd_id))
    s.commit()


def seed_herd(s: Session, today: date | None = None, session_key: str | None = None) -> int:
    """Add one demo herd (the phone line's, or a visitor's own copy) without touching other herds."""
    today = today or datetime.now(TZ).date()
    rnd = random.Random(52)
    herd = Herd(name="Ballyhoura View Farm (demo)", herd_no=HERD_NO, owner_name="Ram",
                phone="+353000000000", county="Limerick", vet_name="Dr. Hayes", vet_phone="+353000000001",
                supplier="Ballyhoura Vet Supplies (demo), Main St, Kilfinane, Co. Limerick",
                brief_hour=7, demo=True, session_key=session_key,
                last_seen=datetime.now(timezone.utc) if session_key else None)
    s.add(herd)
    s.flush()
    cows: dict[int, Animal] = {}
    for n in DAIRY_NOS:
        a = Animal(herd_id=herd.id, tag=_tag(n, rnd), mgmt_no=n, name=NAMES.get(n), sex="F",
                   breed=rnd.choice(["Friesian", "Friesian", "Holstein", "Jersey x"]), category="cow",
                   dob=today - timedelta(days=rnd.randint(3 * 365, 8 * 365)),
                   lactating=n not in (53, 55), dairy=True)
        cows[n] = a
        s.add(a)
    for n, breed in SUCKLER:
        a = Animal(herd_id=herd.id, tag=_tag(n, rnd), mgmt_no=n, name=NAMES.get(n), sex="F", breed=breed,
                   category="cow", dob=today - timedelta(days=rnd.randint(4 * 365, 9 * 365)), dairy=False)
        cows[n] = a
        s.add(a)
    for n, breed in HEIFERS:
        s.add(Animal(herd_id=herd.id, tag=_tag(n, rnd), mgmt_no=n, sex="F", breed=breed, category="heifer",
                     dob=today - timedelta(days=rnd.randint(400, 640)), dairy=breed == "Friesian"))
    s.add(Animal(herd_id=herd.id, tag=_tag(90, rnd), mgmt_no=90, name="Duke", sex="M", breed="Angus",
                 category="bull", dob=today - timedelta(days=4 * 365)))
    s.flush()
    for dam_no, age, sex, sire in CALVINGS:
        dam = cows[dam_no]
        dob = today - timedelta(days=age)
        calf = Animal(herd_id=herd.id, sex=sex, breed=f"{sire} x", category="calf", dob=dob, dam_id=dam.id,
                      tagged_on=dob + timedelta(days=3) if age >= 9 else None,
                      registered_on=dob + timedelta(days=6) if age >= 13 else None)
        if calf.tagged_on:
            calf.tag = _tag(100 + dam_no, rnd)
        s.add(calf)
        s.flush()
        s.add(Event(herd_id=herd.id, kind="calving", animal_id=dam.id, confirmed_via="seed",
                    occurred_at=datetime.combine(dob, datetime.min.time(), tzinfo=TZ).replace(hour=6),
                    data={"dam": dam_no, "calf_id": calf.id, "calf_sex": sex, "sire_breed": sire,
                          "calving_ease": "unassisted", "seeded": True}))
    for n, med_id, qty, days_ago, hour in HISTORY:
        med = medicines()[med_id]
        at = datetime.combine(today - timedelta(days=days_ago), datetime.min.time(), tzinfo=TZ).replace(hour=hour)
        w = compute_withdrawal(med, at)
        ev = Event(herd_id=herd.id, kind="treatment", animal_id=cows[n].id, occurred_at=at,
                   confirmed_via="seed",
                   data={"animal": n, "product": med.name, "medicine_id": med.id, "quantity_ml": float(qty),
                         "administered_by": "Ram", "vet": "Dr. Hayes", "course_days": 1,
                         "meat_withdrawal_days": med.meat_days, "meat_clear_on": w.meat_clear_on.isoformat(),
                         "milk_status": w.milk_status, "milk_withdrawal_hours": med.milk_hours,
                         "milk_clear_at": w.milk_clear_at.isoformat() if w.milk_clear_at else None,
                         "seeded": True})
        s.add(ev)
        s.flush()
        s.add(Treatment(event_id=ev.id, herd_id=herd.id, animal_id=cows[n].id, medicine_id=med.id,
                        product_name=med.name, licence=med.licence, quantity_ml=float(qty), unit=unit_for(med),
                        administered_at=at,
                        course_days=1, last_dose_at=w.last_dose_at, prescribing_vet_contact="+353000000001",
                        supplier=herd.supplier, evidence_of_acquisition=f"Invoice D-{1000 + n} (demo)",
                        meat_withdrawal_days=med.meat_days, milk_withdrawal_hours=med.milk_hours,
                        administered_by="Ram", prescribing_vet="Dr. Hayes", meat_clear_on=w.meat_clear_on,
                        milk_status=w.milk_status, milk_clear_at=w.milk_clear_at, basis=w.basis,
                        spc_url=med.spc_url))
    s.commit()
    return herd.id
