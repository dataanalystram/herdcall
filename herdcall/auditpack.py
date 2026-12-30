"""Inspection-ready audit pack (PDF) built from the records a call wrote.

Laid out for the questions a Bord Bia SDAS auditor or a DAFM inspector asks:
1. the animal remedies register with every EU 2019/6 Art 108 field (current revision of each record),
2. the withdrawal calendar (what is still on withdrawal and when the label period ends),
3. calf tagging / registration timeliness against S.I. No. 254/2023,
4. the revision trail (nothing overwritten: voided revisions are listed, linked to their replacement),
5. what is still to complete (supplier, evidence of acquisition), and the sources used.

HerdCall does not file to AIM or ICBF and says so on the cover. All times are Europe/Dublin.
"""

from __future__ import annotations

from datetime import date, datetime

from fpdf import FPDF
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import __version__
from .db import Animal, Event, Herd, Treatment
from .rules import TZ, calf_deadlines, quantity_text

INK = (30, 38, 32)
INK2 = (74, 84, 72)
GRASS = (47, 93, 52)
RUST = (156, 59, 34)
HAY = (138, 90, 18)
LINE = (207, 198, 176)
PAPER2 = (233, 227, 211)

SOURCES = [
    ("Regulation (EU) 2019/6, Article 108 (record keeping by owners of food-producing animals)",
     "https://eur-lex.europa.eu/eli/reg/2019/6/oj"),
    ("S.I. No. 254/2023 EU (Animal Identification and Tracing) Regulations 2023",
     "https://www.irishstatutebook.ie/eli/2023/si/254/made/en/print"),
    ("Commission Implementing Regulation (EU) 2021/520, Articles 3 and 13",
     "https://eur-lex.europa.eu/legal-content/EN/TXT/HTML/?uri=CELEX:32021R0520"),
    ("DAFM: veterinary medicines storage, record keeping and disposal",
     "https://www.gov.ie/en/department-of-agriculture-food-and-the-marine/publications/"
     "veterinary-medicines-storage-record-keeping-disposal/"),
    ("Bord Bia: helping you prepare for your audit (record the END date of withdrawal)",
     "https://www.bordbia.ie/farmers-growers/prices-markets/agri-market-insights/"
     "helping-you-prepare-for-your-bord-bia-audit"),
    ("HPRA: use of antibiotics in dairy cows (milk tests may be stricter than the label)",
     "https://www.hpra.ie/regulation/veterinary-medicines/care-in-use-of-veterinary-medicines/"
     "use-of-antibiotics-in-dairy-cows"),
]

_MAP = str.maketrans({"\u2014": "-", "\u2013": "-", "\u2019": "'", "\u2018": "'", "\u201c": '"', "\u201d": '"',
                      "\u2264": "<=", "\u2265": ">=", "\u00b7": "-", "\u2026": "...", "\u2192": "->"})


def _t(value: object) -> str:
    """Core PDF fonts are Latin-1: map typographic characters, drop anything else."""
    s = "" if value is None else str(value)
    return s.translate(_MAP).encode("latin-1", "replace").decode("latin-1")


def _local(dt: datetime | None) -> str:
    if dt is None:
        return "-"
    return dt.astimezone(TZ).strftime("%d %b %Y %H:%M")


def _d(d: date | None) -> str:
    return d.strftime("%d %b %Y") if d else "-"


def _label(a: Animal | None) -> str:
    if a is None:
        return "?"
    head = str(a.mgmt_no) if a.mgmt_no is not None else "calf"
    return f"{head} ({a.tag})" if a.tag else head


