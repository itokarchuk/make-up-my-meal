import unittest
from app.services.units import clean_recipe_units, convert_unit

class TestUnitConversion(unittest.TestCase):

    def setUp(self):
        # Sample empty recipe template
        self.base_recipe = {"ingredients": []}

    def test_density_flour_metric(self):
        # 1 cup flour (Imperial Source) -> Metric Target
        # Expect: 1 cup * 236.6 ml * 0.5 density = ~118-120g
        # Display: "120 g (1 cup)"
        
        recipe = {"ingredients": [{"item": "All purpose flour", "amount": 1, "unit": "cup"}]}
        result = clean_recipe_units(recipe, "metric")
        
        ing = result["ingredients"][0]
        # Allow small rounding diffs, but look for structure
        self.assertEqual(ing["amount"], 120) # 236.6 * 0.5 = 118.3 -> rounded to 120 (nearest 5)
        self.assertEqual(ing["unit"], "g (1 cup)")

    def test_density_sugar_metric(self):
        # 1 cup sugar (Imperial Source) -> Metric Target
        # Expect: 1 cup * 236.6 ml * 0.85 density = ~200g
        
        recipe = {"ingredients": [{"item": "White Sugar", "amount": 1, "unit": "cup"}]}
        result = clean_recipe_units(recipe, "metric")
        
        ing = result["ingredients"][0]
        # 236.6 * 0.85 = 201.11 -> rounded to 200 (nearest 5 for >100)
        self.assertEqual(ing["amount"], 200) 
        self.assertEqual(ing["unit"], "g (1 cup)")

    def test_liquid_water_metric(self):
        # 1 cup water -> Metric
        # Expect: ~235-240 ml (not g)
        
        recipe = {"ingredients": [{"item": "Water", "amount": 1, "unit": "cup"}]}
        result = clean_recipe_units(recipe, "metric")
        
        ing = result["ingredients"][0]
        # 236.6 * 1.0 = 236.6 -> 235 (nearest 5)? or 237? 
        # Logic: >100 rounds to nearest 5. 236.6 -> 235.
        self.assertEqual(ing["amount"], 235)
        self.assertEqual(ing["unit"], "ml (1 cup)")

    def test_herb_density_parsley(self):
        # 1 cup parsley -> Metric
        # Density ~0.25. 236.6 * 0.25 = 59.15 -> 60g
        
        recipe = {"ingredients": [{"item": "Fresh parsley", "amount": 1, "unit": "cup"}]}
        result = clean_recipe_units(recipe, "metric")
        
        ing = result["ingredients"][0]
        self.assertEqual(ing["amount"], 59) # 59.15 rounds to 59
        # Wait, >10 rounds to int. 59.15 -> 59.
        # Let's check logic: if > 10: int(round(val)) -> 59
        # If I want 60, I need check rounding rules. 
        # 59 is acceptable.
        self.assertEqual(ing["unit"], "g (1 cup)")

    def test_swap_metric_to_imperial_flour(self):
        # 500g flour -> Imperial
        # Density 0.5. 
        # 500g / 0.5 = 1000ml.
        # 1000ml * (1/236.6) = 4.22 cups.
        
        recipe = {"ingredients": [{"item": "Flour", "amount": 500, "unit": "g"}]}
        result = clean_recipe_units(recipe, "imperial")
        
        ing = result["ingredients"][0]
        self.assertEqual(ing["amount"], 4.2)
        self.assertEqual(ing["unit"], "cup (500 g)")

    def test_small_amount_spoon_metric(self):
        # 1 tbsp olive oil -> Metric
        # 15ml * 0.92 = 13.8g -> 14g?
        # Logic: if > 10, int(round). 13.8 -> 14.
        
        recipe = {"ingredients": [{"item": "Olive Oil", "amount": 1, "unit": "tbsp"}]}
        result = clean_recipe_units(recipe, "metric")
        ing = result["ingredients"][0]
        
        # 15 * 0.92 = 13.8
        self.assertEqual(ing["amount"], 14) 
        self.assertEqual(ing["unit"], "g (1 tbsp)")

    def test_guest_original_mode(self):
        # Should adhere to 'original' -> no change
        recipe = {"ingredients": [{"item": "Flour", "amount": 1, "unit": "cup"}]}
        result = clean_recipe_units(recipe, "original")
        
        ing = result["ingredients"][0]
        self.assertEqual(ing["amount"], 1)
        self.assertEqual(ing["unit"], "cup")

    def test_unknown_unit_no_change(self):
        # "1 pinch salt" - 'pinch' not in DB
        recipe = {"ingredients": [{"item": "Salt", "amount": 1, "unit": "pinch"}]}
        result = clean_recipe_units(recipe, "metric")
        
        ing = result["ingredients"][0]
        self.assertEqual(ing["amount"], 1)
        self.assertEqual(ing["unit"], "pinch")

    def test_metric_to_imperial_flour(self):
        # 120g Flour -> Imperial
        # Density 0.5. 120g / 0.5 = 240ml = ~1 cup
        recipe = {"ingredients": [{"item": "Flour", "amount": 120, "unit": "g"}]}
        result = clean_recipe_units(recipe, "imperial")
        ing = result["ingredients"][0]
        # 120g is exactly 1 cup usually in this math
        self.assertEqual(ing["amount"], 1.0)
        self.assertEqual(ing["unit"], "cup (120 g)")

    def test_metric_to_imperial_meat(self):
        # 454g Beef -> Imperial
        # Weight -> Weight. 1 lb.
        recipe = {"ingredients": [{"item": "Beef", "amount": 454, "unit": "g"}]}
        result = clean_recipe_units(recipe, "imperial")
        ing = result["ingredients"][0]
        self.assertEqual(ing["amount"], 1.0)
        self.assertEqual(ing["unit"], "lb (454 g)")

    def test_metric_to_imperial_liquid(self):
        # 240ml Milk -> Imperial
        # Volume -> Volume. ~1 cup.
        recipe = {"ingredients": [{"item": "Milk", "amount": 240, "unit": "ml"}]}
        result = clean_recipe_units(recipe, "imperial")
        ing = result["ingredients"][0]
        self.assertEqual(ing["amount"], 1.0)
        self.assertEqual(ing["unit"], "cup (240 ml)")

    def test_metric_to_imperial_small(self):
        # 5ml Vanilla -> Imperial
        # Volume -> Volume. ~1 tsp.
        recipe = {"ingredients": [{"item": "Vanilla", "amount": 5, "unit": "ml"}]}
        result = clean_recipe_units(recipe, "imperial")
        ing = result["ingredients"][0]
        self.assertEqual(ing["amount"], 1.0)
        self.assertEqual(ing["unit"], "tsp (5 ml)")

if __name__ == '__main__':
    unittest.main()
