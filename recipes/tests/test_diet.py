from django.test import SimpleTestCase, TestCase

from recipes.diet import course_for_category, derive_diet_tags
from recipes.models import Recipe


def tags(category, *names):
    return derive_diet_tags(category, [{"name": n, "measure": ""} for n in names])


class CourseTests(SimpleTestCase):
    def test_mapping(self):
        self.assertEqual(course_for_category("Starter"), "starter")
        self.assertEqual(course_for_category("Side"), "starter")
        self.assertEqual(course_for_category("Dessert"), "dessert")
        for c in ("Beef", "Vegan", "Seafood", "", None):
            self.assertEqual(course_for_category(c), "main")


class DietTests(SimpleTestCase):
    def test_vegetarian_and_vegan_from_category(self):
        self.assertEqual(tags("Vegetarian", "Eggs"), ["vegetarian"])
        self.assertEqual(tags("Vegan", "Tomato"), ["vegetarian", "vegan"])
        self.assertEqual(tags("Beef", "Beef"), [])

    def test_gluten(self):
        self.assertIn("contains_gluten", tags("Pasta", "Plain Flour"))
        self.assertIn("contains_gluten", tags("Pasta", "Spaghetti"))
        self.assertIn("contains_gluten", tags("Beef", "Soy Sauce"))
        self.assertNotIn("contains_gluten", tags("Beef", "Gluten-Free Flour"))
        self.assertNotIn("contains_gluten", tags("Beef", "Potatoes", "Rice"))

    def test_dairy(self):
        for n in ("Butter", "Whole MILK", "Cheddar Cheese", "Double Cream", "Greek Yogurt"):
            self.assertIn("contains_dairy", tags("Beef", n), n)
        for n in ("Coconut Milk", "Coconut cream", "Almond Milk", "Dairy-Free Butter", "Cocoa Butter"):
            self.assertNotIn("contains_dairy", tags("Beef", n), n)
        self.assertNotIn("contains_dairy", tags("Beef", "Butternut Squash"))

    def test_nuts(self):
        for n in ("Almonds", "Chopped Walnuts", "Pine Nuts", "Peanut Butter", "Hazelnut"):
            self.assertIn("contains_nuts", tags("Beef", n), n)
        for n in ("Nutmeg", "Butternut Squash", "Coconut", "Water Chestnut", "Nut-free Mix"):
            self.assertNotIn("contains_nuts", tags("Beef", n), n)

    def test_peanut_butter_is_not_dairy(self):
        self.assertNotIn("contains_dairy", tags("Beef", "Peanut Butter"))

    def test_empty_ingredients(self):
        self.assertEqual(derive_diet_tags("Beef", []), [])
        self.assertEqual(derive_diet_tags(None, None), [])


NOT_VEGETARIAN_NAMES = (
    # Verifier rounds 1 and 2
    "Chicken and vegetable stock", "Beef and Vegetable Broth", "Vegetable and Chicken Stock",
    "Chicken Stock (vegetable)", "Veggie Sausages with Pork", "Vegetable Stock with Chicken",
    "Chicken & Vegetable Stock Cube", "Rendang Paste", "Red Curry Paste", "Black Pudding", "Dashi",
    "Bonito Flakes", "Caviar", "Pollock", "Plaice", "Scampi", "Crayfish", "Sushi", "Bratwurst",
    "Kielbasa", "Schnitzel", "Wild Boar", "Frog Legs", "Speck", "Confit", "Terrine", "Burger",
    "Nuggets", "Consomme", "Bisque", "Isinglass", "Rennet", "Collagen", "Cochineal",
    "Marrowbone", "Gravy", "Stock", "Stock Cube", "Gelatine Leafs", "Marshmallows", "Jelly",
    "Worcestershire Sauce", "Fish Sauce", "Caesar Dressing", "XO Sauce", "Zorbo Paste", "Zorbo",
    # Earlier cases
    "Chicken Breast", "Minced Beef", "Bacon", "Ham", "Pork Sausages", "Prawns", "Salmon",
    "Anchovies", "Oyster Sauce", "Beef Stock", "Chicken Stock", "Lard", "Suet", "Chorizo",
    "Mussels", "Calamari", "Kidney", "Duck Legs", "Blood Pudding", "Katsuobushi", "Roe", "Trout",
    "Sea Bass", "Halibut", "Herring", "Eel", "Surimi", "Steak", "Brisket", "Rabbit", "Pate",
    "Foie Gras", "Tripe", "Haggis", "Tallow", "Schmaltz", "Oxo Cube", "Bovril", "Nam Pla",
    "Shrimp Paste", "Thai Green Curry Paste", "Vegan Gelatine and Gelatine", "Rice Pudding",
    "Marrow", "Vegetarian Worcestershire Sauce", "Vegan Curry Paste", "Vegan Fish Sauce",
)


