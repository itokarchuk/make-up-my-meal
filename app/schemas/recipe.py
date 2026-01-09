from typing import List, Optional, Union, Any, Literal
from pydantic import BaseModel, Field, model_validator, field_validator

class NutritionBasis(BaseModel):
    energy_kcal: float
    protein_g: float
    fat_g: float
    carbs_g: float

class DailyValue(BaseModel):
    energy_pct: float
    protein_pct: float
    fat_pct: float
    carbs_pct: float

class MacroDistribution(BaseModel):
    protein_pct: float
    fat_pct: float
    carbs_pct: float
    basis: Literal["calories"] = "calories"

class NutritionValue(BaseModel):
    serving_g: float = Field(..., description="Weight of one serving in grams")
    per_serving: NutritionBasis
    per_100g: Optional[NutritionBasis] = None
    percentage_daily_value: Optional[DailyValue] = None
    macro_distribution: Optional[MacroDistribution] = None
    note: str = "Nutrition values are AI estimates based on typical ingredients and cooking methods. Actual values may vary (±20–30%)."

    @model_validator(mode='after')
    def calculate_derived_values(self) -> 'NutritionValue':
        # 1. Constants
        DV_ENERGY = 2000
        DV_PROTEIN = 50
        DV_FAT = 78
        DV_CARBS = 275

        CAL_PER_G_PROTEIN = 4
        CAL_PER_G_CARBS = 4
        CAL_PER_G_FAT = 9

        # 2. Validation & Cleaning of Base Values
        # Ensure serving_g is reasonable
        if self.serving_g <= 0:
            self.serving_g = 100 # Fallback 

        ps = self.per_serving
        
        # 3. Calculate Per 100g
        # Factor = 100 / serving_g
        factor = 100.0 / self.serving_g

        def _fmt(val, decimals=1):
             return round(val, decimals)

        self.per_100g = NutritionBasis(
            energy_kcal=_fmt(ps.energy_kcal * factor, 1),
            protein_g=_fmt(ps.protein_g * factor, 1),
            fat_g=_fmt(ps.fat_g * factor, 1),
            carbs_g=_fmt(ps.carbs_g * factor, 1)
        )

        # 4. Calculate % Daily Value
        # Round to whole numbers
        self.percentage_daily_value = DailyValue(
            energy_pct=round((ps.energy_kcal / DV_ENERGY) * 100),
            protein_pct=round((ps.protein_g / DV_PROTEIN) * 100),
            fat_pct=round((ps.fat_g / DV_FAT) * 100),
            carbs_pct=round((ps.carbs_g / DV_CARBS) * 100)
        )

        # 5. Calculate Macro Distribution (Calories Basis)
        # Protein*4 + Carbs*4 + Fat*9
        p_cal = ps.protein_g * CAL_PER_G_PROTEIN
        c_cal = ps.carbs_g * CAL_PER_G_CARBS
        f_cal = ps.fat_g * CAL_PER_G_FAT
        
        total_macro_cal = p_cal + c_cal + f_cal
        
        if total_macro_cal > 0:
            self.macro_distribution = MacroDistribution(
                protein_pct=_fmt((p_cal / total_macro_cal) * 100, 1),
                fat_pct=_fmt((f_cal / total_macro_cal) * 100, 1),
                carbs_pct=_fmt((c_cal / total_macro_cal) * 100, 1)
            )
        else:
             self.macro_distribution = MacroDistribution(protein_pct=0, fat_pct=0, carbs_pct=0)

        # 6. Final Rounding of Base Values (Energy int, Macros 1 dec)
        # We do this LAST to ensure calculations above used higher precision
        ps.energy_kcal = round(ps.energy_kcal) # Integer
        ps.protein_g = _fmt(ps.protein_g, 1)
        ps.fat_g = _fmt(ps.fat_g, 1)
        ps.carbs_g = _fmt(ps.carbs_g, 1)
        
        # Also clean up per_100g energy to int
        if self.per_100g:
            self.per_100g.energy_kcal = round(self.per_100g.energy_kcal)

        return self

class Ingredient(BaseModel):
    item: str
    amount: Optional[float] = None
    unit: str = Field("", description="e.g. 'g', 'ml', or empty string for count")
    notes: Optional[str] = None

    @field_validator('amount', mode='before')
    @classmethod
    def convert_empty_to_none(cls, v: Any) -> Optional[float]:
        """Handle empty strings and None values for amount."""
        if v is None or v == "" or v == "null":
            return None
        try:
            return float(v)
        except (ValueError, TypeError):
            return None

    @field_validator('unit', mode='before')
    @classmethod
    def allow_none_as_empty(cls, v: Any) -> str:
        if v is None:
            return ""
        return str(v)

class RecipeMeta(BaseModel):
    language: str
    country: Optional[str] = None
    units: str
    difficulty: str

