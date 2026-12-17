from pathlib import Path
import hashlib
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from veluno.models import Payment, Invoice


class Command(BaseCommand):
    help = "Attach an independently issued GST invoice after checking organization, transaction and amount."

    def add_arguments(self, p):
        for name in ("org", "payment", "paise", "number", "pdf"):
            p.add_argument(name, type=int if name in ("org", "paise") else str)
        p.add_argument("--commit", action="store_true")

    @transaction.atomic
    def handle(self, **o):
        payment = (
            Payment.objects.select_for_update()
            .filter(
                subscription__org_id=o["org"], external=o["payment"], paise=o["paise"]
            )
            .first()
        )
        if not payment or not 1 <= len(o["number"].strip()) <= 40:
            raise CommandError(
                "Verify the company, payment, amount and invoice number."
            )
        with Path(o["pdf"]).open("rb") as f:
            data = f.read(5000001)
        if (
            len(data) > 5000000
            or not data.startswith(b"%PDF-")
            or b"%%EOF" not in data[-1024:]
        ):
            raise CommandError("Provide a trusted PDF up to 5 MB.")
        digest = hashlib.sha256(data).hexdigest()
        self.stdout.write(
            f"{payment.subscription.org} · {payment.external} · {payment.paise} paise · {digest}"
        )
        if o["commit"]:
            if (
                Invoice.objects.filter(number=o["number"]).exists()
                or Invoice.objects.filter(payment=payment).exists()
            ):
                raise CommandError("Invoice already registered.")
            Invoice.objects.create(
                payment=payment, number=o["number"], document=data, checksum=digest
            )
        else:
            self.stdout.write(
                "Dry run. Verify recipient and PDF before using --commit."
            )
