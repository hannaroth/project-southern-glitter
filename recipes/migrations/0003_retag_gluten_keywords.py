from django.db import migrations

from recipes.diet import derive_diet_tags


# Same as 0002: re-derive every recipe's diet tags with the current rules, so the
# gluten keywords added in #64 reach recipes imported before them.
def recompute_diet_tags(apps, schema_editor):
    Recipe = apps.get_model("recipes", "Recipe")
    for recipe in Recipe.objects.all().iterator():
        tags = derive_diet_tags(recipe.category, recipe.ingredients)
        if tags != recipe.diet_tags:
            Recipe.objects.filter(pk=recipe.pk).update(diet_tags=tags)


class Migration(migrations.Migration):

    dependencies = [("recipes", "0002_retag_diet_tags")]

    operations = [migrations.RunPython(recompute_diet_tags, migrations.RunPython.noop)]