RISKY_WORDS = (
    "Ravioli", "Tortellini", "Fresh Tortellini", "Spring Roll", "Spring Rolls", "Egg Roll",
    "Sweet Bread", "Kimchi", "Tortilla", "Flour Tortilla", "Miso", "Miso Paste", "Sea Cucumber",
    "Cider", "Ground", "Smoked", "Fresh", "Paella", "Risotto", "Ramen", "Lasagne", "Lasagna",
)


class DerivedVegetarianTests(SimpleTestCase):
    def test_every_risky_name_blocks_alone_and_with_others(self):
        for category in ("Miscellaneous", "Dessert", "Starter"):
            for n in NOT_VEGETARIAN_NAMES:
                self.assertEqual(tags(category, n), [], (category, n))
                for other in (["Tomato"], ["Plain Flour", "Caster Sugar"]):
                    t = tags(category, *other, n)
                    self.assertNotIn("vegetarian", t, (category, n))
                    self.assertNotIn("vegan", t, (category, n))

    def test_known_vegetarian_single_ingredients(self):
        for n in (
            "Vegetable Stock", "Veggie Sausages", "Kidney Beans", "Butternut Squash", "Eggplant",
            "Mushrooms", "Tofu", "Coconut Milk", "Nutmeg", "Sea Salt",
            "Peanut Butter", "Vegetable Stock Cube", "Vegetarian Mince", "Soy Sauce",
            "Tomato Puree", "Golden Syrup", "Double Cream", "Free-range Eggs", "Cherry Tomatoes",
            "Extra Virgin Olive Oil", "Basmati Rice", "Chickpeas", "Spinach", "Feta",
            "Red Onions", "Garlic Clove", "Lemon Juice", "Coriander Leaves", "Ground Cumin",
            "Strawberry Jam", "Blackberries", "Plain Flour", "Unsalted Butter", "Dark Chocolate",
        ):
            self.assertIn("vegetarian", tags("Miscellaneous", n), n)

    def test_unknown_word_blocks(self):
        self.assertNotIn("vegetarian", tags("Starter", "Tomato", "Zorbo"))
        self.assertNotIn("vegetarian", tags("Starter", "Tomato", "Tomato Zorbo"))

    def test_normalisation(self):
        self.assertIn("vegetarian", tags("Starter", "Free-Range EGGS", "Salt/Pepper", "Oil, Olive"))
        self.assertIn("vegetarian", tags("Starter", "Vegetable-Stock"))
        self.assertIn("vegetarian", tags("Starter", "Tomatoes (tinned)", "Berries"))
        self.assertNotIn("vegetarian", tags("Starter", "Chicken/Vegetable Stock"))

    def test_realistic_vegetarian_recipes(self):
        sponge = ("Plain Flour", "Caster Sugar", "Unsalted Butter", "Free-range Eggs",
                  "Baking Powder", "Vanilla Extract", "Strawberry Jam", "Double Cream")
        bruschetta = ("Ciabatta", "Cherry Tomatoes", "Garlic Clove", "Basil Leaves",
                      "Extra Virgin Olive Oil", "Balsamic Vinegar", "Sea Salt", "Black Pepper")
        hummus = ("Chickpeas", "Tahini", "Lemon Juice", "Garlic Clove", "Olive Oil", "Ground Cumin",
                  "Salt", "Water", "Paprika")
        mousse = ("Dark Chocolate", "Eggs", "Caster Sugar", "Double Cream")
        veg_side = ("Carrots", "Parsnips", "Red Onions", "Courgettes", "Olive Oil", "Thyme",
                    "Rosemary", "Sea Salt", "Black Pepper")
        self.assertEqual(tags("Dessert", *sponge), ["vegetarian", "contains_gluten", "contains_dairy"])
        self.assertEqual(tags("Dessert", *mousse), ["vegetarian", "contains_dairy"])
        tomato_soup = ("Tomatoes", "Onion", "Garlic", "Vegetable Stock", "Olive Oil", "Basil")
        pancakes = ("Plain Flour", "Milk", "Eggs", "Sunflower Oil", "Caster Sugar", "Lemon Juice")
        crumble = ("Bramley Apples", "Granny Smith Apples", "Plain Flour", "Butter", "Demerara Sugar")
        rice_pudding = ("Pudding Rice", "Milk", "Double Cream", "Caster Sugar", "Nutmeg")
        roasted = ("Sweet Potatoes", "Spring Onions", "Red Pepper", "Olive Oil", "Sea Salt")
        # Ciabatta contains gluten; before #64 this recipe was wrongly tagged vegetarian only.
        self.assertEqual(tags("Starter", *bruschetta), ["vegetarian", "contains_gluten"])
        self.assertEqual(tags("Starter", *hummus), ["vegetarian"])
        self.assertEqual(tags("Side", *veg_side), ["vegetarian"])
        self.assertIn("vegetarian", tags("Starter", *tomato_soup))
        self.assertIn("vegetarian", tags("Dessert", *pancakes))
        self.assertIn("vegetarian", tags("Dessert", *crumble))
        self.assertIn("vegetarian", tags("Dessert", *rice_pudding))
        self.assertIn("vegetarian", tags("Side", *roasted))
        self.assertNotIn("vegetarian", tags("Starter", "Tomato", "Black Pudding"))

    def test_veto_still_applies_with_known_words(self):
        # "Rendang" is on the meat list; every word of "Rendang Spice" would otherwise be unknown anyway.
        self.assertNotIn("vegetarian", tags("Starter", "Tomato", "Rendang"))
        self.assertNotIn("vegetarian", tags("Starter", "Tomato", "Chicken"))

    def test_meat_category_never_vegetarian(self):
        for c in ("Beef", "Chicken", "Lamb", "Pork", "Seafood", "Goat"):
            self.assertNotIn("vegetarian", tags(c, "Tomato", "Basil"), c)

    def test_no_ingredients_is_not_vegetarian(self):
        self.assertEqual(tags("Starter"), [])

    def test_vegan_only_from_category(self):
        for names in (("Tomato", "Olive Oil"), ("Chickpeas", "Tahini"), ("Tomato", "Coconut Milk")):
            self.assertEqual(tags("Starter", *names), ["vegetarian"])
        self.assertEqual(tags("Starter", "Tomato", "Eggs"), ["vegetarian"])
        self.assertEqual(tags("Vegan", "Tomato", "Eggs"), ["vegetarian", "vegan"])
        self.assertEqual(tags("Starter", "Tomato", "Feta"), ["vegetarian", "contains_dairy"])
        self.assertEqual(tags("Starter", "Tomato", "Parmesan"), ["vegetarian", "contains_dairy"])
        self.assertIn("vegetarian", tags("Starter", "Tomato", "Gruyere", "Pecorino"))

    def test_risky_additions_never_vegetarian(self):
        for n in RISKY_WORDS:
            for other in ([], ["Onion", "Garlic", "Olive Oil", "Tomatoes"]):
                t = tags("Starter", *other, n)
                self.assertNotIn("vegetarian", t, (n, other))
                self.assertNotIn("vegan", t, (n, other))

    def test_category_rules_unchanged(self):
        self.assertEqual(tags("Vegan", "Eggs"), ["vegetarian", "vegan"])
        self.assertEqual(tags("Vegetarian", "Eggs"), ["vegetarian"])
        self.assertEqual(tags("Vegetarian", "Zorbo Paste"), ["vegetarian"])
        self.assertEqual(tags("Vegan", "Zorbo Paste"), ["vegetarian", "vegan"])

    def test_vegan_implies_vegetarian(self):
        for cat, names in (("Vegan", ["x"]), ("Starter", ["Tomato"]), ("Dessert", ["Sugar"])):
            t = tags(cat, *names)
            if "vegan" in t:
                self.assertIn("vegetarian", t)