class Recipe(BaseModel):
    name: str
    description: str
    cooking_time: str = Field(..., description="e.g., '30 mins'")
    servings: int = Field(..., description="Number of total servings/portions produced")
    serving_size: str = Field(..., description="Weight or volume of one serving (e.g. '90g', '350ml')")
    ingredients: List[Ingredient]
    instructions: List[str]
    cooking_notes: List[str]
    nutrition_value: NutritionValue
    meta: RecipeMeta

    @field_validator('servings', mode='before')
    @classmethod
    def parse_servings(cls, v: Any) -> int:
        if isinstance(v, int):
            return v
        if isinstance(v, str):
            # Handle ranges like "8-10" -> 9
            if "-" in v:
                try:
                    parts = v.split("-")
                    import re
                    # Extract numbers from parts
                    p1 = re.search(r"\d+", parts[0])
                    p2 = re.search(r"\d+", parts[1])
                    if p1 and p2:
                        avg = (int(p1.group()) + int(p2.group())) / 2
                        return int(avg)
                except:
                    pass
            
            # Handle "4-6 servings" or "approx 8"
            import re
            match = re.search(r"(\d+)", v)
            if match:
                return int(match.group(1))
        return v

    @model_validator(mode='after')
    def validate_consistency(self) -> 'Recipe':
        # 1. Attempt to calculate Total Weight from Ingredients
        try:
            from app.services.units import convert_unit
        except ImportError:
            return self

        total_weight_g = 0.0
        convertible_count = 0
        
        for ing in self.ingredients:
            if ing.amount is None:
                continue
            
            try:
                res = convert_unit(ing.amount, ing.unit, ing.item, "metric")
                if res and res[1] == "g":
                    total_weight_g += res[0]
                    convertible_count += 1
                elif ing.unit in ["g", "gram", "grams"]:
                    total_weight_g += ing.amount
                    convertible_count += 1
                elif ing.unit in ["ml", "l"] and ing.item:
                    res = convert_unit(ing.amount, ing.unit, ing.item, "metric")
                    if res and res[1] == "g":
                         total_weight_g += res[0]
                         convertible_count += 1
            except:
                pass

        # 2. Sanity Check / Fallback
        # We generally trust the LLM's 'serving_g' because it accounts for cooking method (water absorption vs evaporation).
        # We only override if:
        #  a) We have good ingredient data (>0 converted), AND
        #  b) The LLM's value is wildly inconsistent with the raw ingredients.
        
        if convertible_count > 0 and total_weight_g > 10:
            raw_serving_g = total_weight_g / (self.servings or 1)
            current_g = self.nutrition_value.serving_g
            
            # Ratio of Cooked (LLM) to Raw (Calc)
            ratio = current_g / (raw_serving_g if raw_serving_g > 0 else 1)
            
            # Acceptable range: 0.5 (heavy shrinkage) to 3.0 (heavy absorption/soup)
            # If outside this range, the LLM likely hallucinated or failed math.
            if current_g <= 0 or ratio < 0.5 or ratio > 3.0:
                # Fallback to Raw Weight (Logic: Sum of parts is the best hard data we have)
                # We don't guess yield (0.9 vs 2.5) because we don't know the method. 
                # Raw weight is a safe, defensible fallback.
                self.nutrition_value.serving_g = raw_serving_g
                
                # Trigger recalculation
                self.nutrition_value.calculate_derived_values()

        # 3. Synchronize `serving_size` string
        # Format: "250g" (no decimals)
        g = int(self.nutrition_value.serving_g)
        self.serving_size = f"{g}g"

        return self

    @field_validator('instructions', 'cooking_notes', mode='before')
    @classmethod
    def clean_list_items(cls, v: Any) -> List[str]:
        if not isinstance(v, list):
            return v
        
        cleaned = []
        for item in v:
            if isinstance(item, str):
                cleaned.append(item)
            elif isinstance(item, dict):
                # Handle {"instruction": "..."} or {"note": "..."}
                # Just take the first string value we find
                found = False
                for val in item.values():
                    if isinstance(val, str):
                        cleaned.append(val)
                        found = True
                        break
                if not found:
                    pass # Skip empty/weird objects
            else:
                # Try stringify
                cleaned.append(str(item))
        return cleaned

class RecipeResponse(BaseModel):
    reasoning: Optional[str] = Field(None, description="Internal chain-of-thought to plan the response before generating checks. Use this to self-correct logic and chemistry.")
    type: Literal["recipe", "chat", "refusal"] = Field(..., description="Type of response")
    content: Optional[str] = Field(None, description="Text content for chat or refusal reason")
    recipe: Optional[Recipe] = Field(None, description="Recipe object if type is 'recipe'")

    @model_validator(mode='before')
    @classmethod
    def handle_content_types(cls, values: Any) -> Any:
        if isinstance(values, dict):
            # Check 'content' field
            c = values.get("content")
            if c and not isinstance(c, str):
                # If it's a dict, try to extract the actual text content
                if isinstance(c, dict):
                    # Common keys LLMs might use if they hallucinate a wrapper
                    for key in ["value", "text", "message", "response"]:
                        if key in c and isinstance(c[key], str):
                            values["content"] = c[key]
                            return values
                    
                    # Fallback: dump json if no known key found
                    import json
                    values["content"] = json.dumps(c, ensure_ascii=False)
                elif isinstance(c, list):
                     # If it's a list (e.g. lines), join them
                     if all(isinstance(x, str) for x in c):
                         values["content"] = "\n".join(c)
                     else:
                         import json
                         values["content"] = json.dumps(c, ensure_ascii=False)
                else:
                    values["content"] = str(c)
        return values
