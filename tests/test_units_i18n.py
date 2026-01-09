import unittest
from app.services.units import clean_recipe_units

class TestI18nUnits(unittest.TestCase):

    def setUp(self):
        self.base_recipe = {"ingredients": []}

    def test_ua_flour_conversion(self):
        # "1 склянка борошна" -> Metric
        # Density: борошна (flour) = 0.5
        # Unit: склянка (cup) = 236.6 ml
        # Expect: 236.6 * 0.5 = 118.3 -> 120 g
        
        recipe = {"ingredients": [{"item": "Борошно", "amount": 1, "unit": "склянка"}]}
        result = clean_recipe_units(recipe, "metric")
        ing = result["ingredients"][0]
        
        self.assertEqual(ing["amount"], 120)
        self.assertEqual(ing["unit"], "g (1 склянка)")

    def test_ru_sugar_conversion(self):
        # "1 стакан сахар" -> Metric
        # Density: сахар (sugar) = 0.85
        # Unit: стакан (cup) = 236.6 ml
        # Expect: 236.6 * 0.85 = 201 -> 200 g
        
        recipe = {"ingredients": [{"item": "Сахар", "amount": 1, "unit": "стакан"}]}
        result = clean_recipe_units(recipe, "metric")
        ing = result["ingredients"][0]
        
        self.assertEqual(ing["amount"], 200)
        self.assertEqual(ing["unit"], "g (1 стакан)")

    def test_ua_oil_spoon(self):
        # "1 ст.л. олія" -> Metric
        # Density: олія (oil) = 0.92
        # Unit: ст.л. (tbsp) = 15 ml
        # Expect: 15 * 0.92 = 13.8 -> 14 g
        
        recipe = {"ingredients": [{"item": "Олія", "amount": 1, "unit": "ст.л."}]}
        result = clean_recipe_units(recipe, "metric")
        ing = result["ingredients"][0]
        
        self.assertEqual(ing["amount"], 14)
        self.assertEqual(ing["unit"], "g (1 ст.л.)")

    def test_ru_parsley_bunch(self):
        # "1 стакан петрушка" -> Metric
        # Density: петрушка (parsley) = 0.25
        # Expect: 236.6 * 0.25 = 59 -> 59 g (maybe 60?)
        
        recipe = {"ingredients": [{"item": "Свіжа петрушка", "amount": 1, "unit": "стакан"}]}
        result = clean_recipe_units(recipe, "metric")
        ing = result["ingredients"][0]
        
        # Based on previous test logic, 59.15 -> 59
        self.assertEqual(ing["amount"], 59)
        self.assertEqual(ing["unit"], "g (1 стакан)")

if __name__ == '__main__':
    unittest.main()
