from decimal import Decimal, ROUND_HALF_UP, ROUND_CEILING
from io import BytesIO
from django import forms
from django.http import HttpResponse
from reportlab.pdfgen.canvas import Canvas
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import simpleSplit


def money(label):
    return forms.DecimalField(
        label=label, min_value=0, max_digits=12, decimal_places=2, initial=0
    )


class Components(forms.Form):
    gross = money("Gross earnings")
    basic = money("Basic salary")
    hra = money("House rent allowance")
    variable = money("Variable earnings")
    allowances = money("Remaining allowances")
    pf_base = money("Eligible PF wages after applicable ceiling")
    esi_base = money("Eligible ESI wages")
    pf_rate = forms.DecimalField(
        min_value=0, max_value=100, decimal_places=2, label="Employee PF %"
    )
    employer_rate = forms.DecimalField(
        min_value=0, max_value=100, decimal_places=2, label="Employer PF %"
    )
    esi_rate = forms.DecimalField(
        min_value=0, max_value=100, decimal_places=2, label="Employee ESI %"
    )
    company_esi = forms.DecimalField(
        min_value=0, max_value=100, decimal_places=2, label="Employer ESI %"
    )
    tds = money("Reviewed TDS for this period")
    pt = money("Reviewed professional tax for work state")
    other = money("Other deductions")
    additional = money("Other employer contributions")
    reference = forms.CharField(
        max_length=100, label="Work state and payroll policy reference"
    )
    verified = forms.BooleanField(
        label="I verified coverage, rates, tax amounts and rounding for this period."
    )

    def __init__(self, *args, **kwargs):
        from django.conf import settings

        super().__init__(*args, **kwargs)
        for key in ("basic", "hra", "variable", "allowances"):
            self.fields[key].required = getattr(settings, "STRICT_PAYROLL", False)

    def clean(self):
        d = super().clean()
        if self.errors:
            return d
        parts = [d[k] for k in ("basic", "hra", "variable", "allowances")]
        if (
            any(v is not None for v in parts)
            and sum(v or 0 for v in parts) != d["gross"]
        ):
            raise forms.ValidationError(
                "Basic salary, rent allowance, variable earnings and remaining allowances must add up to gross."
            )
        if max(d["pf_base"], d["esi_base"]) > d["gross"] or not d["gross"]:
            raise forms.ValidationError("Check gross and eligible wages.")

        def amount(base, rate, rounding):
            return (d[base] * d[rate] / 100).quantize(Decimal("1"), rounding=rounding)

        self.parts = {
            "Employee PF": amount("pf_base", "pf_rate", ROUND_HALF_UP),
            "Employee ESI": amount("esi_base", "esi_rate", ROUND_CEILING),
            "TDS": d["tds"],
            "Professional tax": d["pt"],
            "Other deductions": d["other"],
        }
        self.employer = {
            "Employer PF": amount("pf_base", "employer_rate", ROUND_HALF_UP),
            "Employer ESI": amount("esi_base", "company_esi", ROUND_CEILING),
            "Other employer costs": d["additional"],
        }
        self.total = sum(self.parts.values())
        if self.total > d["gross"]:
            raise forms.ValidationError("Deductions exceed gross earnings.")
        return d


def pdf(line):
    stream = BytesIO()
    c = Canvas(stream, pagesize=A4)
    c.setTitle("Veluno payslip " + line.run.period)
    c.setFillColorRGB(0.27, 0.23, 0.8)
    c.rect(0, 730, 600, 120, fill=1, stroke=0)
    c.setFillColorRGB(1, 1, 1)
    c.setFont("Helvetica-Bold", 22)
    c.drawString(42, 785, "Veluno    /    Payslip")
    c.drawRightString(550, 785, line.run.period)
    c.setFillColorRGB(0.09, 0.11, 0.2)
    y = 691
    for name in [
        line.snapshot.get("org", str(line.run.org)),
        line.snapshot.get("name", str(line.person)),
    ]:
        c.setFont("Helvetica-Bold", 14)
        for segment in simpleSplit(name, "Helvetica-Bold", 14, 500):
            c.drawString(42, y, segment)
            y -= 20
    y -= 25
    for label, value in [
        ("Gross earnings", line.gross),
        *line.breakdown.get("deductions", {}).items(),
        ("Total deductions", line.deductions),
        ("Net pay", line.net),
        *line.breakdown.get("employer", {}).items(),
        ("Employer contributions", line.employer),
    ]:
        c.setFont(
            (
                "Helvetica-Bold"
                if label
                in [
                    "Gross earnings",
                    "Net pay",
                    "Total deductions",
                    "Employer contributions",
                ]
                else "Helvetica"
            ),
            12,
        )
        c.drawString(42, y, label)
        c.drawRightString(550, y, f"INR {Decimal(value):,.2f}")
        y -= 27
    c.setFont("Helvetica", 10)
    c.drawString(
        42,
        52,
        "Confidential employee copy   /   Employer contributions are excluded from take-home pay.",
    )
    c.save()
    return HttpResponse(
        stream.getvalue(),
        content_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="payslip-{line.run_id}.pdf"'
        },
    )


def reconciled(line):
    data = line.breakdown.get("inputs", {})
    if not data or data.get("verified") != "True":
        return False
    form = Components(data)
    return (
        form.is_valid()
        and form.cleaned_data["gross"] == line.gross
        and form.total == line.deductions
        and sum(form.employer.values()) == line.employer
        and all(
            line.breakdown.get(key)
            == {name: str(value) for name, value in parts.items()}
            for key, parts in [("deductions", form.parts), ("employer", form.employer)]
        )
    )