class _Pack(FPDF):
    def __init__(self, herd: Herd, generated: datetime):
        super().__init__(orientation="L", unit="mm", format="A4")
        self.herd = herd
        self.generated = generated
        self.set_auto_page_break(True, margin=14)
        self.set_margins(12, 12, 12)
        self.set_title(_t(f"HerdCall audit pack - {herd.name}"))
        self.set_author("HerdCall")
        self.set_creator(f"HerdCall {__version__}")

    def header(self):
        if self.page_no() == 1:
            return
        self.set_font("Helvetica", "", 8)
        self.set_text_color(*INK2)
        self.cell(0, 5, _t(f"{self.herd.name} - herd {self.herd.herd_no} - audit pack generated "
                           f"{_local(self.generated)} (Europe/Dublin)"), new_x="LMARGIN", new_y="NEXT")
        self.set_draw_color(*LINE)
        self.line(12, self.get_y(), self.w - 12, self.get_y())
        self.ln(3)

    def footer(self):
        self.set_y(-10)
        self.set_font("Helvetica", "", 8)
        self.set_text_color(*INK2)
        self.cell(0, 5, _t(f"Page {self.page_no()}/{{nb}} - HerdCall does not file to AIM/ICBF. "
                           "Records written by phone and confirmed by the caller before saving."), align="C")

    def h2(self, text: str, sub: str = ""):
        self.need(34)  # heading + description + table header + at least two rows
        self.ln(2)
        self.set_font("Helvetica", "B", 13)
        self.set_text_color(*INK)
        self.cell(0, 7, _t(text), new_x="LMARGIN", new_y="NEXT")
        if sub:
            self.set_font("Helvetica", "", 8.5)
            self.set_text_color(*INK2)
            self.multi_cell(0, 4.2, _t(sub), new_x="LMARGIN", new_y="NEXT")
        self.ln(1.5)

    def need(self, mm: float) -> None:
        """Start a new page unless ``mm`` of space is left (keeps a heading with its table's first rows)."""
        if self.get_y() + mm > self.h - 14:
            self.add_page()

    def table(self, cols: list[tuple[str, float]], rows: list[list[str]],
              tones: list[dict[int, tuple]] | None = None):
        """Per-cell tones only (a whole row in red is hard to read); the header row repeats on every page."""
        usable = self.w - 24
        total = sum(w for _, w in cols)
        widths = [usable * w / total for _, w in cols]
        self.set_fill_color(*PAPER2)
        self.set_text_color(*INK)
        self.set_draw_color(*LINE)
        with self.table_ctx(widths, [h for h, _ in cols]) as t:
            t.header()
            self.set_font("Helvetica", "", 7.5)
            for i, r in enumerate(rows):
                t.row(r, tones=(tones[i] if tones else None))
        self.ln(2)

    def table_ctx(self, widths: list[float], headers: list[str]):
        return _Table(self, widths, headers)


class _Table:
    def __init__(self, pdf: _Pack, widths: list[float], headers: list[str]):
        self.pdf, self.widths, self.headers = pdf, widths, headers

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def header(self) -> None:
        self.pdf.set_font("Helvetica", "B", 7.5)
        self.row(self.headers, header=True)
        self.pdf.set_font("Helvetica", "", 7.5)

    def row(self, cells: list[str], header: bool = False, tones: dict[int, tuple] | None = None):
        pdf = self.pdf
        line_h = 3.8
        texts = [_t(c) for c in cells]
        heights = []
        for w, txt in zip(self.widths, texts, strict=True):
            lines = pdf.multi_cell(w - 1.6, line_h, txt, dry_run=True, output="LINES", align="L")
            heights.append(max(1, len(lines)) * line_h + 1.6)
        h = max(heights)
        if pdf.get_y() + h > pdf.h - 14:
            pdf.add_page()
            if not header:
                self.header()  # repeat the column names on the new page
        x0, y0 = pdf.get_x(), pdf.get_y()
        for i, (w, txt) in enumerate(zip(self.widths, texts, strict=True)):
            x = pdf.get_x()
            pdf.rect(x, y0, w, h, style="DF" if header else "D")
            tone = (tones or {}).get(i)
            pdf.set_text_color(*(tone or INK))
            if tone and not header:
                pdf.set_font("Helvetica", "B", 7.5)
            pdf.set_xy(x + 0.8, y0 + 0.8)
            pdf.multi_cell(w - 1.6, line_h, txt, align="L")
            if tone and not header:
                pdf.set_font("Helvetica", "", 7.5)
            pdf.set_xy(x + w, y0)
        pdf.set_xy(x0, y0 + h)
        pdf.set_text_color(*INK)


