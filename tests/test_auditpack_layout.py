"""Audit pack layout: register starts on page 1, headers repeat, per-cell colour, duplicates flagged,
declaration + signature line at the end."""
import io
from datetime import timedelta

from pypdf import PdfReader

from herdcall.auditpack import build_audit_pack
from herdcall.db import Treatment

from .conftest import NOW


def pages(Session):
    with Session() as s:
        pdf = build_audit_pack(s, 1, NOW)
    return [p.extract_text() for p in PdfReader(io.BytesIO(pdf)).pages]


def test_register_starts_on_page_one(Session):
    p = pages(Session)
    assert "INSPECTION-READY AUDIT PACK" in p[0]
    assert "1. Animal remedies register" in p[0]  # no near-blank cover page


def test_declaration_and_signature_line_at_end(Session):
    last = pages(Session)[-1]
    assert "Declaration" in last and "Signed (herd owner / keeper)" in last and "Date" in last


def test_no_section_heading_orphaned_at_page_foot(Session):
    for text in pages(Session):
        lines = [ln for ln in text.splitlines() if ln.strip()]
        tail = [ln for ln in lines if not ln.startswith("Page ")][-3:]
        assert not any(ln.strip().startswith(("2. Withdrawal", "3. Calf", "4. Revision", "5. To complete"))
                       for ln in tail), tail


def test_header_row_repeats_on_long_register(Session):
    with Session() as s:
        base = s.query(Treatment).first()
        for i in range(60):  # enough rows to spill onto more pages
            s.add(Treatment(event_id=base.event_id, herd_id=1, animal_id=base.animal_id, medicine_id=base.medicine_id,
                            product_name=base.product_name, licence=base.licence, quantity_ml=5 + i,
                            administered_at=base.administered_at - timedelta(days=i + 1), course_days=1,
                            last_dose_at=base.last_dose_at, meat_withdrawal_days=base.meat_withdrawal_days,
                            milk_withdrawal_hours=base.milk_withdrawal_hours, administered_by="Ram",
                            prescribing_vet="Dr. Hayes", meat_clear_on=base.meat_clear_on,
                            milk_status=base.milk_status, milk_clear_at=base.milk_clear_at, basis=base.basis, spc_url=base.spc_url,
                            supplier="x", evidence_of_acquisition="y"))
        s.commit()
    p = pages(Session)
    with_rows = [t for t in p if "ml" in t and "First given" in t]
    assert len(with_rows) >= 2  # the register header appears again on the continuation page


def test_possible_duplicates_flagged(Session):
    with Session() as s:
        base = s.query(Treatment).first()
        s.add(Treatment(event_id=base.event_id, herd_id=1, animal_id=base.animal_id, medicine_id=base.medicine_id,
                        product_name=base.product_name, licence=base.licence, quantity_ml=base.quantity_ml,
                        administered_at=base.administered_at + timedelta(minutes=1), course_days=1,
                        last_dose_at=base.last_dose_at, meat_withdrawal_days=base.meat_withdrawal_days,
                        milk_withdrawal_hours=base.milk_withdrawal_hours, administered_by="Ram",
                        prescribing_vet="Dr. Hayes", meat_clear_on=base.meat_clear_on, milk_status=base.milk_status,
                        milk_clear_at=base.milk_clear_at, basis=base.basis, spc_url=base.spc_url))
        s.commit()
    text = " ".join(pages(Session))
    assert text.count("dup?") >= 3  # both rows + the legend
    assert "possible duplicate (2 rows)" in text


def test_header_facts_never_overlap():
    from fpdf import FPDF

    from herdcall.auditpack import fact_layout
    pdf = FPDF(orientation="L", format="A4")
    pdf.add_page()
    pdf.set_font("Helvetica", "", 10)
    facts = [("Herd number", "R1550017"), ("Herd owner", "Ram"),
             ("Usual supplier", "Ballyhoura Vet Supplies (demo), Main St, Kilfinane, Co. Limerick"),
             ("Generated", "30 Dec 2026 18:20 Europe/Dublin"), ("Remedy records (current)", "4"),
             ("Animals on withdrawal today", "4"), ("Data", "DEMO HERD - sample records for illustration")]
    boxes = fact_layout(pdf, facts)
    assert len(boxes) == len(facts)
    for x, y, lab_w, val_w, k, v in boxes:
        assert pdf.get_string_width(k) <= lab_w  # label fits its slot
        assert pdf.get_string_width(v) <= val_w  # value fits its slot
        assert x + lab_w + val_w <= pdf.w - 12 + 0.01  # inside the page margin
    spans = [(round(y, 2), x, x + lab_w + val_w) for x, y, lab_w, val_w, _, _ in boxes]
    for i, a in enumerate(spans):
        for b in spans[i + 1:]:
            assert a[0] != b[0] or a[2] <= b[1] or b[2] <= a[1]  # same line: no horizontal overlap