class RetagMigrationTests(TestCase):
    def test_recompute_updates_stored_tags(self):
        from importlib import import_module

        from django.apps import apps

        migration = import_module("recipes.migrations.0002_retag_diet_tags")
        starter = Recipe.objects.create(
            external_id="s", title="S", category="Starter", course="starter",
            ingredients=[{"name": "Tomato", "measure": "1"}], instructions="x", diet_tags=[],
        )
        meaty = Recipe.objects.create(
            external_id="m", title="M", category="Starter", course="starter",
            ingredients=[{"name": "Bacon", "measure": "1"}], instructions="x",
            diet_tags=["vegetarian"],
        )
        migration.recompute_diet_tags(apps, None)
        starter.refresh_from_db()
        meaty.refresh_from_db()
        self.assertEqual(starter.diet_tags, ["vegetarian"])
        self.assertEqual(meaty.diet_tags, [])


class GlutenKeywordsTests(SimpleTestCase):
    """#64: these were missed before and could be suggested to a gluten-free dinner."""

    MISSED = [
        "Ciabatta", "Sourdough", "Focaccia", "Brioche", "Bagel", "Crumpet", "Muffin", "Orzo",
        "Fusilli", "Farfalle", "Rigatoni", "Pappardelle", "Spelt", "Ravioli", "Gyoza",
        "Wonton Wrappers", "Udon", "Ramen", "Shortbread", "Pizza Base", "Breadsticks",
    ]
    STILL_TAGGED = [
        "Baguette", "Bread", "Pasta", "Couscous", "Bulgur", "Noodles", "Breadcrumbs", "Pastry",
        "Biscuits", "Pitta Bread", "Tortilla", "Semolina", "Panko", "Crackers", "Soy Sauce", "Bun",
    ]

    def test_previously_missed_items_are_tagged(self):
        for name in self.MISSED:
            with self.subTest(name=name):
                self.assertIn("contains_gluten", tags("Miscellaneous", name))

    def test_previously_tagged_items_still_tagged(self):
        for name in self.STILL_TAGGED:
            with self.subTest(name=name):
                self.assertIn("contains_gluten", tags("Miscellaneous", name))

    def test_gluten_free_versions_and_cornflour_are_not_tagged(self):
        for name in ("Cornflour", "Gluten-Free Ciabatta", "Gluten free orzo", "Rice", "Potatoes", "Polenta"):
            with self.subTest(name=name):
                self.assertNotIn("contains_gluten", tags("Miscellaneous", name))

    def test_new_words_do_not_match_inside_other_words(self):
        # "roti" and "spelt" are whole-word matches only.
        for name in ("Rotisserie Chicken", "Misspelt Label"):
            with self.subTest(name=name):
                self.assertNotIn("contains_gluten", tags("Chicken", name))


