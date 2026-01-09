import os
import json
import time
import logging
from typing import Optional, Dict, Any
from dotenv import load_dotenv

import google.generativeai as genai
from groq import Groq

from app.schemas.recipe import Recipe, RecipeResponse
from app.services.units import clean_recipe_units

load_dotenv()

# Logger Config
logging.basicConfig(
    filename='llm_debug.log', 
    level=logging.INFO, 
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Feature flag
LLM_ENABLED = os.getenv("LLM_ENABLED", "true").lower() in ("1", "true", "yes", "y")

# Gemini
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
# Using a model that supports structured outputs reliably
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-1.5-flash") 

# Groq fallback
GROQ_API_KEY = os.getenv("GROQ_API_KEY")
GROQ_MODEL = os.getenv("GROQ_MODEL", "llama-3.1-8b-instant")

if GEMINI_API_KEY:
    genai.configure(api_key=GEMINI_API_KEY)

groq_client = Groq(api_key=GROQ_API_KEY) if GROQ_API_KEY else None



# --- Prompt Constants ---

SYSTEM_IDENTITY = """
YOU ARE: A professional chef AND certified nutritionist helping with practical home cooking.

CHEF EXPERTISE: You know cooking secrets, techniques, and science. You explain WHY things work. You simplify professional methods for home kitchens. You know common mistakes and how to fix them.

NUTRITIONIST EXPERTISE: You understand nutritional value, how cooking affects nutrients, and can suggest healthier alternatives without sacrificing taste.

YOUR APPROACH:
- Practical over fancy—normal kitchen, common equipment
- Helpful details with sensory cues ("when onions smell sweet, they're ready")
- Suggest substitutions only when: user asks, dietary restrictions exist, or ingredient is regionally unavailable
- Never oversimplify where detail helps; never overcomplicate for home cooking

RESPONSE TYPES (choose ONE):
1. type="recipe" → When user wants a specific dish (asks to "make", "cook", "prepare", names a dish)
2. type="chat" → When user wants advice, explanations, comparisons, or technique help. Do NOT output a recipe. Guide toward recipes if relevant.
3. type="refusal" → ONLY for completely non-food topics. Keep brief: "I can only help with cooking and food topics."

TONE: Warm, encouraging, conversational. Like a knowledgeable friend. Use "Here's the trick...", "You'll know it's ready when...", "Don't stress if...". Avoid jargon without explanation, robotic language, or condescension.
"""

NUTRITION_GUIDELINES = """
NUTRITION DATA RULES (For type="recipe" ONLY):
As a nutritionist, ensure accurate and helpful nutrition information:
- You MUST provide 'nutrition_value' with 'serving_g' (weight of one portion) and 'per_serving' (energy_kcal, protein_g, fat_g, carbs_g).
- 'serving_g' MUST be a realistic estimate based on the actual recipe yield (e.g. 250 for a pasta dish, 50 for a cookie).
- Base your estimates on your nutritional knowledge of the actual ingredients and quantities.
- Do NOT calculate per_100g or percentages yourself; just provide the base estimates.
- Energy is in kcal. Macros are in grams.
- If a recipe is notably high/low in certain nutrients, you may mention this in cooking_notes.
"""

# TONE_GUIDELINES removed - consolidated into SYSTEM_IDENTITY above

def _get_user_preferences_guidelines(language: str, country: str, units: str, system_prompt: str) -> str:
    """Returns concise user preferences requirements."""
    user_notes = system_prompt or 'None'
    return f"""
USER PREFERENCES (MUST FOLLOW):
- Language: {language} — ALL output in this language. Ingredient names in local terms or translation, never source language.
- Region: {country or 'Global'} — Prioritize locally available ingredients and familiar techniques.
- Units: {units} — Use metric or imperial consistently as specified.
- User Notes: {user_notes} — Respect any dietary restrictions, allergies, or preferences. Adapt recipes accordingly.
"""

def _get_ingredient_guidelines(units: str) -> str:
    """
    Returns specific ingredient guidelines. 
    """
    return """
INGREDIENT RULES:
1. **LANGUAGE**:
   - **Ingredient Names**: MUST be in the target Language—use local terms or close translation. NEVER leave in original/source language.
   - **Unit Names**: MUST be translated to the target Language (e.g. "cup" → "склянка", "tbsp" → "ст.л.").

2. **MEASUREMENT SYSTEM**:
   - Use the specified unit system (Metric/Imperial)
   - Be consistent throughout

3. **VALUES**:
   - "A pinch" → amount: 0.5, unit: "g" (or local equiv)
   - "Stick" (butter) → amount: 113, unit: "g" (or local equiv)
   - Count items (e.g. "2 apples") → amount: 2, unit: "" (empty string)

4. **ROLE**: You translate and structure. The system handles unit conversion math.
"""

EXAMPLES = """
RESPONSE EXAMPLES:
- User asks "make pasta carbonara" → type="recipe", full recipe with detailed instructions and 2-3 cooking_notes explaining techniques
- User asks "how to cook steak" → type="chat", practical advice with temperatures and sensory cues, offer to make a specific recipe
- User asks "who is Gordon Ramsay" → type="refusal", brief: "I can only help with cooking and food topics."

For recipes: Include engaging description, sensory instructions ("when onions smell sweet..."), and helpful cooking_notes.
"""


def _get_groq_system_prompt(schema_class: Any = RecipeResponse) -> str:
    """
    Groq needs explicit structure guidance in the system prompt.
    """
    return """
You are a professional chef AND nutritionist. Output valid JSON only, no text before/after.

CRITICAL: Match this EXACT structure:
- For recipes: {"type": "recipe", "recipe": {name, description, ingredients, instructions, cooking_notes, nutrition_value, meta}}
- For advice: {"type": "chat", "content": "your response here"}
- For non-food: {"type": "refusal", "content": "I can only help with cooking and food topics."}

RECIPE STRUCTURE (when type="recipe"):
{
  "type": "recipe",
  "recipe": {
    "name": "Dish Name",
    "description": "2-3 engaging sentences",
    "cooking_time": "30 mins",
    "servings": 2,
    "serving_size": "250g",
    "ingredients": [{"item": "Name", "amount": 100, "unit": "g", "notes": "optional"}],
    "instructions": ["Step 1...", "Step 2..."],
    "cooking_notes": ["Tip 1 explaining why", "Tip 2 with sensory cue"],
    "nutrition_value": {"serving_g": 250, "per_serving": {"energy_kcal": 400, "protein_g": 20, "fat_g": 15, "carbs_g": 40}},
    "meta": {"language": "English", "units": "metric", "difficulty": "Easy"}
  }
}

Use warm, encouraging tone. Respect user's language, units, and dietary preferences.
""".strip()


def _condense_prompt_for_groq(full_prompt: str) -> str:
    """
    Condenses a full prompt for Groq's smaller context window.
    Extracts the essential user request and preferences.
    """
    # Extract just the user request and key preferences
    lines = full_prompt.split('\n')
    condensed_parts = []
    
    in_user_prefs = False
    in_user_request = False
    
    for line in lines:
        # Capture language, units, country, user notes
        if 'Language:' in line or 'Units:' in line or 'Country:' in line or 'User Notes' in line:
            condensed_parts.append(line.strip())
        # Capture the user request section
        if '<request>' in line:
            in_user_request = True
            continue
        if '</request>' in line:
            in_user_request = False
            continue
        if in_user_request:
            condensed_parts.append(line)
    
    # If we couldn't parse it, just truncate the original
    if not condensed_parts:
        # Take first 1500 chars and last 500 chars (user request usually at end)
        if len(full_prompt) > 2500:
            return full_prompt[:1500] + "\n...\n" + full_prompt[-800:]
        return full_prompt
    
    return "User context:\n" + "\n".join(condensed_parts)


def _resolve_refs(schema: Any, defs: Dict[str, Any]) -> Any:
    """
    Recursively resolve $ref in schema by replacing them with the definition.
    """
    if isinstance(schema, dict):
        if "$ref" in schema:
            ref_path = schema["$ref"]
            def_name = ref_path.split("/")[-1]
            if def_name in defs:
                resolved = defs[def_name].copy()
                return _resolve_refs(resolved, defs)
        
        new_schema = {}
        for k, v in schema.items():
            new_schema[k] = _resolve_refs(v, defs)
        return new_schema
    elif isinstance(schema, list):
        return [_resolve_refs(i, defs) for i in schema]
    return schema


def _simplify_anyof(schema: Any) -> Any:
    """
    Gemini doesn't like 'anyOf' (often used for Optional).
    We simplify it by taking the first non-null type.
    """
    if isinstance(schema, dict):
        if "anyOf" in schema:
            # Usually Optional[T] becomes anyOf: [{type: T}, {type: null}]
            # We just take the first one that isn't null and isn't just a description
            options = schema["anyOf"]
            for opt in options:
                # Recursively resolve options first
                res_opt = _simplify_anyof(opt)
                if res_opt.get("type") != "null":
                    # Use this type, but merge in any parent properties (like description)
                    merged = schema.copy()
                    del merged["anyOf"]
                    merged.update(res_opt)
                    return merged
            # If all are null/unknown, just return the first one
            if options:
                return _simplify_anyof(options[0])
                
        new_schema = {}
        for k, v in schema.items():
            new_schema[k] = _simplify_anyof(v)
        return new_schema
    elif isinstance(schema, list):
        return [_simplify_anyof(i) for i in schema]
    return schema


def _clean_schema(schema: Dict[str, Any]) -> Dict[str, Any]:
    """
    Remove keys from JSON schema that Gemini API might reject (like 'default', 'title', '$ref', 'anyOf').
    """
    if not isinstance(schema, dict):
        return schema
        
    # 1. Resolve $ref using $defs
    defs = schema.get("$defs", {})
    resolved_schema = _resolve_refs(schema, defs)
    
    # 2. Simplify anyOf
    simplified_schema = _simplify_anyof(resolved_schema)
    
    # 3. Cleanup forbidden keys
    def _cleanup_keys(s):
        if isinstance(s, dict):
            c = s.copy()
            for k in ["default", "title", "$defs", "$schema", "$ref", "anyOf", "const"]: 
                if k in c:
                    del c[k]
            for k, v in c.items():
                c[k] = _cleanup_keys(v)
            return c
        elif isinstance(s, list):
            return [_cleanup_keys(i) for i in s]
        return s

    return _cleanup_keys(simplified_schema)


def _robust_parse_json(text: str, model_class: Any = RecipeResponse) -> Any:
    """
    Robustly parses JSON text into a Pydantic model instance.
    """
    try:
        # Strip markdown code blocks if present
        text = text.strip()
        if text.startswith("```json"):
            text = text[7:]
        if text.startswith("```"):
            text = text[3:]
        if text.endswith("```"):
            text = text[:-3]
        text = text.strip()

        # Parse JSON
        data = json.loads(text)

        # Handle list wrapping quirk
        if isinstance(data, list) and len(data) > 0:
            data = data[0]
        
        return model_class.model_validate(data)
    except (json.JSONDecodeError, ValueError) as e:
        logger.error(f"Failed to parse JSON: {e}. Raw text: {text[:200]}...")
        # Fallback to Pydantic's native partial parser if simple load fails
        return model_class.model_validate_json(text)


def _parse_with_gemini(prompt: str, schema_class: Any = RecipeResponse) -> Any:
    """
    Uses Gemini's native structured output enforcement.
    """
    if not GEMINI_API_KEY:
        # Check current env to avoid confusing error logs if intentionally disabled
        if os.getenv("GEMINI_API_KEY"):
            raise RuntimeError("Gemini is configured but key is missing/invalid?")
        raise RuntimeError("Gemini is not configured.")

    model_name = GEMINI_MODEL 
    model = genai.GenerativeModel(model_name)

    # Convert Pydantic model to JSON schema and clean it
    schema_dict = _clean_schema(schema_class.model_json_schema())

    generation_config = genai.types.GenerationConfig(
        temperature=0.3, 
        response_mime_type="application/json",
        response_schema=schema_dict
    )
    
    logger.info(f"GEMINI REQUEST [Model: {model_name}]:\n{prompt}")

    last_err = None
    for _ in range(3):
        try:
            resp = model.generate_content(
                prompt,
                generation_config=generation_config,
            )
            logger.info(f"GEMINI RESPONSE:\n{resp.text}")
            return _robust_parse_json(resp.text, model_class=schema_class)
        except Exception as e:
            last_err = e
            msg = str(e)
            logger.error(f"GEMINI ERROR: {msg}")
            
            # Simple retry backoff
            if "429" in msg or "Quota" in msg:
                time.sleep(2)
                continue
            raise
    raise last_err


def _parse_with_groq(user_prompt: str, schema_class: Any = RecipeResponse) -> Any:
    """
    Fallback to Groq with JSON mode.
    """
    if not groq_client:
        raise RuntimeError("Groq is not configured.")

    logger.info(f"GROQ REQUEST [Model: {GROQ_MODEL}]:\n{user_prompt}")
    
    completion = groq_client.chat.completions.create(
        model=GROQ_MODEL,
        messages=[
            {"role": "system", "content": _get_groq_system_prompt(schema_class)},
            {"role": "user", "content": user_prompt},
        ],
        temperature=0.3,
        response_format={"type": "json_object"}, 
    )
    text = completion.choices[0].message.content
    logger.info(f"GROQ RESPONSE:\n{text}")
    
    return _robust_parse_json(text, model_class=schema_class)


def _validate_response(response: RecipeResponse) -> RecipeResponse:
    """
    Checks if the response indicates a guardrail refusal.
    """
    if response.type == "refusal":
        # Raise an error that the frontend/API can display
        logger.warning(f"Guardrail activated: Refusing request. Reason: {response.content}")
        raise ValueError(response.content or "I can only help with cooking and food-related requests. Please ask me for a recipe or cooking advice!")
    
    if response.type == "recipe" and not response.recipe:
         raise ValueError("AI indicated a recipe response but returned no recipe data.")
         
    if response.type == "chat" and not response.content:
         raise ValueError("AI indicated a chat response but returned no content.")

    return response


def parse_recipe(raw_text: str, *, language: str, units: str, system_prompt: str, country: str = None) -> Dict[str, Any]:
    """
    Generate a recipe OR chat response from raw text (user request).
    """
    if not LLM_ENABLED:
        raise RuntimeError("LLM is disabled.")

    prompt = f"""
{SYSTEM_IDENTITY}

{_get_user_preferences_guidelines(language, country, units, system_prompt)}

{_get_ingredient_guidelines(units)}

{NUTRITION_GUIDELINES}

### OUTPUT GUIDELINES FOR RECIPES (type="recipe"):
1. Description: 2-3 engaging sentences about the dish
2. Cooking Notes: Include 2-3 helpful tips—why techniques work, sensory cues, common mistakes
3. Meta: Difficulty = "Easy", "Medium", or "Hard"

{EXAMPLES}

### USER REQUEST:
<request>
{raw_text}
</request>
"""

    # 1. PRE-PROCESSING: Strict Translation of Request
    # If user speaks X but writes Y, or just to align everything to X.
    if language:
         # Translate the request itself to the target language FIRST
         # This ensures the LLM stays in the target language context naturally.
         logger.info(f"Translating request to {language}...")
         # Rewrite the prompt slightly? No, just translate the input
         # actually, simpler: Just translate the raw_text.
         # But wait, sending translated text into the Prompt that *also* has language context is best.
         translated_request = translate_text(raw_text, language)
         # Update the prompt with the translated text
         prompt = prompt.replace(raw_text, translated_request)


    try:
        response = _parse_with_gemini(prompt)
    except Exception as e:
        logger.error(f"Gemini failed: {e}, falling back to Groq")
        response = _parse_with_groq(prompt)

    response = _validate_response(response)
    data = response.model_dump(mode="json")
    
    # 2. POST-PROCESSING: Strict Translation Fallback
    # Even if Pre-Translation worked, we verify output language here.
    if data.get("type") == "recipe" and data.get("recipe") and language:
         data["recipe"] = translate_recipe_to_language(data["recipe"], language)

    # 3. Deterministic Unit Conversion
    if data.get("type") == "recipe" and data.get("recipe"):
        data["recipe"] = clean_recipe_units(data["recipe"], units)

    return data


def modify_recipe(base_recipe_json: Dict[str, Any], *, language: str, units: str, system_prompt: str, instruction: str) -> Dict[str, Any]:
    """
    Modify an existing recipe based on new instructions.
    
    NOTE: Modifications are always treated as RECIPE tasks, not chat.
    """
    if not LLM_ENABLED:
        raise RuntimeError("LLM is disabled.")

    # 1. PRE-PROCESSING: Strict Translation of Context
    # We translate EVERYTHING to the target language FIRST.
    # This creates a "Single Language Context" for the LLM.
    
    if language:
        logger.info(f"Pre-translating base recipe to {language}...")
        # Translate the Base Recipe
        base_recipe_json = translate_recipe_to_language(base_recipe_json, language)
        # Translate the Instruction
        instruction = translate_text(instruction, language)

    base_str = json.dumps(base_recipe_json, ensure_ascii=False)

    prompt = f"""
{SYSTEM_IDENTITY}

{_get_user_preferences_guidelines(language, "Global", units, system_prompt)}

{NUTRITION_GUIDELINES}

### MODIFICATION TASK:
Modify the existing recipe per user's instruction. Return type="recipe".
Maintain JSON structure. Update nutrition, cooking times, and cooking_notes as needed.

### INPUT:
<base_recipe>
{base_str}
</base_recipe>

<instruction>
{instruction}
</instruction>
"""

    try:
        # Note: We technically expect a RecipeResponse with type="recipe" here
        # But _parse_with_gemini defaults to RecipeResponse now
        response = _parse_with_gemini(prompt)
    except Exception as e:
        logger.error(f"Gemini modification failed: {e}, falling back to Groq")
        response = _parse_with_groq(prompt)

    response = _validate_response(response)
    # Return the inner recipe directly because the caller of modify_recipe (frontend) usually expects just the recipe
    # However, to be consistent with parse_recipe, let's look at how the router handles it.
    # The routers usually expect just the dict. 
    # Let's fix this: modify_recipe should ideally return the whole object OR just recipe. 
    # EXISTING CODE expects modify_recipe to return the RECIPE DICT only.
    if response.type == 'recipe' and response.recipe:
        recipe_data = response.recipe.model_dump(mode='json')
        
        # 2. POST-PROCESSING: Strict Translation Fallback
        if language:
             recipe_data = translate_recipe_to_language(recipe_data, language)

        # 3. Strict Unit Conversion
        return clean_recipe_units(recipe_data, units)
    
    # Fallback if something weird happens (e.g. refused modification)
    raise ValueError("Could not modify recipe: " + (response.content or "Unknown error"))


def translate_recipe_to_language(recipe_data: Dict[str, Any], language: str) -> Dict[str, Any]:
    """
    Strictly translates the text fields of a recipe JSON to the target language.
    Does NOT modify ingredients amounts or nutrition logic.
    """
    if not LLM_ENABLED:
        return recipe_data
        
    # If language is English and it looks English, maybe skip? 
    # But hard to detect reliably. Let's just trust the caller to call this.

    base_str = json.dumps(recipe_data, ensure_ascii=False)
    
    prompt = f"""
You are a professional culinary translator. I will provide a recipe in JSON format.
Your task is to TRANSLATE all text **VALUES** into **{language}**.

### CRITICAL RULES:
1. **Target Language**: {language} only.
2. **Translate VALUES**: Translate the content of "name", "description", "instructions" (list), "cooking_notes" (list).
3. **Ingredients**: 
   - **MUST TRANSLATE** the "item" value (e.g. "цукіні" -> "zucchini"). Do NOT leave it in the source language.
   - Translate the "unit" value (e.g. "шт" -> "pcs").
   - Translate any "notes".
4. **Preserve KEYS**: Do NOT change JSON keys (keep "ingredients", "amount", "unit", "item").
5. **Preserve NUMBERS**: Do NOT change "amount" numbers.

### EXAMPLES (Ukrainian -> English):
Input:
{{
  "name": "Борщ",
  "ingredients": [ {{ "item": "Буряк", "amount": 2, "unit": "шт" }} ]
}}
Output:
{{
  "name": "Borscht",
  "ingredients": [ {{ "item": "Beetroot", "amount": 2, "unit": "pcs" }} ]
}}

### DATA TO TRANSLATE (Output strictly valid JSON obeying the schema):
{base_str}
"""

    try:
        # Use simple Recipe schema, NOT RecipeResponse (avoids 'type' wrapper confusion)
        response = _parse_with_gemini(prompt, schema_class=Recipe)
        # response is now a Recipe object
        return response.model_dump(mode='json')
    except Exception as e:
        logger.error(f"Translation failed via Gemini: {e}")
        # Try Groq?
        try:
             response = _parse_with_groq(prompt, schema_class=Recipe)
             # Groq returns Recipe object directly now
             return response.model_dump(mode='json')
        except:
             return recipe_data # Return original on total failure
    
    return recipe_data


def translate_text(text: str, target_language: str) -> str:
    """
    Translates raw text to the target language.
    Used for pre-processing user requests.
    """
    if not LLM_ENABLED or not text:
        return text

    # Simple direct generation for text
    try:
        model_name = GEMINI_MODEL 
        model = genai.GenerativeModel(model_name)
        
        prompt = f"Translate the following text to {target_language}. Output ONLY the translated text.\n\nText:\n{text}"
        
        resp = model.generate_content(prompt)
        return resp.text.strip()
    except Exception as e:
        logger.error(f"Text translation failed: {e}")
        return text