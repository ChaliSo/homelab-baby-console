"""Safely import the reviewed Meiyou migration CSV package.

The command deliberately supports only the four record families that map
losslessly to Baby Buddy.  It runs as a dry-run unless ``--apply`` is given.
"""

import csv
import hashlib
from collections import Counter
from datetime import datetime
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from core.models import Child, DiaperChange, Feeding, Height, Hydration, Medication, Note, Sleep, TummyTime, Vaccination, Weight


SOURCE_PREFIX = "[Meiyou source: "
REQUIRED_FILES = {
    "feeding.csv": ("source_id", "started_at", "amount_ml", "feeding_type"),
    "diaper.csv": ("source_id", "occurred_at", "wet", "solid"),
    "sleep.csv": ("source_id", "started_at", "ended_at"),
    "measurements.csv": ("source_id", "occurred_at", "weight_kg", "height_cm"),
    "unmapped-review.csv": ("source_id", "occurred_at", "source_type", "content_raw", "source_fields_json"),
}


def parse_datetime(value, filename, line, column):
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (TypeError, ValueError) as error:
        raise CommandError(
            "{}:{} has an invalid {} timestamp: {!r}".format(
                filename, line, column, value
            )
        ) from error
    if parsed.tzinfo is None:
        raise CommandError(
            "{}:{} {} must include a timezone offset".format(filename, line, column)
        )
    return parsed


def parse_bool(value, filename, line, column):
    values = {"true": True, "1": True, "false": False, "0": False}
    try:
        return values[value.strip().lower()]
    except (AttributeError, KeyError) as error:
        raise CommandError(
            "{}:{} has an invalid {} boolean: {!r}".format(
                filename, line, column, value
            )
        ) from error