def _milk_cell(t: Treatment) -> str:
    if t.milk_status == "not_authorised":
        return "not authorised for lactating cows"
    if t.milk_status == "zero":
        return "0 h (zero)"
    if t.milk_status == "check_label":
        return "CHECK LABEL"
    if t.milk_status == "dry_cow" and t.milk_clear_at:
        return f"96 h after calving; not before {_local(t.milk_clear_at)}"
    if t.milk_clear_at:
        return f"{_local(t.milk_clear_at)} ({t.milk_withdrawal_hours} h)"
    return t.milk_status


def build_audit_pack(s: Session, herd_id: int, now: datetime) -> bytes:
    herd = s.get(Herd, herd_id)
    if herd is None:
        raise ValueError("no herd")
    today = now.astimezone(TZ).date()
    animals = {a.id: a for a in s.scalars(select(Animal).where(Animal.herd_id == herd_id)).all()}
    treatments = s.scalars(select(Treatment).where(Treatment.herd_id == herd_id)
                           .order_by(Treatment.administered_at.desc(), Treatment.id.desc())).all()
    events = {e.id: e for e in s.scalars(select(Event).where(Event.herd_id == herd_id)).all()}

    pdf = _Pack(herd, now)
    pdf.alias_nb_pages()
    pdf.add_page()

    # ---- cover
    pdf.set_font("Helvetica", "", 9)
    pdf.set_text_color(*INK2)
    pdf.cell(0, 5, "HERDCALL - INSPECTION-READY AUDIT PACK", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "B", 24)
    pdf.set_text_color(*INK)
    pdf.cell(0, 12, _t(herd.name), new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 11)
    current = [t for t in treatments if not t.voided]
    on_wd = [t for t in current if t.meat_clear_on is None or t.meat_clear_on > today or
             (t.milk_status in ("withdrawal", "dry_cow") and t.milk_clear_at and t.milk_clear_at > now)]
    calves = [a for a in animals.values() if a.category == "calf" and a.status == "active"]
    facts = [
        ("Herd number", herd.herd_no), ("Herd owner", herd.owner_name), ("County", herd.county),
        ("Prescribing vet", herd.vet_name or "-"), ("Usual supplier", herd.supplier or "not recorded"),
        ("Generated", f"{_local(now)} Europe/Dublin"),
        ("Remedy records (current)", str(len(current))),
        ("Animals on withdrawal today", str(len({t.animal_id for t in on_wd}))),
        ("Open withdrawal records", str(len(on_wd))), ("Calves on the holding", str(len(calves))),
    ]
    if herd.demo:
        facts.append(("Data", "DEMO HERD - sample records for illustration"))
    pdf.set_font("Helvetica", "", 10)
    for x, y, lab_w, val_w, k, v in fact_layout(pdf, facts):  # a header block in two columns, not a blank cover
        pdf.set_xy(x, y)
        pdf.set_text_color(*INK2)
        pdf.cell(lab_w, 5.4, _t(k))
        pdf.set_text_color(*INK)
        pdf.cell(val_w, 5.4, _t(v))
    pdf.set_xy(12, pdf.get_y())
    pdf.ln(8)
    pdf.set_font("Helvetica", "", 9)
    pdf.set_text_color(*INK2)
    pdf.multi_cell(0, 4.6, _t(
        "Contents: 1. Animal remedies register (EU 2019/6 Art 108 + DAFM fields). 2. Withdrawal calendar. "
        "3. Calf tagging and registration timeliness (S.I. No. 254/2023). 4. Revision trail. "
        "5. Items to complete before inspection. 6. Sources. Withdrawal periods are taken from section 3.12 of "
        "each product's HPRA Summary of Product Characteristics; the END date is recorded, as Bord Bia asks. "
        "Milk: the end of the label withdrawal is not a guarantee of a clear milk test - test before milk "
        "goes back in the tank (HPRA). Keep these records for at least 5 years."))

    pdf.set_draw_color(*LINE)
    pdf.line(12, pdf.get_y() + 1, pdf.w - 12, pdf.get_y() + 1)
    pdf.ln(2)

    # ---- 1 register (starts on page 1)
    pdf.h2("1. Animal remedies register",
           "One row per record, current revision only. Art 108(2): date of first administration, product, licence, "
           "quantity, animal, duration of treatment, supplier and evidence of acquisition, withdrawal period (even if "
           "zero) - recorded here as the END date - and prescribing vet; DAFM adds the person who administered.")
    cols = [("First given", 11), ("Animal", 10), ("Product (licence)", 17), ("Qty", 5), ("Course", 5),
            ("Given by", 9), ("Vet", 10), ("Meat w/d ends", 10), ("Milk w/d ends", 12), ("Supplier / evidence", 14),
            ("Rev", 4)]
    rows, tones = [], []
    dup_ids = _possible_duplicates(current)
    for t in current:
        ev = events.get(t.event_id)
        milk = _milk_cell(t)
        meat = f"{_d(t.meat_clear_on)} ({t.meat_withdrawal_days} d)" if t.meat_clear_on else "CHECK LABEL"
        sup_name = (t.supplier or "").split(",")[0]
        sup = " / ".join(x for x in (sup_name, t.evidence_of_acquisition) if x) or "TO COMPLETE"
        rows.append([_local(t.administered_at), _label(animals.get(t.animal_id)),
                     f"{t.product_name} ({t.licence or '-'})", quantity_text(t.quantity_ml, t.unit) if t.quantity_ml is not None else "TO COMPLETE",
                     f"{t.course_days} d", t.administered_by or "-", t.prescribing_vet or "-", meat, milk, sup,
                     str(ev.revision if ev else 1) + (" dup?" if t.id in dup_ids else "")])
        tone: dict[int, tuple] = {}
        if t in on_wd:  # only the withdrawal cells, never the whole row
            if t.meat_clear_on is None or t.meat_clear_on > today:
                tone[7] = RUST
            if t.milk_status in ("withdrawal", "dry_cow", "check_label") and (t.milk_clear_at is None
                                                                             or t.milk_clear_at > now):
                tone[8] = RUST
        if not t.supplier or not t.evidence_of_acquisition:
            tone[9] = HAY
        if t.id in dup_ids:
            tone[10] = HAY
        tones.append(tone)
    pdf.table(cols, rows or [["No remedy records yet."] + [""] * 10], tones if rows else None)
    if dup_ids:
        pdf.set_font("Helvetica", "", 8)
        pdf.set_text_color(*INK2)
        pdf.multi_cell(0, 4, _t(f"dup? = possible duplicate ({len(dup_ids)} rows): same animal and product logged "
                                "within 10 minutes. Check both before signing."),
                       new_x="LMARGIN", new_y="NEXT")
        pdf.ln(1)

    # ---- 2 withdrawal calendar
    pdf.h2("2. Withdrawal calendar", f"Animals still inside a label withdrawal period on {_d(today)}.")
    cal_rows = []
    for t in sorted(on_wd, key=lambda t: t.meat_clear_on or date.max):
        if t.meat_clear_on is None:
            cal_rows.append([_label(animals.get(t.animal_id)), t.product_name, "CHECK LABEL", "CHECK LABEL", "-"])
            continue
        milk = _milk_cell(t) if t.milk_status in ("withdrawal", "dry_cow") and t.milk_clear_at else "-"
        cal_rows.append([_label(animals.get(t.animal_id)), t.product_name, milk, _d(t.meat_clear_on),
                         f"{max(0, (t.meat_clear_on - today).days)} days"])
    pdf.table([("Animal", 14), ("Product", 18), ("Milk: label withdrawal ends", 18), ("Meat: clear for slaughter", 16),
               ("Meat days left", 10)], cal_rows or [["Nothing on withdrawal today.", "", "", "", ""]])

    # ---- 3 calves
    pdf.h2("3. Calf tagging and registration",
           "Tag within 20 days of birth (Reg. (EU) 2021/520 Art 13; S.I. No. 254/2023). Register within 27 days of "
           "birth (DAFM) and within 7 days of tagging if that is sooner (S.I. No. 254/2023 for Art 3).")
    crow, ctone = [], []
    for c in sorted(calves, key=lambda a: a.dob):
        tag_by, reg_by = calf_deadlines(c.dob, tagged_on=c.tagged_on)
        dam = animals.get(c.dam_id) if c.dam_id else None
        if c.registered_on:
            status, tone = ("Registered on time" if c.registered_on <= reg_by else "Registered LATE"), None
            if c.registered_on > reg_by:
                tone = RUST
        elif reg_by < today or (c.tagged_on is None and tag_by < today):
            status, tone = "OVERDUE", RUST
        elif min(tag_by if not c.tagged_on else reg_by, reg_by) <= today:
            status, tone = "Due today", HAY
        else:
            status, tone = "Open", None
        crow.append([c.tag or "untagged", str(dam.mgmt_no) if dam and dam.mgmt_no is not None else "-",
                     _d(c.dob), _d(tag_by), _d(c.tagged_on), _d(reg_by), _d(c.registered_on), status])
        ctone.append({7: tone} if tone else {})
    pdf.table([("Calf tag", 14), ("Dam", 6), ("Born", 10), ("Tag by", 10), ("Tagged", 10), ("Register by", 10),
               ("Registered", 10), ("Status", 12)], crow or [["No calves.", "", "", "", "", "", "", ""]],
              ctone if crow else None)

    # ---- 4 revision trail
    pdf.h2("4. Revision trail", "Corrections never overwrite: the old revision is voided and kept, linked to "
                                "the one that replaced it.")
    voided = [t for t in treatments if t.voided]
    vrows = []
    for t in voided:
        ev = events.get(t.event_id)
        repl = next((e for e in events.values() if e.supersedes_id == t.event_id), None)
        vrows.append([_local(ev.created_at if ev else None), _label(animals.get(t.animal_id)),
                      f"{t.product_name} {quantity_text(t.quantity_ml, t.unit)}", str(ev.revision if ev else 1),
                      f"rev {repl.revision}" if repl else "-", (ev.confirmed_via if ev else "") or "-"])
    pdf.table([("Recorded", 12), ("Animal", 10), ("Voided entry", 20), ("Rev", 5), ("Replaced by", 8),
               ("Confirmed via", 10)], vrows or [["No corrections.", "", "", "", "", ""]])

    # ---- 5 to complete
    todo = [t for t in current if not t.supplier or not t.evidence_of_acquisition]
    pdf.h2("5. To complete before inspection",
           "Fields that cannot be captured by voice. Attach the invoice or prescription for each.")
    trows = [[_local(t.administered_at), _label(animals.get(t.animal_id)), t.product_name,
              ", ".join(f for f, v in (("supplier", t.supplier), ("evidence of acquisition",
                                                                 t.evidence_of_acquisition)) if not v)]
             for t in todo]
    pdf.table([("First given", 12), ("Animal", 10), ("Product", 18), ("Missing", 24)],
              trows or [["Nothing outstanding.", "", "", ""]])

    # ---- 6 sources
    pdf.h2("6. Sources")
    pdf.set_font("Helvetica", "", 8)
    for name, url in SOURCES:
        pdf.set_text_color(*INK)
        pdf.multi_cell(0, 4, _t(name), new_x="LMARGIN", new_y="NEXT")
        pdf.set_text_color(*GRASS)
        pdf.multi_cell(0, 4, _t(url), new_x="LMARGIN", new_y="NEXT", link=url)
        pdf.ln(1)
    spcs = sorted({(t.product_name, t.spc_url) for t in current if t.spc_url})
    if spcs:
        pdf.set_text_color(*INK)
        pdf.cell(0, 5, "HPRA product information (SPC section 3.12) used for these records:",
                 new_x="LMARGIN", new_y="NEXT")
        for name, url in spcs:
            pdf.set_text_color(*GRASS)
            pdf.multi_cell(0, 4, _t(f"{name}: {url}"), new_x="LMARGIN", new_y="NEXT", link=url)
    # ---- declaration
    pdf.need(46)
    pdf.ln(4)
    pdf.set_font("Helvetica", "B", 11)
    pdf.set_text_color(*INK)
    pdf.cell(0, 7, "Declaration", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 9)
    pdf.multi_cell(0, 4.6, _t(
        "I confirm that this register is a true record of the veterinary medicines administered to animals on "
        "this holding, and that I have completed or attached the supplier and evidence of acquisition for each."),
        new_x="LMARGIN", new_y="NEXT")
    pdf.ln(9)
    y = pdf.get_y()
    pdf.set_draw_color(*INK2)
    for x, label in ((12, "Signed (herd owner / keeper)"), (112, "Name in capitals"), (212, "Date")):
        pdf.line(x, y, x + 80 if x < 212 else pdf.w - 12, y)
        pdf.set_xy(x, y + 1)
        pdf.set_font("Helvetica", "", 8)
        pdf.set_text_color(*INK2)
        pdf.cell(80, 4, _t(label))
    pdf.ln(12)
    pdf.set_font("Helvetica", "", 8)
    pdf.multi_cell(0, 4, _t("Generated by HerdCall from records the caller confirmed by voice or keypad. HerdCall "
                            "does not file to AIM or ICBF and gives no dosing advice."), new_x="LMARGIN", new_y="NEXT")
    return bytes(pdf.output())


