import re
from decimal import Decimal

from django.db import migrations, models
import django.db.models.deletion
import django.utils.timezone


FOODS = [
    ("番茄", "vegetable", ["蕃茄"]),
    ("节瓜", "vegetable", []),
    ("青菜", "vegetable", []),
    ("菠菜", "vegetable", []),
    ("南瓜", "vegetable", ["嫩南瓜"]),
    ("胡萝卜", "vegetable", ["红萝卜"]),
    ("菜心", "vegetable", ["菜心叶", "迟菜心"]),
    ("上海青", "vegetable", []),
    ("西葫芦", "vegetable", ["西胡芦"]),
    ("番薯叶", "vegetable", []),
    ("瘦肉", "protein", []),
    ("鸡肉", "protein", []),
    ("牛肉", "protein", []),
    ("猪肝", "protein", []),
    ("三文鱼", "protein", []),
    ("蛋黄", "protein", []),
    ("高铁米粉", "staple", []),
    ("米粉", "staple", []),
    ("米糊", "staple", ["小米糊", "小米米糊"]),
    ("面条", "staple", ["面"]),
    ("小米汤", "staple", []),
    ("小米粥", "staple", []),
    ("粥水", "staple", ["双米粥水", "小米大米粥水"]),
    ("苹果", "fruit", []),
    ("桃子", "fruit", []),
    ("葡萄", "fruit", []),
]


def seed_and_backfill(apps, schema_editor):
    Allergen = apps.get_model("core", "Allergen")
    FoodCatalogItem = apps.get_model("core", "FoodCatalogItem")
    SolidFoodDetail = apps.get_model("core", "SolidFoodDetail")
    SolidFoodItem = apps.get_model("core", "SolidFoodItem")
    Feeding = apps.get_model("core", "Feeding")
    Medication = apps.get_model("core", "Medication")

    allergens = {}
    for name in ("蛋类", "奶类", "小麦", "大豆", "花生", "坚果", "鱼类", "甲壳类", "芝麻"):
        allergens[name], _ = Allergen.objects.get_or_create(name=name)

    foods = {}
    for position, (name, category, aliases) in enumerate(FOODS):
        food, _ = FoodCatalogItem.objects.get_or_create(
            name=name,
            defaults={
                "category": category,
                "aliases": aliases,
                "sort_order": position,
            },
        )
        foods[name] = food

    foods["蛋黄"].potential_allergens.add(allergens["蛋类"])
    foods["三文鱼"].potential_allergens.add(allergens["鱼类"])
    foods["面条"].potential_allergens.add(allergens["小麦"])

    source_pattern = re.compile(r"^\[Meiyou source: ([^\]]+)\]\s*")
    total_pattern = re.compile(r"[，,]\s*(\d+(?:\.\d+)?)\s*g\s*$", re.IGNORECASE)
    match_terms = []
    for name, _, aliases in FOODS:
        for term in [name] + aliases:
            match_terms.append((term, foods[name]))
    match_terms.sort(key=lambda pair: len(pair[0]), reverse=True)

    for feeding in Feeding.objects.filter(type="solid food").iterator():
        raw_text = (feeding.notes or "").strip()
        source_match = source_pattern.match(raw_text)
        external_id = source_match.group(1) if source_match else ""
        content = source_pattern.sub("", raw_text).strip()
        total_match = total_pattern.search(content)
        total_amount = Decimal(total_match.group(1)) if total_match else None
        detail, _ = SolidFoodDetail.objects.get_or_create(
            feeding_id=feeding.id,
            defaults={
                "total_amount_g": total_amount,
                "raw_text": content,
                "entry_source": "meiyou" if source_match else "web",
                "external_id": external_id,
                "parse_status": "needs_review",
            },
        )
        occupied = []
        matches = []
        matched_food_ids = set()
        for term, food in match_terms:
            for found in re.finditer(re.escape(term), content):
                span = found.span()
                if any(span[0] < end and span[1] > start for start, end in occupied):
                    continue
                if food.id in matched_food_ids:
                    continue
                occupied.append(span)
                matched_food_ids.add(food.id)
                matches.append((span[0], food))
        for position, (_, food) in enumerate(sorted(matches, key=lambda pair: pair[0])):
            SolidFoodItem.objects.get_or_create(
                detail_id=detail.id,
                position=position,
                defaults={
                    "catalog_item_id": food.id,
                    "category_snapshot": food.category,
                },
            )

    supplement_terms = ("益生菌", "维生素", "营养补剂")
    for medication in Medication.objects.all().iterator():
        if any(term in medication.name for term in supplement_terms):
            medication.kind = "supplement"
        exact = re.fullmatch(r"(维生素D3|益生菌)，(\d+(?:\.\d+)?)(粒|袋)", medication.name)
        if exact:
            medication.name = exact.group(1)
            medication.dosage = float(exact.group(2))
            medication.dosage_unit = "capsules" if exact.group(3) == "粒" else "sachets"
        medication.save(
            update_fields=["kind", "name", "dosage", "dosage_unit"]
        )


