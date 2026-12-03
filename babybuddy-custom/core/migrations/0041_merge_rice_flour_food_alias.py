from django.db import migrations


CANONICAL_NAME = "高铁米粉"
ALIAS_NAME = "米粉"


def merge_rice_flour_food_alias(apps, schema_editor):
    FoodCatalogItem = apps.get_model("core", "FoodCatalogItem")
    FoodReaction = apps.get_model("core", "FoodReaction")
    SolidFoodItem = apps.get_model("core", "SolidFoodItem")

    canonical, _ = FoodCatalogItem.objects.get_or_create(
        name=CANONICAL_NAME,
        defaults={"category": "staple", "active": True},
    )
    source = FoodCatalogItem.objects.filter(name=ALIAS_NAME).first()

    aliases = list(canonical.aliases or [])
    source_aliases = list(source.aliases or []) if source is not None else []
    for alias in [ALIAS_NAME, *source_aliases]:
        if alias != CANONICAL_NAME and alias not in aliases:
            aliases.append(alias)
    canonical.aliases = aliases
    canonical.active = True
    if source is not None:
        canonical.sort_order = min(canonical.sort_order, source.sort_order)
    canonical.save(update_fields=["aliases", "active", "sort_order"])

    if source is None or source.pk == canonical.pk:
        return

    canonical.potential_allergens.add(*source.potential_allergens.all())

    for reaction in FoodReaction.objects.filter(suspected_items=source).iterator():
        reaction.suspected_items.add(canonical)
        reaction.suspected_items.remove(source)

    for source_item in SolidFoodItem.objects.filter(
        catalog_item=source
    ).iterator():
        canonical_item = (
            SolidFoodItem.objects.filter(
                detail_id=source_item.detail_id,
                catalog_item=canonical,
            )
            .exclude(pk=source_item.pk)
            .first()
        )
        if canonical_item is None:
            source_item.catalog_item = canonical
            source_item.category_snapshot = canonical.category
            source_item.save(
                update_fields=["catalog_item", "category_snapshot"]
            )
            continue

        update_fields = []
        if canonical_item.amount is None and source_item.amount is not None:
            canonical_item.amount = source_item.amount
            update_fields.append("amount")
        if not canonical_item.unit and source_item.unit:
            canonical_item.unit = source_item.unit
            update_fields.append("unit")
        if update_fields:
            canonical_item.save(update_fields=update_fields)
        source_item.delete()

    source.delete()


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0040_feeding_amount_unit"),
    ]

    operations = [
        migrations.RunPython(
            merge_rice_flour_food_alias,
            reverse_code=migrations.RunPython.noop,
        ),
    ]
