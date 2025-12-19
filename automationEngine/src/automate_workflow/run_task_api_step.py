import os
from datetime import datetime, timezone
from typing import Optional
from uuid import uuid4

# -----------------------------
# 1. Input/Output Models (Conditional)
# -----------------------------
try:
    from pydantic import BaseModel, Field

    class RunTaskRequest(BaseModel):
        prompt: str 

    class RunTaskResponse(BaseModel):
        status: str
        message: str
        flow: str
        timestamp: str

    # Generate schema from Pydantic if available
    response_schema = {
        200: RunTaskResponse.model_json_schema()
    }
    HAS_PYDANTIC = True

except ImportError:
    # Fallback: Define JSON schema manually if Pydantic is missing
    response_schema = {
        200: {
            "type": "object",
            "properties": {
                "status": {"type": "string"},
                "message": {"type": "string"},
                "flow": {"type": "string"},
                "timestamp": {"type": "string"}
            },
            "required": ["status", "message", "flow", "timestamp"]
        }
    }
    HAS_PYDANTIC = False


# -----------------------------
# 2. Motia Config
# -----------------------------

config = {
    "name": "RunAutomationAPI",
    "type": "api",
    "path": "/run-task",
    "method": "POST",
    "description": "Receives a user prompt and starts browser automation workflow",
    "emits": ["process-automation"],
    "flows": ["automation-flow"],
    "responseSchema": response_schema
}


# -----------------------------
# 3. Handler Function
# -----------------------------

async def handler(req, context):
    """
    Entry point for automation requests.
    Handles input validation with or without Pydantic.
    """
    body = req.get("body", {})
    timestamp = datetime.now(timezone.utc).isoformat()
    prompt = ""
    session_id = str(uuid4())[:8]

    # --- Validation Logic ---
    if HAS_PYDANTIC:
        # Use Pydantic for strict validation
        try:
            request_data = RunTaskRequest(**body)
            prompt = request_data.prompt
        except Exception as e:
            return {"status": 400, "body": {"error": str(e)}}
    else:
        # Fallback: Manual validation
        prompt = body.get("prompt")
        if not prompt:
            return {
                "status": 400, 
                "body": {"error": "Field 'prompt' is required"}
            }

    # --- Logging ---
    context.logger.info(
        "Automation request received",
        {
            "prompt": prompt,
            "flow": "automation-flow",
            "timestamp": timestamp
        }
    )


    # --- Event Emission ---
    await context.emit({
        "topic": "process-automation",
        "data": {
            "prompt": prompt,
            "timestamp": timestamp,
            "session_id": session_id
        }
        
    })

    return {
        "status": 200,
        "body": {
            "status": "accepted",
            "message": "Automation workflow started",
            "flow": "automation-flow",
            "timestamp": timestamp
        }
    }