import os
import typing
import base64
from enum import Enum
from typing import Optional, List, Dict, Any
from google import genai
from google.genai import types
from pydantic import BaseModel, Field


# ---------------------------------------------------------
# 1. Data Models (The Schema)
# ---------------------------------------------------------

class ActionType(str, Enum):
    CLICK = "click"
    SCROLL = "scroll"
    TYPE = "type"
    WAIT = "wait"
    DONE = "done"

class AgentAction(BaseModel):
    action: ActionType = Field(..., description="The specific action to take")
    
    # Coordinates for CLICK
    x: Optional[int] = Field(None, description="X coordinate for click events")
    y: Optional[int] = Field(None, description="Y coordinate for click events")
    
    # Text for TYPE
    text: Optional[str] = Field(None, description="Text to type into a field")
    
    # Direction for SCROLL
    direction: Optional[str] = Field(None, description="'up' or 'down'")
    
    # Time for WAIT
    ms: Optional[int] = Field(None, description="Milliseconds to wait")
    
    confidence: float = Field(..., description="Confidence score between 0.0 and 1.0")
    reason: str = Field(..., description="Reasoning for this action. Also serves as context for the next step.")


# ---------------------------------------------------------
# 2. The Agent Class
# ---------------------------------------------------------

class AgenticAI:
    def __init__(self, api_key: str = None, model_name: str = "gemini-2.5-flash"):
        """
        Initializes the Gemini Vision Agent.
        
        Args:
            api_key: Gemini API Key. If None, looks for GOOGLE_API_KEY env var.
            model_name: Defaults to 'gemini-1.5-flash' for speed/cost balance.
        """
        key = api_key or os.environ.get("GOOGLE_API_KEY")
        if not key:
            raise ValueError("Google API Key is required for AgenticAI")
            
        self.client = genai.Client(api_key=key)
        self.model_name = model_name
        
        # Configure the model to ALWAYS return JSON matching our Schema
        self.config = types.GenerateContentConfig(
        response_mime_type="application/json",
        response_schema=AgentAction,  # Pydantic model passed directly
        temperature=0.4,
    )
        
        # We keep a localized history of the "Thinking" process
        self.history_context = []

    async def get_next_step(
        self, 
        user_prompt: str, 
        screenshot_blob: Dict[str, str], 
        prev_action_result: str = None,
        
    ) -> AgentAction:
        """
        Analyzes the screenshot and history to decide the next browser action.
        
        Args:
            user_prompt: The high-level goal (e.g., "Search for X")
            screenshot_blob: {"mime_type": "image/jpeg", "data": "base64..."}
            prev_action_result: The output of the PREVIOUS action (e.g., "Clicked button")
        
        Returns:
            AgentAction: The structured decision.
        """
        
        # 1. Build the Dynamic Prompt
        # We feed the model the history so it knows what it just did.
        context_str = "\n".join(self.history_context[-5:]) # Keep last 5 steps
        
        system_instruction = f"""
        You are an autonomous browser agent.
        GOAL: {user_prompt}
        
        HISTORY (What you have done so far):
        {context_str}
        
        PREVIOUS ACTION RESULT: {prev_action_result or "None (Starting now)"}
        
        INSTRUCTIONS:
        1. Analyze the provided screenshot strictly.
        2. Determine the SINGLE next step to achieve the goal.
        3. If you need to click, estimate the [x, y] coordinates based on the image elements.
        4. If the page is loading or you just clicked a link, use 'wait'.
        5. If the goal is achieved, use 'done'.
        6. Provide a 'reason' that explains why you chose this, which helps you remember for the next step.
        """

        # 2. Call Gemini (Vision + Text)
        try:
            image_bytes = base64.b64decode(screenshot_blob["data"])
            
            image_part = types.Part.from_bytes(
                data=image_bytes,
                mime_type=screenshot_blob["mime_type"]
            )
            
        
            # Call the model via the Client
            response = await self.client.aio.models.generate_content(
                model=self.model_name,
                contents=[
                    system_instruction, # Text part
                    image_part          # Image part
                ],
                config=self.config      # Pass the config we defined in __init__
            )
            
            # 3. Parse and Store Context
            if response.parsed:
                action_data = response.parsed
            else:
                # Fallback in case parsing didn't happen automatically
                action_data = AgentAction.model_validate_json(response.text)
            
            # Update internal history for the next iteration
            self.history_context.append(f"Step: {action_data.action} | Reason: {action_data.reason}")
            
            return action_data

        except Exception as e:
            # Fallback for API errors
            print(f"AgenticAI Error: {e}")
            return AgentAction(
                action=ActionType.WAIT,
                confidence=0.0,
                reason=f"Error generating action: {str(e)}",
                ms=2000
            )

    def clear_history(self):
        """Resets the agent's memory for a new session."""
        self.history_context = []