def fact_layout(pdf: FPDF, facts: list[tuple[str, str]]) -> list[tuple[float, float, float, float, str, str]]:
    """Place the header facts: two columns when the value fits beside its label, else a full-width row at the end.
    Returns (x, y, label width, value width, label, value) for the current font; nothing overlaps."""
    left, usable = 12.0, pdf.w - 24
    col_w = usable / 2
    lab_w = max(pdf.get_string_width(_t(k)) for k, _ in facts) + 4
    fits = [(k, v) for k, v in facts if pdf.get_string_width(_t(v)) <= col_w - lab_w - 3]
    wide = [(k, v) for k, v in facts if (k, v) not in fits]
    y0, line = pdf.get_y(), 5.4
    out = [(left + (i % 2) * col_w, y0 + (i // 2) * line, lab_w, col_w - lab_w - 3, k, v)
           for i, (k, v) in enumerate(fits)]
    y = y0 + ((len(fits) + 1) // 2) * line
    for k, v in wide:
        out.append((left, y, lab_w, usable - lab_w, k, v))
        y += line
    pdf.set_y(y)
    return out


def _possible_duplicates(rows: list[Treatment]) -> set[int]:
    """Same animal and product logged twice within 10 minutes: flag both for the farmer to check."""
    out: set[int] = set()
    for i, a in enumerate(rows):
        for b in rows[i + 1:]:
            if a.animal_id == b.animal_id and a.medicine_id == b.medicine_id and a.product_name == b.product_name \
                    and abs((a.administered_at - b.administered_at).total_seconds()) <= 600:
                out.update((a.id, b.id))
    return out
