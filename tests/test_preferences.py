import unittest
from unittest.mock import patch, MagicMock, ANY
from app.services.llm import parse_recipe, modify_recipe

from app.schemas.recipe import Recipe

class TestPreferenceArchitecture(unittest.TestCase):
    
    @patch('app.services.llm._parse_with_gemini')
    @patch('app.services.llm.translate_recipe_to_language')
    @patch('app.services.llm.translate_text')
    @patch('app.services.llm.clean_recipe_units')
    @patch('app.services.llm.LLM_ENABLED', True)
    def test_parse_recipe_context_prompt(self, mock_clean, mock_translate_text, mock_translate_recipe, mock_llm):
        """Verify parse_recipe pre-translates the request."""
        # Setup
        mock_response = MagicMock()
        mock_response.type = "recipe"
        mock_response.model_dump.return_value = {
            "type": "recipe",
            "recipe": {"name": "Test"}
        }
        mock_llm.return_value = mock_response
        mock_translate_text.return_value = "Test request translated"
        mock_translate_recipe.return_value = {"name": "Test Translated"}
        
        # Execute
        parse_recipe("Original request", language="Ukrainian", units="metric", system_prompt="Avoid Gluten", country="Singapore")
        
        # Verify Pipeline Order
        # 1. translate_text called first
        mock_translate_text.assert_called_with("Original request", "Ukrainian")
        
        # 2. Find the Generation Prompt (it's one of the LLM calls)
        generation_prompt = None
        for call in mock_llm.call_args_list:
            arg0 = call[0][0]
            if "### USER PREFERENCES (STRICT):" in arg0:
                generation_prompt = arg0
                break
        
        self.assertIsNotNone(generation_prompt, "Generation prompt not found in LLM calls")
        self.assertIn("Test request translated", generation_prompt)
        
        # 3. Clean called last with TRANSLATED result (Post-Processing)
        mock_clean.assert_called_with({"name": "Test Translated"}, "metric")

    @patch('app.services.llm._parse_with_gemini')
    @patch('app.services.llm.translate_recipe_to_language')
    @patch('app.services.llm.translate_text')
    @patch('app.services.llm.clean_recipe_units')
    @patch('app.services.llm.LLM_ENABLED', True)
    def test_modify_recipe_translation_flow(self, mock_clean, mock_translate_text, mock_translate_recipe, mock_llm):
        """Verify modify_recipe uses Sandwich Strategy (Pre AND Post translation)."""
        # Setup
        mock_response = MagicMock()
        mock_response.type = "recipe"
        mock_response.recipe.model_dump.return_value = {"name": "Modified"}
        mock_llm.return_value = mock_response
        
        # Mocks
        mock_translate_recipe.side_effect = [{"name": "Base Translated"}, {"name": "Result Translated"}]
        mock_translate_text.return_value = "Instruction Translated"
        
        # Execute
        modify_recipe({"name": "Base"}, language="French", units="imperial", system_prompt="", instruction="Make it spicy")
        
        # Should be called twice (Pre + Post)
        self.assertEqual(mock_translate_recipe.call_count, 2)
        
        # Call 1: Pre-process Base
        mock_translate_recipe.assert_any_call({"name": "Base"}, "French")
        
        # Call 2: Post-process Result (Inner dict only)
        mock_translate_recipe.assert_any_call({"name": "Modified"}, "French")
        
        mock_translate_text.assert_called_with("Make it spicy", "French")

    @patch('app.services.llm._parse_with_gemini')
    @patch('app.services.llm.LLM_ENABLED', True)
    def test_translate_recipe_schema_usage(self, mock_llm):
        """Verify translate_recipe_to_language uses strict Recipe schema."""
        from app.services.llm import translate_recipe_to_language
        
        # Setup
        mock_response = MagicMock()
        # It yields a Recipe object now, not response
        mock_response.model_dump.return_value = {"name": "Translated"}
        mock_llm.return_value = mock_response
        
        # Execute
        translate_recipe_to_language({"name": "Original"}, "English")
        
        # Verify
        mock_llm.assert_called_once()
        args, kwargs = mock_llm.call_args
        
        # Check schema_class kwarg
        self.assertIn('schema_class', kwargs)
        self.assertEqual(kwargs['schema_class'], Recipe)
        
        # Check prompt does NOT contain "type" wrapper request
        prompt = args[0]
        self.assertNotIn('with type="recipe"', prompt)
        self.assertIn('strictly valid JSON obeying the schema', prompt)

if __name__ == '__main__':
    unittest.main()