def noop_reverse(apps, schema_editor):
    # The migration is intentionally additive. Historical source text remains
    # on Feeding.notes, so rolling the schema back does not lose imported data.
    pass


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0038_formula_hydration_vaccination"),
    ]

    operations = [
        migrations.CreateModel(
            name="Allergen",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                ("name", models.CharField(max_length=100, unique=True)),
                ("active", models.BooleanField(default=True)),
                ("notes", models.TextField(blank=True, null=True)),
            ],
            options={"ordering": ["name"]},
        ),
        migrations.CreateModel(
            name="FoodCatalogItem",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                ("name", models.CharField(max_length=100, unique=True)),
                ("aliases", models.JSONField(blank=True, default=list)),
                (
                    "category",
                    models.CharField(
                        choices=[
                            ("vegetable", "Vegetable"),
                            ("protein", "Protein"),
                            ("staple", "Staple"),
                            ("fruit", "Fruit"),
                            ("other", "Other"),
                        ],
                        default="other",
                        max_length=20,
                    ),
                ),
                ("active", models.BooleanField(default=True)),
                ("sort_order", models.PositiveSmallIntegerField(default=0)),
                (
                    "potential_allergens",
                    models.ManyToManyField(
                        blank=True,
                        related_name="foods",
                        to="core.allergen",
                    ),
                ),
            ],
            options={"ordering": ["category", "sort_order", "name"]},
        ),
        migrations.CreateModel(
            name="SolidFoodDetail",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                (
                    "total_amount_g",
                    models.DecimalField(
                        blank=True,
                        decimal_places=2,
                        max_digits=7,
                        null=True,
                    ),
                ),
                ("raw_text", models.TextField(blank=True, null=True)),
                (
                    "entry_source",
                    models.CharField(
                        choices=[
                            ("web", "Web"),
                            ("wechat", "WeChat"),
                            ("meiyou", "Meiyou"),
                            ("api", "API"),
                        ],
                        default="web",
                        max_length=20,
                    ),
                ),
                ("external_id", models.CharField(blank=True, default="", max_length=255)),
                (
                    "parse_status",
                    models.CharField(
                        choices=[
                            ("confirmed", "Confirmed"),
                            ("needs_review", "Needs review"),
                        ],
                        default="confirmed",
                        max_length=20,
                    ),
                ),
                (
                    "feeding",
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="solid_food_detail",
                        to="core.feeding",
                    ),
                ),
            ],
            options={"ordering": ["-feeding__start"]},
        ),
        migrations.CreateModel(
            name="SolidFoodItem",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                (
                    "category_snapshot",
                    models.CharField(
                        choices=[
                            ("vegetable", "Vegetable"),
                            ("protein", "Protein"),
                            ("staple", "Staple"),
                            ("fruit", "Fruit"),
                            ("other", "Other"),
                        ],
                        max_length=20,
                    ),
                ),
                (
                    "amount",
                    models.DecimalField(
                        blank=True,
                        decimal_places=2,
                        max_digits=7,
                        null=True,
                    ),
                ),
                (
                    "unit",
                    models.CharField(
                        blank=True,
                        choices=[
                            ("g", "Grams"),
                            ("ml", "Milliliters"),
                            ("portion", "Portion"),
                        ],
                        default="",
                        max_length=20,
                    ),
                ),
                ("position", models.PositiveSmallIntegerField(default=0)),
                (
                    "catalog_item",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="meal_items",
                        to="core.foodcatalogitem",
                    ),
                ),
                (
                    "detail",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="items",
                        to="core.solidfooddetail",
                    ),
                ),
            ],
            options={"ordering": ["position", "id"]},
        ),
        migrations.CreateModel(
            name="FoodReaction",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                (
                    "observed_at",
                    models.DateTimeField(
                        db_index=True, default=django.utils.timezone.localtime
                    ),
                ),
                ("onset_minutes", models.PositiveIntegerField(blank=True, null=True)),
                (
                    "severity",
                    models.CharField(
                        choices=[
                            ("mild", "Mild"),
                            ("moderate", "Moderate"),
                            ("severe", "Severe"),
                        ],
                        max_length=20,
                    ),
                ),
                ("symptoms", models.JSONField(blank=True, default=list)),
                ("action_taken", models.TextField(blank=True, null=True)),
                ("notes", models.TextField(blank=True, null=True)),
                (
                    "child",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="food_reactions",
                        to="core.child",
                    ),
                ),
                (
                    "solid_food_detail",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="reactions",
                        to="core.solidfooddetail",
                    ),
                ),
                (
                    "suspected_allergens",
                    models.ManyToManyField(
                        blank=True,
                        related_name="suspected_reactions",
                        to="core.allergen",
                    ),
                ),
                (
                    "suspected_items",
                    models.ManyToManyField(
                        blank=True,
                        related_name="suspected_reactions",
                        to="core.foodcatalogitem",
                    ),
                ),
            ],
            options={"ordering": ["-observed_at"]},
        ),
        migrations.CreateModel(
            name="ChildAllergenAssessment",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                (
                    "status",
                    models.CharField(
                        choices=[
                            ("unknown", "Unknown"),
                            ("tolerated", "Tolerated"),
                            ("suspected", "Suspected"),
                            ("confirmed", "Confirmed"),
                            ("avoid", "Avoid"),
                        ],
                        default="unknown",
                        max_length=20,
                    ),
                ),
                (
                    "reviewed_at",
                    models.DateTimeField(default=django.utils.timezone.localtime),
                ),
                ("notes", models.TextField(blank=True, null=True)),
                (
                    "allergen",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="child_assessments",
                        to="core.allergen",
                    ),
                ),
                (
                    "child",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="allergen_assessments",
                        to="core.child",
                    ),
                ),
            ],
            options={"ordering": ["allergen__name"]},
        ),
        migrations.AddField(
            model_name="medication",
            name="kind",
            field=models.CharField(
                choices=[
                    ("medicine", "Medicine"),
                    ("supplement", "Supplement"),
                ],
                default="medicine",
                max_length=20,
            ),
        ),
        migrations.AlterField(
            model_name="medication",
            name="dosage_unit",
            field=models.CharField(
                blank=True,
                choices=[
                    ("mg", "MG"),
                    ("ml", "ML"),
                    ("tablets", "Tablets"),
                    ("drops", "Drops"),
                    ("capsules", "Capsules"),
                    ("sachets", "Sachets"),
                ],
                default="",
                max_length=20,
            ),
        ),
        migrations.AddConstraint(
            model_name="solidfooditem",
            constraint=models.UniqueConstraint(
                fields=("detail", "position"),
                name="core_solid_food_item_detail_position_uniq",
            ),
        ),
        migrations.AddConstraint(
            model_name="childallergenassessment",
            constraint=models.UniqueConstraint(
                fields=("child", "allergen"),
                name="core_child_allergen_assessment_uniq",
            ),
        ),
        migrations.RunPython(seed_and_backfill, noop_reverse),
    ]