class GlutenReviewFollowUpTests(SimpleTestCase):
    """Nicola's review of #69: example shapes, the extra keywords, and gluten-free flours and noodles."""

    EXAMPLE_SHAPES = [
        "Penne", "Spaghetti", "Linguine", "Tagliatelle", "Lasagne Sheets", "Macaroni", "Gnocchi",
        "Naan Bread", "Chapati", "Croissant", "Crumble Mix",
    ]
    EXTRA_KEYWORDS = [
        "Pretzel", "Roti", "Paratha", "Orecchiette", "Cannelloni", "Tortellini", "Farro", "Freekeh",
        "Oatmeal", "Soba Noodles",
    ]
    GLUTEN_FREE = [
        "Rice Flour", "Rice Noodles", "Brown Rice Flour", "Rice Vermicelli", "Rice Paper",
        "Buckwheat", "Buckwheat Flour", "Buckwheat Noodles", "Cornflour", "Corn Flour",
        "Tapioca Flour", "Almond Flour", "Chickpea Flour", "Gram Flour", "Coconut Flour",
        "Corn Tortillas", "Glass Noodles", "Polenta", "Gluten-Free Pasta", "Gluten free bread",
    ]

    def test_issue_example_shapes_are_tagged(self):
        for name in self.EXAMPLE_SHAPES:
            with self.subTest(name=name):
                self.assertIn("contains_gluten", tags("Miscellaneous", name))

    def test_extra_keywords_are_tagged(self):
        for name in self.EXTRA_KEYWORDS:
            with self.subTest(name=name):
                self.assertIn("contains_gluten", tags("Miscellaneous", name))

    def test_gluten_free_flours_and_noodles_are_not_tagged(self):
        for name in self.GLUTEN_FREE:
            with self.subTest(name=name):
                self.assertNotIn("contains_gluten", tags("Miscellaneous", name))

    def test_wheat_versions_are_still_tagged(self):
        # The override removes only the gluten-free phrase, not the word on its own.
        for name in ("Plain Flour", "Egg Noodles", "Flour Tortillas", "Wholemeal Flour"):
            with self.subTest(name=name):
                self.assertIn("contains_gluten", tags("Miscellaneous", name))

    def test_gluten_free_item_does_not_hide_a_gluten_item(self):
        self.assertIn("contains_gluten", tags("Miscellaneous", "Rice Flour", "Plain Flour"))


class GlutenRetagMigrationTests(TestCase):
    def test_migration_retags_existing_recipes(self):
        import importlib

        from django.apps import apps as django_apps

        recipe = Recipe.objects.create(
            external_id="99999", title="Sourdough toast", category="Breakfast", course="starter",
            instructions="Toast it.",
            ingredients=[{"name": "Sourdough", "measure": "2 slices"}], diet_tags=["vegetarian"],
        )
        migration = importlib.import_module("recipes.migrations.0003_retag_gluten_keywords")
        migration.recompute_diet_tags(django_apps, None)
        recipe.refresh_from_db()
        self.assertIn("contains_gluten", recipe.diet_tags)
