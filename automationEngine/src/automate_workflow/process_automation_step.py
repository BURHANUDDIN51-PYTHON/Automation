import os
import json
import time
import asyncio
from dotenv import load_dotenv
from pathlib import Path
from typing import Dict, Any
from src.core.browser_utils import launch_browser_session, close_browser_session, take_screenshot, execute_action
from src.core.agentic_ai import AgenticAI


# ---------------------------------------------------------
# 1. Validation & Schema Setup (The Safety Pattern)
# ---------------------------------------------------------
HAS_PYDANTIC = False
input_schema = {}

# Load environment variables from the repo .env (if available) and obtain GOOGLE_API_KEY
google_api_key = None
    
repo_root = Path(__file__).resolve().parents[2]
env_path = repo_root / ".env"
load_dotenv(env_path)
google_api_key = os.environ.get("GOOGLE_API_KEY")

if not google_api_key:
    pass

agent = AgenticAI(api_key=google_api_key)

try:
    from pydantic import BaseModel, Field, ValidationError

    # A. Strict Pydantic Model
    class AutomationInput(BaseModel):
        prompt: str = Field(..., description="The user instructions")
        timestamp: str = Field(..., description="ISO 8601 timestamp")
        session_id: str = Field(..., description="Unique session identifier")

    # Generate JSON schema automatically from the model
    input_schema = AutomationInput.model_json_schema()
    HAS_PYDANTIC = True

except ImportError:
    # B. Fallback JSON Schema (Safety Block)
    # This runs if Pydantic is not installed
    input_schema = {
        "type": "object",
        "properties": {
            "prompt": {"type": "string"},
            "timestamp": {"type": "string"},
            "session_id": {"type": "string"}
        },
        "required": ["prompt", "timestamp", "session_id"]
    }
    HAS_PYDANTIC = False


# ---------------------------------------------------------
# 2. Motia Configuration
# ---------------------------------------------------------

config = {
    "name": "ProcessAutomation",
    "type": "event",
    "description": "Performing the automation process",
    "subscribes": ["process-automation"],
    "flows": ["automation-flow"],
    "emits": [],  # Empty as requested, typically implies end of flow or side-effects
    "input": input_schema
}


# ---------------------------------------------------------
# 3. Handler Function
# ---------------------------------------------------------

async def handler(event: Dict[str, Any], context):
    """
    Handles the automation process with robust input validation.
    """
    context.logger.info(f"Received ProcessAutomation Event", event)
    validated_data = {}

    # --- Step A: Validate Input ---
    try:
        if HAS_PYDANTIC:
            # Strict validation using Pydantic
            model = AutomationInput(**event)
            validated_data = model.model_dump()
        else:
            # Manual validation fallback
            missing = [k for k in ["prompt", "timestamp", "session_id"] if k not in event]
            if missing:
                raise ValueError(f"Missing required fields: {', '.join(missing)}")
            validated_data = event

    except Exception as e:
        # Catch validation errors early
        context.logger.error(f"Validation Failed: {str(e)}")
        return {
            "status": "error",
            "message": "Input validation failed",
            "details": str(e)
        }

    # --- Step B: Logic (Place your Automation Code Here) ---
    context.logger.info(
        f"Starting ProcessAutomation for Session: {validated_data['session_id']}",
        {"prompt": validated_data['prompt']}
    )
    
    # --- Set the state ---
    await context.state.set("workflow_sessions", validated_data['session_id'], {
            "session_id": validated_data['session_id'],
            "prompt": validated_data['prompt'],
            "timestamp": validated_data['timestamp'],
            "prev_result": None,
            "prev_action": None
        })
    
    MAX_RETRIES = 3
    retry_delay = 2  # Seconds to wait before trying again

    try:
        # Open the browser (The borowser launch step)
        for attempt in range(1, MAX_RETRIES + 1):
            playwright = None
            browser = None
            page = None
            
            try:
                context.logger.info(f"Attempt {attempt}/{MAX_RETRIES}: Launching browser...")
                playwright, browser, page = await launch_browser_session(headless=False)
                context.logger.info("Browser session launched successfully")
                await page.goto("https://google.com")
                break 
            except Exception as e:
                context.logger.error(f"Attempt {attempt} failed: {str(e)}")
                if attempt == MAX_RETRIES:
                    context.logger.error("All retry attempts exhausted.")
                    return {"status": "500", "message": "Browser failed to launch after 3 attempts"}
                await asyncio.sleep(retry_delay)
                
        # Looping Automation Steps (Till the task is done)        
        while True:
            # Take screenshot (The perception step)
            screenshot_blob = await take_screenshot(page, target_width=600)
            context.logger.info("Screenshot captured")
            
            prev_action_result = await context.state.get("workflow_sessions", validated_data['session_id'])

            # The thinking step (The AI step)
            decision = await agent.get_next_step(
                user_prompt=validated_data['prompt'],
                screenshot_blob=screenshot_blob,
                prev_action_result= f"prev_result: {prev_action_result}"
            )
            if isinstance(decision, dict) and decision.get("status") == "error": 

                context.logger.info("Exiting agent loop due to rate limit", {
                    "message": decision.get("message"),
                    "details": decision.get("details")
                })
                return {"status": "429", "message": "Rate limit exceeded, try again later"}
            
            context.logger.info(
                "Agent Decision Made",
                decision
            )
            
            # The exceution step (The action step)
            result = await execute_action(page, decision, context)
            context.logger.info("Action Executed", result)
            if result["status"] == "completed":
                context.logger.info("Automation task completed successfully.")
                return {
                    "status": "success",
                    "message": "Automation task completed successfully",
                    "session_id": validated_data['session_id']
                }
            
            await asyncio.sleep(1)  # Small wait to ensure any UI changes are settled
        
        
                
    except Exception as e:
        context.logger.error(f"Error during automation process: {str(e)}")

    finally:
        context.logger.info("Cleaning up browser session...")
        await close_browser_session(playwright, browser, page)
       
        


    return {
        "status": "success",
        "message": "Automation processed successfully",
        "session_id": validated_data['session_id']
    }