import json
from collections import Counter

from django.core.management.base import BaseCommand, CommandError

from core.models import Feeding


class Command(BaseCommand):
    help = (
        "Read-only audit of feeding amount provenance and the canonical ml unit. "
        "This command never writes to the database."
    )

    def add_arguments(self, parser):
        parser.add_argument("--sample-size", type=int, default=30)
        parser.add_argument("--json", action="store_true", dest="as_json")
        parser.add_argument("--fail-on-ambiguous", action="store_true")

    def handle(self, *args, **options):
        sample_size = options["sample_size"]
        if sample_size < 0:
            raise CommandError("--sample-size must be zero or greater")

        rows = list(
            Feeding.objects.filter(amount__isnull=False)
            .order_by("start", "id")
            .values(
                "id",
                "start",
                "type",
                "method",
                "amount",
                "amount_unit",
                "notes",
            )
        )
        values = sorted(float(row["amount"]) for row in rows)
        source_counts = Counter(
            "meiyou_amount_ml"
            if (row["notes"] or "").startswith("[Meiyou source: ")
            else "native_or_api"
            for row in rows
        )
        ambiguous = [
            row
            for row in rows
            if row["type"] in Feeding.MILK_TYPES
            and row["method"] == "bottle"
            and row["amount_unit"] != Feeding.AMOUNT_UNIT_ML
        ]

        def percentile(fraction):
            if not values:
                return None
            return values[round((len(values) - 1) * fraction)]

        if rows and sample_size:
            count = min(sample_size, len(rows))
            indexes = sorted(
                {round(index * (len(rows) - 1) / max(count - 1, 1)) for index in range(count)}
            )
        else:
            indexes = []

        report = {
            "canonical_unit": Feeding.AMOUNT_UNIT_ML,
            "total_feedings": Feeding.objects.count(),
            "with_amount": len(rows),
            "source_counts": dict(source_counts),
            "ambiguous_milk_amounts": len(ambiguous),
            "amount_stats": {
                "min": min(values) if values else None,
                "p10": percentile(0.1),
                "median": percentile(0.5),
                "p90": percentile(0.9),
                "max": max(values) if values else None,
            },
            "sample": [
                {
                    "id": rows[index]["id"],
                    "date": rows[index]["start"].date().isoformat(),
                    "type": rows[index]["type"],
                    "method": rows[index]["method"],
                    "amount": rows[index]["amount"],
                    "amount_unit": rows[index]["amount_unit"],
                    "source": (
                        "meiyou_amount_ml"
                        if (rows[index]["notes"] or "").startswith("[Meiyou source: ")
                        else "native_or_api"
                    ),
                }
                for index in indexes
            ],
        }

        if options["as_json"]:
            self.stdout.write(json.dumps(report, ensure_ascii=False, indent=2, default=str))
        else:
            self.stdout.write(
                "canonical_unit={canonical_unit} total={total_feedings} "
                "with_amount={with_amount} ambiguous={ambiguous_milk_amounts}".format(
                    **report
                )
            )

        if options["fail_on_ambiguous"] and ambiguous:
            raise CommandError(
                "{} bottle-milk amount(s) do not carry the canonical ml unit".format(
                    len(ambiguous)
                )
            )
