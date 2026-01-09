import re
from typing import Dict, Any, Optional

# --- DENSITY DATABASE (g/ml) ---
# 1 ml of water = 1 g
# Flour ~ 0.5 (1 cup = 120g)
# Sugar ~ 0.85 (1 cup = 200g)
# Butter ~ 0.96 (1 stick = 113g ~ 1/2 cup = 120ml -> 0.95)
# Oil ~ 0.92
# --- DENSITY DATABASE (g/ml) ---
# 1 ml of water = 1 g
# Flour ~ 0.5 (1 cup = 120g)
# Sugar ~ 0.85 (1 cup = 200g)
# Butter ~ 0.96 (1 stick = 113g ~ 1/2 cup = 120ml -> 0.95)
# Oil ~ 0.92
DENSITY_DB = {
    # Flours & Grains
    r"flour": 0.5,
    r"sugar": 0.85,
    r"rice": 0.85,
    r"oats": 0.4,
    r"cornstarch": 0.55,
    r"powdered sugar": 0.5,
    r"cocoa": 0.45,
    
    # Herbs (Fresh ~0.25)
    r"parsley": 0.25,
    r"basil": 0.25,
    r"cilantro": 0.25,
    r"mint": 0.25,
    r"spinach": 0.15,
    r"dill": 0.25,
    
    # Spices
    r"pepper": 0.5,
    r"paprika": 0.5,
    r"cinnamon": 0.5,
    r"salt": 1.2,

    # Liquids / Fats
    r"butter": 0.95, 
    r"oil": 0.92,
    r"milk": 1.03,
    r"water": 1.0,
    r"cream": 1.0,
    r"yogurt": 1.0,
    r"honey": 1.4,
    
    # Veg/Fruits
    r"onion": 0.6,
    r"carrot": 0.6,
    r"garlic": 0.6,
    r"tomat": 0.6,
    r"almond": 0.6,
    r"walnut": 0.5,
    r"chocolate": 0.65,
}

# --- CONVERSION FACTORS ---

TO_METRIC_VOL = { # To ml
    "cup": 236.6,
    "tbsp": 15.0,
    "tsp": 5.0,
    "fl oz": 29.6,
    "pint": 473.2,
    "quart": 946.4,
    "gallon": 3785.4,
    "stick": 118.3, 
}

TO_METRIC_WEIGHT = { # To g
    "oz": 28.35,
    "lb": 453.6,
}

# Metric to Imperial Factors
ML_TO_FL_OZ = 1 / 29.57
ML_TO_CUP = 1 / 236.6
G_TO_OZ = 1 / 28.35
G_TO_LB = 1 / 453.6


def _get_density(item_name: str) -> float:
    """Returns density (g/ml) for an item, defaulting to 1.0 if unknown."""
    if not item_name:
        return 1.0
    item_lower = item_name.lower()
    for pattern, density in DENSITY_DB.items():
        if re.search(pattern, item_lower):
            return density
    return 1.0

def _normalize_unit(unit: str) -> str:
    u = unit.lower().strip().rstrip('s')
    
    # English
    if u in ["c", "cp", "cup", "cups"]: return "cup"
    if u in ["tbs", "tbsp", "tablesp", "tablespoon"]: return "tbsp"
    if u in ["tsp", "teasp", "teaspoon"]: return "tsp"
    if u in ["pound", "lb", "lbs"]: return "lb"
    if u in ["ounce", "oz", "ozs"]: return "oz"
    if u in ["gram", "g", "gm", "gms"]: return "g"
    if u in ["kilogram", "kg", "kgs"]: return "kg"
    if u in ["milliliter", "ml", "mls"]: return "ml"
    if u in ["liter", "l", "ltr"]: return "l"
    if u in ["pcs", "pc", "piece"]: return "pcs"
    
    return u

def _format_float(f: float) -> float:
    """Smart rounding."""
    if f > 100: return int(round(f / 5) * 5)
    if f > 10: return int(round(f))
    return round(f, 1)

