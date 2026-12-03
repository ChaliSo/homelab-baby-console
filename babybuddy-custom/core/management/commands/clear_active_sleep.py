"""Safely remove an unintended active sleep timer for one child."""

from django.core.management.base import BaseCommand, CommandError

from core.models import Child, Timer


class Command(BaseCommand):
    help = "List or remove active Sleep/睡眠 timers for one child."

    def add_arguments(self, parser):
        parser.add_argument("--slug", required=True, help="Child slug to inspect")
        parser.add_argument(
            "--apply",
            action="store_true",
            help="Remove the matching timers. Without this flag the command is read-only.",
        )

    def handle(self, *args, **options):
        try:
            child = Child.objects.get(slug=options["slug"])
        except Child.DoesNotExist as exc:
            raise CommandError("Child not found.") from exc

        timers = Timer.objects.filter(
            child=child, active=True, name__in=("Sleep", "睡眠")
        ).order_by("-start")
        if not timers.exists():
            self.stdout.write("No active sleep timers found.")
            return

        for timer in timers:
            self.stdout.write(f"id={timer.id} name={timer.name} start={timer.start.isoformat()}")

        if not options["apply"]:
            self.stdout.write(self.style.WARNING("Dry run only. Re-run with --apply to remove these timers."))
            return

        count = timers.count()
        # Timer.stop() intentionally deletes an active timer in Baby Buddy.
        for timer in timers:
            timer.stop()
        self.stdout.write(self.style.SUCCESS(f"Removed {count} active sleep timer(s)."))
