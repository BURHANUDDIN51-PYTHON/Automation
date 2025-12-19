from playwright.async_api import async_playwright
from PIL import Image
import io
import base64
import asyncio
from src.core.agentic_ai import AgentAction, ActionType # Import your Pydantic models


async def launch_browser_session(headless=False):
    """
    Launches a Chromium browser and returns the necessary objects.
    
    Args:
        headless (bool): Run without UI if True (good for production).
                         Set False to see the bot work (good for debugging).
    
    Returns:
        tuple: (playwright_instance, browser, page)
    """
    # 1. Start the Playwright driver
    playwright = await async_playwright().start()
    
    # 2. Launch the Browser (Chromium is best for general web automation)
    # args=['--start-maximized'] is often useful if you want full screen
    browser = await playwright.chromium.launch(headless=headless)
    
    # 3. Create a Context (Separate session with its own cookies/cache)
    # Setting viewport is critical for AI Vision consistency
    context = await browser.new_context(viewport={"width": 1280, "height": 720})
    
    # 4. Open a new tab (Page)
    page = await context.new_page()
    
    return playwright, browser, page


# file: core/browser_utils.py

async def close_browser_session(playwright, browser, page):
    """
    Safely closes the browser session animport io
import base64

    from PIL import Imaged stops the Playwright driver.
    """
    try:
        # 1. Close the Page (Tab)
        if page:
            await page.close()
            
        # 2. Close the Browser (Application)
        if browser:
            await browser.close()
            
        # 3. Stop the Driver (The backend process)
        if playwright:
            await playwright.stop()
            
    except Exception as e:
        print(f"Error during browser cleanup: {str(e)}")
        


async def take_screenshot(page, target_width=800):
    """
    Captures a screenshot and resizes it to save AI tokens.
    
    Args:
        page: The Playwright page object
        target_width: The width to resize to (default 800px is a good balance)
        
    Returns:
        dict: The formatted blob for Gemini/LLMs {"mime_type":..., "data":...}
    """
    
    # 1. Capture as JPEG (Smaller than PNG)
    # We take full resolution first to capture the desktop layout properly
    screenshot_bytes = await page.screenshot(type='jpeg', quality=70)

    # 2. Resize logic (The Token Saver)
    image = Image.open(io.BytesIO(screenshot_bytes))
    
    # Calculate height to maintain aspect ratio
    aspect_ratio = image.height / image.width
    target_height = int(target_width * aspect_ratio)
    
    # Resize the image
    image = image.resize((target_width, target_height), Image.Resampling.LANCZOS)
    
    # Save back to bytes
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=70)
    final_bytes = buffer.getvalue()
  

    # 3. Format for Gemini API
    return {
        "mime_type": "image/jpeg",
        "data": base64.b64encode(final_bytes).decode("utf-8")
    }
    
    
    


async def execute_action(page, decision: AgentAction, context):
    """
    Executes the action decided by the AI on the Playwright page.
    
    Args:
        page: The active Playwright Page object.
        decision (AgentAction): The Pydantic model containing the AI's decision.
        context: The Motia context object for logging.
        
    Returns:
        dict: Result status and message.
    """
    action_type = decision.action
    
    context.logger.info("Executing action",{
        "Executing": {action_type},
        "Reason": {decision.reason}})

    try:
        # -------------------------------------------------------
        # CASE 1: CLICK (x, y)
        # -------------------------------------------------------
        if action_type == ActionType.CLICK:
            if decision.x is not None and decision.y is not None:
                # Move mouse to give visual feedback (optional but helpful)
                await page.mouse.move(decision.x, decision.y)
                await page.mouse.click(decision.x, decision.y)
                await asyncio.sleep(1)  # Small wait to allow any UI changes
                return {"status": "success", "message": f"Clicked at ({decision.x}, {decision.y})"}
            else:
                raise ValueError("Action is CLICK but x/y coordinates are missing")

        # -------------------------------------------------------
        # CASE 2: TYPE (x, y, text)
        # -------------------------------------------------------
        elif action_type == ActionType.TYPE:
            if decision.text is None:
                 raise ValueError("Action is TYPE but text is missing")
            
            # If coordinates are provided, click first to focus!
            if decision.x is not None and decision.y is not None:
                await page.mouse.click(decision.x, decision.y)
                # Small wait to ensure focus registers
                await asyncio.sleep(0.5) 
            
            await page.keyboard.type(decision.text)
            await page.keyboard.press("Enter") # Usually good to hit Enter after typing
            return {"status": "success", "message": f"Typed '{decision.text}'"}

        # -------------------------------------------------------
        # CASE 3: SCROLL (direction)
        # -------------------------------------------------------
        elif action_type == ActionType.SCROLL:
            # Playwright uses mouse.wheel(delta_x, delta_y)
            # Positive Y = Scroll Down, Negative Y = Scroll Up
            scroll_amount = 500
            
            if decision.direction == "up":
                await page.mouse.wheel(0, -scroll_amount)
            else:
                # Default to down if missing or "down"
                await page.mouse.wheel(0, scroll_amount)
                
            await asyncio.sleep(1) # Wait for scroll animation
            return {"status": "success", "message": f"Scrolled {decision.direction or 'down'}"}

        # -------------------------------------------------------
        # CASE 4: WAIT (ms)
        # -------------------------------------------------------
        elif action_type == ActionType.WAIT:
            wait_time = decision.ms or 2000 # Default to 2s if missing
            context.logger.info(f"Waiting for {wait_time}ms...")
            await page.wait_for_timeout(wait_time)
            return {"status": "success", "message": f"Waited {wait_time}ms"}

        # -------------------------------------------------------
        # CASE 5: DONE
        # -------------------------------------------------------
        elif action_type == ActionType.DONE:
            context.logger.info("AI has marked the task as COMPLETE.")
            return {"status": "completed", "message": "Task completed successfully"}

        # -------------------------------------------------------
        # FALLBACK
        # -------------------------------------------------------
        else:
            return {"status": "skipped", "message": f"Unknown action type: {action_type}"}

    except Exception as e:
        context.logger.error(f"Execution Error: {str(e)}")
        return {"status": "error", "message": str(e)}