def convert_unit(amount: float, unit: str, item_name: str, target_system: str):
    """
    Returns (new_amount, new_unit) or None if no conversion possible.
    """
    u = _normalize_unit(unit)
    density = _get_density(item_name) # g/ml
    
    # 1. METRIC TARGET
    if target_system == "metric":
        # Check if already metric
        if u in ["g", "kg", "ml", "l"]:
            return None # No change
        
        # Imperial Volume -> Metric Volume (ml) -> Weight (g) if solid?
        if u in TO_METRIC_VOL:
            ml = amount * TO_METRIC_VOL[u]
            if density != 1.0: # Likely solid, convert to g
                grams = ml * density
                return (_format_float(grams), "g")
            else:
                # Liquid/Unknown -> ml
                return (_format_float(ml), "ml")
        
        # Imperial Weight -> Metric Weight (g)
        if u in TO_METRIC_WEIGHT:
            g = amount * TO_METRIC_WEIGHT[u]
            return (_format_float(g), "g")
            
    # 2. IMPERIAL TARGET
    elif target_system == "imperial":
        # Check if already imperial
        if u in ["cup", "oz", "lb", "fl oz", "tbsp", "tsp"]:
             return None

        # Metric Weight (g) -> Imperial Weight (oz) or Volume (cup)
        if u == "g":
            # If we know density, maybe convert to cups?
            # 120g flour -> 1 cup. 
            # 200g sugar -> 1 cup.
            # But "oz" is safer unless density is very high confidence.
            # Let's try volume if keywords match flour/sugar/rice
            if density != 1.0:
                 vol_ml = amount / density
                 cups = vol_ml * ML_TO_CUP
                 if cups > 0.2:
                    return (_format_float(cups), "cup")
            
            # Default to oz
            oz = amount * G_TO_OZ
            if oz > 16:
                return (_format_float(oz/16), "lb")
            return (_format_float(oz), "oz")
            
        # Metric Volume (ml) -> Imperial Volume
        if u == "ml":
            # small -> tbsp/tsp?
            if amount < 15:
                return (_format_float(amount/5), "tsp")
            if amount < 60:
                return (_format_float(amount/15), "tbsp")
            
            cups = amount * ML_TO_CUP
            if cups < 0.2:
                 return (_format_float(amount * ML_TO_FL_OZ), "fl oz")
            return (_format_float(cups), "cup")

    return None

def clean_recipe_units(recipe_data: Dict[str, Any], target_units: str) -> Dict[str, Any]:
    """
    Standardizes units.
    If target_units matches user preference, we SWAP the values so the PREFERRED unit is primary.
    The original unit goes into parentheses.
    """
    if not recipe_data or "ingredients" not in recipe_data:
        return recipe_data
    
    if target_units == "original":
        return recipe_data

    for ing in recipe_data["ingredients"]:
        original_amt = ing.get("amount")
        original_unit = ing.get("unit")
        item = ing.get("item", "")
        
        # If no amount/unit, skip
        if original_amt is None or not original_unit:
            continue
            
        try:
             val = float(original_amt)
        except:
             continue # Can't convert non-numeric
             
        # Attempt conversion
        converted = convert_unit(val, original_unit, item, target_units)
        
        if converted:
            new_amt, new_u = converted
            
            # SWAP LOGIC
            # Primary: New Amount + New Unit
            # Secondary (Parens): Original Amount + Original Unit
            
            # "15" and "g"
            ing["amount"] = new_amt
            
            # Format: "g (1 tbsp)"
            ing["unit"] = f"{new_u} ({original_amt} {original_unit})"
            
            # If converting within same system (rare here due to checks), avoid redundancy
            # e.g. g -> g
            if new_u == original_unit:
                 ing["unit"] = new_u
                 ing["amount"] = original_amt

    return recipe_data
