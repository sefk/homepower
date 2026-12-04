"""Give daphne its own source.

The service moved from studio to daphne on 2026-12-03 (down 19:04-19:47
PST). The macmon collector measures the host it runs on but was still
writing to the `studio` source, so from the restart on, "Mac Studio"
readings were daphne's. Move those samples, their coverage and their
collector runs to a new `daphne` source, and rename studio's to match.

A database with no `studio` source (a fresh install, the tests) is left
alone; the collectors create their own sources.
"""

from datetime import UTC, datetime

from django.db import migrations

# Inside the outage: the last studio sample is 03:03:53 UTC, the first
# from daphne 03:47:18.
CUTOVER = datetime(2026, 12, 4, 3, 30, tzinfo=UTC)


def split(apps, schema_editor):
    Source = apps.get_model("core", "Source")
    Series = apps.get_model("core", "Series")
    Sample = apps.get_model("core", "Sample")
    CoverageSpan = apps.get_model("core", "CoverageSpan")
    CollectorRun = apps.get_model("core", "CollectorRun")

    studio = Source.objects.filter(slug="studio").first()
    if studio is None:
        return
    studio.name = "Studio"
    studio.save(update_fields=["name"])
    daphne, _ = Source.objects.get_or_create(
        slug="daphne",
        defaults={
            "name": "Daphne",
            "kind": studio.kind,
            "poll_interval_s": studio.poll_interval_s,
            "native_resolution_s": studio.native_resolution_s,
        },
    )
    for old in Series.objects.filter(source=studio):
        new, _ = Series.objects.get_or_create(
            source=daphne, metric=old.metric, defaults={"unit": old.unit}
        )
        Sample.objects.filter(series=old, ts__gte=CUTOVER).update(series=new)
        CoverageSpan.objects.filter(series=old, start__gte=CUTOVER).update(series=new)
    CollectorRun.objects.filter(source=studio, started__gte=CUTOVER).update(source=daphne)


def unsplit(apps, schema_editor):
    Source = apps.get_model("core", "Source")
    Series = apps.get_model("core", "Series")
    Sample = apps.get_model("core", "Sample")
    CoverageSpan = apps.get_model("core", "CoverageSpan")
    CollectorRun = apps.get_model("core", "CollectorRun")

    studio = Source.objects.filter(slug="studio").first()
    daphne = Source.objects.filter(slug="daphne").first()
    if studio is None or daphne is None:
        return
    for new in Series.objects.filter(source=daphne):
        old, _ = Series.objects.get_or_create(
            source=studio, metric=new.metric, defaults={"unit": new.unit}
        )
        Sample.objects.filter(series=new).update(series=old)
        CoverageSpan.objects.filter(series=new).update(series=old)
    CollectorRun.objects.filter(source=daphne).update(source=studio)
    daphne.delete()
    studio.name = "Mac Studio"
    studio.save(update_fields=["name"])


class Migration(migrations.Migration):
    dependencies = [("core", "0006_source_kind_estimate")]
    operations = [migrations.RunPython(split, unsplit)]