class Command(BaseCommand):
    help = (
        "Import a reviewed Meiyou candidate package. Dry-run by default; "
        "use --apply only after a verified backup."
    )

    def add_arguments(self, parser):
        parser.add_argument("directory", type=Path, help="Candidate CSV directory")
        child = parser.add_mutually_exclusive_group(required=True)
        child.add_argument("--child-id", type=int, help="Existing Baby Buddy child ID")
        child.add_argument("--child-slug", help="Existing Baby Buddy child slug")
        parser.add_argument(
            "--apply", action="store_true", help="Commit the import; otherwise rollback"
        )

    def handle(self, *args, **options):
        directory = options["directory"].expanduser().resolve()
        if not directory.is_dir():
            raise CommandError("Candidate directory does not exist: {}".format(directory))
        self.validate_headers(directory)
        child = self.get_child(options)
        summary = Counter()

        with transaction.atomic():
            self.import_feedings(directory / "feeding.csv", child, summary)
            self.import_diapers(directory / "diaper.csv", child, summary)
            self.import_sleep(directory / "sleep.csv", child, summary)
            self.import_measurements(directory / "measurements.csv", child, summary)
            self.import_unmapped(directory / "unmapped-review.csv", child, summary)
            if not options["apply"]:
                transaction.set_rollback(True)

        mode = "APPLIED" if options["apply"] else "DRY RUN (rolled back)"
        self.stdout.write(self.style.SUCCESS(mode))
        for record_type in ("feeding", "diaper", "sleep", "weight", "height", "hydration", "vaccination", "medication", "note", "tummytime"):
            self.stdout.write(
                "{}: {} new, {} already imported".format(
                    record_type,
                    summary["{}_new".format(record_type)],
                    summary["{}_existing".format(record_type)],
                )
            )
        if summary["sleep_future"]:
            self.stdout.write(
                "sleep: {} source record(s) deferred because their end time is still in the future".format(
                    summary["sleep_future"]
                )
            )
        if not options["apply"]:
            self.stdout.write("No database changes were committed. Re-run with --apply to commit.")

    def get_child(self, options):
        try:
            if options.get("child_id"):
                return Child.objects.get(pk=options["child_id"])
            return Child.objects.get(slug=options["child_slug"])
        except Child.DoesNotExist as error:
            raise CommandError("Target child does not exist.") from error

    def validate_headers(self, directory):
        for filename, required in REQUIRED_FILES.items():
            path = directory / filename
            if not path.is_file():
                raise CommandError("Missing required file: {}".format(path))
            with path.open(encoding="utf-8", newline="") as handle:
                headers = csv.DictReader(handle).fieldnames or []
            missing = set(required).difference(headers)
            if missing:
                raise CommandError(
                    "{} is missing columns: {}".format(filename, ", ".join(sorted(missing)))
                )

    def rows(self, path):
        with path.open(encoding="utf-8", newline="") as handle:
            yield from enumerate(csv.DictReader(handle), 2)

    def notes(self, source_id, notes):
        return "{}{}]\n{}".format(SOURCE_PREFIX, source_id, (notes or "").strip())

    def exists(self, model, source_id):
        field = "note" if model is Note else "notes"
        return model.objects.filter(**{"{}__startswith".format(field): "{}{}]".format(SOURCE_PREFIX, source_id)}).exists()

    def save(self, instance, record_type, source_id, summary):
        if self.exists(type(instance), source_id):
            summary["{}_existing".format(record_type)] += 1
            return
        instance.full_clean()
        instance.save()
        summary["{}_new".format(record_type)] += 1

    def import_feedings(self, path, child, summary):
        for line, row in self.rows(path):
            source_id = row["source_id"].strip()
            if not source_id:
                raise CommandError("feeding.csv:{} has an empty source_id".format(line))
            start = parse_datetime(row["started_at"], "feeding.csv", line, "started_at")
            end = parse_datetime(row["ended_at"], "feeding.csv", line, "ended_at") if row.get("ended_at") else start
            try:
                amount = float(row["amount_ml"]) if row.get("amount_ml") else None
            except ValueError as error:
                raise CommandError("feeding.csv:{} has an invalid amount_ml".format(line)) from error
            if row["feeding_type"] != "formula":
                raise CommandError("feeding.csv:{} has unsupported feeding_type".format(line))
            self.save(
                Feeding(child=child, start=start, end=end, type="formula", method="bottle", amount=amount, notes=self.notes(source_id, row.get("notes"))),
                "feeding", source_id, summary,
            )

    def import_diapers(self, path, child, summary):
        for line, row in self.rows(path):
            source_id = row["source_id"].strip()
            if not source_id:
                raise CommandError("diaper.csv:{} has an empty source_id".format(line))
            self.save(
                DiaperChange(child=child, time=parse_datetime(row["occurred_at"], "diaper.csv", line, "occurred_at"), wet=parse_bool(row["wet"], "diaper.csv", line, "wet"), solid=parse_bool(row["solid"], "diaper.csv", line, "solid"), notes=self.notes(source_id, row.get("notes"))),
                "diaper", source_id, summary,
            )

    def import_sleep(self, path, child, summary):
        records = []
        for line, row in self.rows(path):
            source_id = row["source_id"].strip()
            if not source_id:
                raise CommandError("sleep.csv:{} has an empty source_id".format(line))
            records.append(
                {
                    "source_id": source_id,
                    "start": parse_datetime(row["started_at"], "sleep.csv", line, "started_at"),
                    "end": parse_datetime(row["ended_at"], "sleep.csv", line, "ended_at"),
                    "notes": row.get("notes"),
                }
            )
        records.sort(key=lambda record: (record["start"], record["end"], record["source_id"]))
        group = []
        group_end = None
        for record in records:
            if group and record["start"] > group_end:
                self.save_sleep_group(group, child, summary)
                group = []
                group_end = None
            group.append(record)
            group_end = max(group_end, record["end"]) if group_end else record["end"]
        if group:
            self.save_sleep_group(group, child, summary)

    def save_sleep_group(self, group, child, summary):
        source_ids = [record["source_id"] for record in group]
        if max(record["end"] for record in group) > timezone.now():
            # A running sleep is exported by Meiyou with a provisional future
            # end time. Do not manufacture a finished Baby Buddy sleep; it
            # will be picked up safely when this command is re-run later.
            summary["sleep_future"] += len(source_ids)
            return
        if len(source_ids) == 1:
            source_id = source_ids[0]
            original_notes = group[0]["notes"]
        else:
            # Meiyou snapshots can contain overlapping fragments for one sleep.
            # Baby Buddy correctly rejects overlaps, so retain one combined,
            # auditable interval rather than bypassing its data validation.
            digest = hashlib.sha256("|".join(source_ids).encode("utf-8")).hexdigest()
            source_id = "sleep-merge:{}".format(digest)
            notes = [record["notes"].strip() for record in group if record["notes"]]
            original_notes = "Merged {} overlapping Meiyou sleep records: {}".format(
                len(source_ids), ", ".join(source_ids)
            )
            if notes:
                original_notes = "{}\n{}".format(original_notes, " | ".join(notes))
        self.save(
            Sleep(
                child=child,
                start=group[0]["start"],
                end=max(record["end"] for record in group),
                notes=self.notes(source_id, original_notes),
            ),
            "sleep",
            source_id,
            summary,
        )

    def import_measurements(self, path, child, summary):
        for line, row in self.rows(path):
            source_id = row["source_id"].strip()
            if not source_id:
                raise CommandError("measurements.csv:{} has an empty source_id".format(line))
            date = parse_datetime(row["occurred_at"], "measurements.csv", line, "occurred_at").date()
            notes = self.notes(source_id, row.get("notes"))
            for record_type, model, field, raw_value in (
                ("weight", Weight, "weight", row.get("weight_kg")),
                ("height", Height, "height", row.get("height_cm")),
            ):
                if not raw_value:
                    continue
                try:
                    value = float(raw_value)
                except ValueError as error:
                    raise CommandError(
                        "measurements.csv:{} has an invalid {}".format(line, field)
                    ) from error
                self.save(model(child=child, date=date, notes=notes, **{field: value}), record_type, source_id, summary)

    def import_unmapped(self, path, child, summary):
        """Map reviewed non-core data without turning vaccine plans into events."""
        for line, row in self.rows(path):
            source_id, source_type = row["source_id"].strip(), row["source_type"]
            if not source_id:
                raise CommandError("unmapped-review.csv:{} has an empty source_id".format(line))
            when = parse_datetime(row["occurred_at"], "unmapped-review.csv", line, "occurred_at")
            content = row.get("content_raw") or row.get("record_type_raw") or source_type
            notes = self.notes(source_id, content)
            if source_type == "hydration":
                # The source currently carries no dependable volume; retain the event at 0 ml.
                self.save(Hydration(child=child, time=when, amount=0, notes=notes), "hydration", source_id, summary)
            elif source_type in ("vaccination", "vaccination_planned"):
                self.save(Vaccination(child=child, name=content, status="completed" if source_type == "vaccination" else "planned", administered_date=when.date() if source_type == "vaccination" else None, scheduled_date=when.date() if source_type == "vaccination_planned" else None, notes=notes), "vaccination", source_id, summary)
            elif source_type == "supplement":
                self.save(Medication(child=child, kind="supplement", name=content, time=when, notes=notes), "medication", source_id, summary)
            elif source_type == "solid_food":
                self.save(Feeding(child=child, start=when, end=when, type="solid food", method="parent fed", notes=notes), "feeding", source_id, summary)
            elif source_type == "activity" and "趴" in content:
                self.save(TummyTime(child=child, start=when, end=when, notes=notes), "tummytime", source_id, summary)
            else:
                self.save(Note(child=child, time=when, note=self.notes(source_id, content)), "note", source_id, summary)
