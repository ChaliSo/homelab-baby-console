import io
import json

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase
from django.utils import timezone

from core.models import Child, Feeding


class FeedingAmountAuditCommandTestCase(TestCase):
    def setUp(self):
        self.child = Child.objects.create(
            first_name="Unit",
            last_name="Contract",
            birth_date=timezone.localdate(),
        )

    def test_audit_reports_and_can_fail_on_ambiguous_rows(self):
        feeding = Feeding.objects.create(
            child=self.child,
            start=timezone.now(),
            end=timezone.now(),
            type="formula",
            method="bottle",
            amount=150,
        )
        output = io.StringIO()
        call_command(
            "audit_feeding_amounts",
            "--json",
            "--sample-size",
            "1",
            stdout=output,
        )
        report = json.loads(output.getvalue())
        self.assertEqual(report["canonical_unit"], "ml")
        self.assertEqual(report["ambiguous_milk_amounts"], 0)
        self.assertEqual(report["sample"][0]["amount_unit"], "ml")

        Feeding.objects.filter(pk=feeding.pk).update(amount_unit=None)
        with self.assertRaises(CommandError):
            call_command(
                "audit_feeding_amounts",
                "--fail-on-ambiguous",
                stdout=io.StringIO(),
            )
