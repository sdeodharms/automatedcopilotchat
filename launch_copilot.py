"""
Automated M365 Copilot - Researcher Agent Prompt Script
========================================================
Opens Microsoft 365 Copilot via Edge (using your existing profile/session),
navigates to the Researcher agent, and submits a prompt to get today's
updates, tasks, and meetings.

The M365 Copilot "local app" is Edge WebView2 rendering the same web page,
so this script accesses the identical interface with full DOM automation.

Usage:
    python launch_copilot.py                       # Run the automation
    python launch_copilot.py --prompt "My prompt"  # Custom prompt
    python launch_copilot.py --setup                # Register scheduled task (10 min after login)
    python launch_copilot.py --uninstall            # Remove the scheduled task
"""

import sys
import time
import argparse
import logging
import shutil
import os
import subprocess

# ─── Auto-install dependencies ──────────────────────────────────────────────────

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))


def ensure_dependencies():
    """Check and install required Python packages automatically."""
    required = ["playwright"]
    missing = []
    for pkg in required:
        try:
            __import__(pkg)
        except ImportError:
            missing.append(pkg)

    if missing:
        print(f"Installing missing dependencies: {', '.join(missing)} ...")
        subprocess.check_call(
            [sys.executable, "-m", "pip", "install", "--user", "--quiet"] + missing
        )
        print("Dependencies installed successfully.")


ensure_dependencies()

from playwright.sync_api import sync_playwright, TimeoutError as PWTimeoutError

# ─── Configuration ──────────────────────────────────────────────────────────────

COPILOT_URL = "https://m365.cloud.microsoft/chat"
PROMPT_TEXT = "Show today's updates, tasks and meetings to help me get started"
AGENT_NAME = "Researcher"

# Auto-detect Edge location
_EDGE_CANDIDATES = [
    os.path.join(os.environ.get("ProgramFiles(x86)", ""), "Microsoft", "Edge", "Application", "msedge.exe"),
    os.path.join(os.environ.get("ProgramFiles", ""), "Microsoft", "Edge", "Application", "msedge.exe"),
    os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "Edge", "Application", "msedge.exe"),
]
EDGE_EXE = next((p for p in _EDGE_CANDIDATES if os.path.exists(p)), _EDGE_CANDIDATES[0])
EDGE_USER_DATA = os.path.join(os.environ["LOCALAPPDATA"], "Microsoft", "Edge", "User Data")
CDP_PORT = 9222

# Scheduled task configuration
TASK_NAME = "M365CopilotMorningBrief"
LOGIN_DELAY_MINUTES = 10

# Timeouts (milliseconds for Playwright)
PAGE_LOAD_TIMEOUT = 60_000
ELEMENT_TIMEOUT = 30_000
AGENT_LOAD_TIMEOUT = 30_000

# ─── Logging ────────────────────────────────────────────────────────────────────

LOG_FILE = os.path.join(SCRIPT_DIR, "copilot_auto.log")
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
    handlers=[
        logging.StreamHandler(),                          # console output
        logging.FileHandler(LOG_FILE, encoding="utf-8"),  # persistent log file
    ],
)
log = logging.getLogger("copilot-auto")

# ─── Helpers ────────────────────────────────────────────────────────────────────


def close_existing_edge():
    """Close existing Edge instances so we can use the profile (Edge locks it)."""
    try:
        result = subprocess.run(
            ["tasklist", "/FI", "IMAGENAME eq msedge.exe"],
            capture_output=True, text=True
        )
        if "msedge.exe" in result.stdout:
            log.info("Closing existing Edge instances to unlock the profile...")
            subprocess.run(["taskkill", "/F", "/IM", "msedge.exe"],
                           capture_output=True, timeout=10)
            time.sleep(2)
            return True
    except Exception as e:
        log.warning(f"Could not check/close Edge: {e}")
    return False


def find_agent_and_click(page, agent_name):
    """
    Navigate to the Researcher agent within M365 Copilot.
    Tries multiple strategies to find and click on the agent.
    """

    # Strategy 1: Look for agent in the main chat UI via @ mention
    log.info(f"Strategy 1: Using @ mention to select '{agent_name}' agent...")
    try:
        # Look for the chat input area first
        input_selectors = [
            '[data-testid="chat-input"]',
            'textarea[placeholder]',
            '[contenteditable="true"]',
            'div[role="textbox"]',
            'textarea',
            '#searchbox',
            '[aria-label*="message"]',
            '[aria-label*="chat"]',
            '[aria-label*="Ask"]',
            '[aria-label*="Type"]',
        ]
        chat_input = None
        for sel in input_selectors:
            try:
                el = page.wait_for_selector(sel, timeout=3000)
                if el and el.is_visible():
                    chat_input = el
                    log.info(f"Found chat input with selector: {sel}")
                    break
            except PWTimeoutError:
                continue

        if chat_input:
            chat_input.click()
            time.sleep(0.5)
            # Type @ to trigger agent picker
            page.keyboard.type("@", delay=100)
            time.sleep(2)

            # Look for agent in the dropdown/picker
            agent_selectors = [
                f'text="{agent_name}"',
                f'[aria-label*="{agent_name}"]',
                f'button:has-text("{agent_name}")',
                f'li:has-text("{agent_name}")',
                f'div[role="option"]:has-text("{agent_name}")',
                f'div[role="listitem"]:has-text("{agent_name}")',
                f'span:has-text("{agent_name}")',
            ]
            for sel in agent_selectors:
                try:
                    el = page.wait_for_selector(sel, timeout=3000)
                    if el and el.is_visible():
                        el.click()
                        log.info(f"Clicked '{agent_name}' via @ mention (selector: {sel})")
                        time.sleep(2)
                        return True
                except PWTimeoutError:
                    continue

            # Clear the @ if agent wasn't found
            page.keyboard.press("Backspace")
            log.info("Agent not found via @ mention dropdown.")
    except Exception as e:
        log.debug(f"Strategy 1 failed: {e}")

    # Strategy 2: Look for the agent in the side panel / agent list
    log.info(f"Strategy 2: Looking for '{agent_name}' in side panel / agent list...")
    try:
        agent_link_selectors = [
            f'a:has-text("{agent_name}")',
            f'button:has-text("{agent_name}")',
            f'[role="tab"]:has-text("{agent_name}")',
            f'[role="menuitem"]:has-text("{agent_name}")',
            f'nav a:has-text("{agent_name}")',
            f'[data-testid*="agent"]:has-text("{agent_name}")',
        ]
        for sel in agent_link_selectors:
            try:
                el = page.wait_for_selector(sel, timeout=3000)
                if el and el.is_visible():
                    el.click()
                    log.info(f"Clicked '{agent_name}' in panel (selector: {sel})")
                    time.sleep(3)
                    return True
            except PWTimeoutError:
                continue
    except Exception as e:
        log.debug(f"Strategy 2 failed: {e}")

    # Strategy 3: Try direct URL for the Researcher agent
    log.info(f"Strategy 3: Trying direct URL for '{agent_name}' agent...")
    agent_urls = [
        f"https://m365.cloud.microsoft/chat?agent={agent_name.lower()}",
        f"https://m365.cloud.microsoft/chat/{agent_name.lower()}",
        "https://m365.cloud.microsoft/chat?agent=researcher",
    ]
    for url in agent_urls:
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=PAGE_LOAD_TIMEOUT)
            time.sleep(5)
            # Check if we landed on an agent page
            title = page.title()
            if agent_name.lower() in title.lower():
                log.info(f"Navigated to agent via URL: {url}")
                return True
        except Exception:
            continue

    # Strategy 4: Search for it using Copilot's built-in features
    log.info(f"Strategy 4: Trying to find '{agent_name}' via page search...")
    try:
        # Look for any element containing "Researcher" text
        elements = page.query_selector_all(f'*:has-text("{agent_name}")')
        for el in elements:
            tag = el.evaluate("el => el.tagName")
            if tag in ["A", "BUTTON", "SPAN", "DIV", "LI"]:
                if el.is_visible():
                    el.click()
                    log.info(f"Clicked '{agent_name}' element (tag: {tag})")
                    time.sleep(3)
                    return True
    except Exception as e:
        log.debug(f"Strategy 4 failed: {e}")

    return False


def submit_prompt(page, prompt_text):
    """Find the chat input and submit the prompt."""

    log.info("Looking for chat input field...")
    input_selectors = [
        '[data-testid="chat-input"]',
        'textarea[placeholder]',
        '[contenteditable="true"]',
        'div[role="textbox"]',
        'textarea',
        '#searchbox',
        '[aria-label*="message"]',
        '[aria-label*="chat"]',
        '[aria-label*="Ask"]',
        '[aria-label*="Type"]',
    ]

    chat_input = None
    for sel in input_selectors:
        try:
            el = page.wait_for_selector(sel, timeout=5000)
            if el and el.is_visible():
                chat_input = el
                log.info(f"Found chat input: {sel}")
                break
        except PWTimeoutError:
            continue

    if not chat_input:
        log.error("Could not find chat input field!")
        # Dump page info for debugging
        log.info(f"Page title: {page.title()}")
        log.info(f"Page URL: {page.url}")
        screenshot_path = os.path.join(SCRIPT_DIR, "debug_screenshot.png")
        page.screenshot(path=screenshot_path)
        log.info(f"Screenshot saved as {screenshot_path}")
        return False

    # Click into the input
    chat_input.click()
    time.sleep(0.5)

    # Type the prompt
    log.info(f"Typing prompt: '{prompt_text}'")
    page.keyboard.type(prompt_text, delay=20)
    time.sleep(1)

    # Submit - try clicking the send button first, fallback to Enter
    send_selectors = [
        'button[aria-label*="Send"]',
        'button[aria-label*="send"]',
        'button[data-testid*="send"]',
        'button[type="submit"]',
        'button:has(svg)',       # send button often has an icon
    ]
    sent = False
    for sel in send_selectors:
        try:
            btn = page.wait_for_selector(sel, timeout=3000)
            if btn and btn.is_visible() and btn.is_enabled():
                btn.click()
                log.info(f"Clicked send button: {sel}")
                sent = True
                break
        except PWTimeoutError:
            continue

    if not sent:
        log.info("No send button found, pressing Enter...")
        page.keyboard.press("Enter")

    return True


# ─── Main Automation ────────────────────────────────────────────────────────────


def run_automation(headed=True, prompt_text=PROMPT_TEXT):
    """
    Main automation flow:
    1. Launch Edge with remote debugging via CDP
    2. Connect Playwright to the running Edge instance
    3. Navigate to M365 Copilot
    4. Select Researcher agent
    5. Submit the prompt
    """

    log.info("Starting M365 Copilot automation...")

    # Check if Edge exists
    if not os.path.exists(EDGE_EXE):
        log.error(f"Edge not found at: {EDGE_EXE}")
        sys.exit(1)

    # Close existing Edge to free the profile lock
    close_existing_edge()

    # Launch Edge manually with remote debugging port and user's profile
    log.info(f"Launching Edge with remote debugging on port {CDP_PORT}...")
    edge_proc = subprocess.Popen([
        EDGE_EXE,
        f"--remote-debugging-port={CDP_PORT}",
        f"--user-data-dir={EDGE_USER_DATA}",
        "--no-first-run",
        "--no-default-browser-check",
        "--restore-last-session",
        COPILOT_URL,
    ])
    time.sleep(8)  # Wait for Edge to start up

    with sync_playwright() as p:
        # Connect to the running Edge instance via CDP
        log.info(f"Connecting to Edge via CDP at http://localhost:{CDP_PORT}...")
        try:
            browser = p.chromium.connect_over_cdp(f"http://localhost:{CDP_PORT}")
        except Exception as e:
            log.error(f"Failed to connect to Edge via CDP: {e}")
            log.info("Make sure Edge launched with the debug port. Retrying...")
            time.sleep(5)
            try:
                browser = p.chromium.connect_over_cdp(f"http://localhost:{CDP_PORT}")
            except Exception as e2:
                log.error(f"Retry failed: {e2}")
                edge_proc.terminate()
                sys.exit(1)

        log.info("Connected to Edge!")

        # Find or create the M365 Copilot page
        contexts = browser.contexts
        page = None
        for ctx in contexts:
            for pg in ctx.pages:
                if "m365" in pg.url.lower() or "copilot" in pg.url.lower() or "chat" in pg.url.lower():
                    page = pg
                    log.info(f"Found existing Copilot page: {pg.url}")
                    break
            if page:
                break

        if not page:
            # Use the first context's pages or create new
            if contexts and contexts[0].pages:
                page = contexts[0].pages[0]
                log.info(f"Using existing page: {page.url}")
                page.goto(COPILOT_URL, wait_until="domcontentloaded",
                          timeout=PAGE_LOAD_TIMEOUT)
            else:
                log.error("No browser contexts available.")
                browser.close()
                sys.exit(1)

        # Wait for the page to settle
        log.info("Waiting for M365 Copilot to load...")
        time.sleep(5)

        # Check if we need to sign in
        current_url = page.url
        if "login" in current_url.lower() or "microsoftonline" in current_url.lower():
            log.info("Sign-in page detected. Waiting for you to sign in...")
            log.info("Please sign in manually. The script will continue once you're in.")
            try:
                page.wait_for_url("**/chat**", timeout=120_000)
            except PWTimeoutError:
                log.error("Timed out waiting for sign-in.")
                browser.close()
                sys.exit(1)
            time.sleep(5)

        log.info(f"Page loaded. URL: {page.url}")
        log.info(f"Page title: {page.title()}")

        # Take a screenshot for debugging
        screenshot_path = os.path.join(SCRIPT_DIR, "copilot_loaded.png")
        page.screenshot(path=screenshot_path)
        log.info(f"Screenshot saved: {screenshot_path}")

        # Step 2: Find and click the Researcher agent
        log.info(f"Selecting '{AGENT_NAME}' agent...")
        agent_found = find_agent_and_click(page, AGENT_NAME)
        if not agent_found:
            log.warning(
                f"Could not automatically find '{AGENT_NAME}' agent.\n"
                "The prompt will be sent to the default Copilot chat instead."
            )

        # Wait for agent to load
        time.sleep(3)

        # Step 3: Submit the prompt
        log.info("Submitting prompt...")
        success = submit_prompt(page, prompt_text)

        if success:
            log.info("Prompt submitted successfully!")
            # Wait for response to start generating
            time.sleep(5)
            screenshot_path = os.path.join(SCRIPT_DIR, "prompt_submitted.png")
            page.screenshot(path=screenshot_path)
            log.info(f"Screenshot saved: {screenshot_path}")
        else:
            log.error("Failed to submit prompt.")
            browser.close()
            sys.exit(1)

        # Disconnect Playwright (leave browser open for user)
        log.info("Done! Edge will stay open for you to view the response.")
        browser.close()  # This disconnects Playwright, doesn't close Edge


# ─── Scheduled Task Management ──────────────────────────────────────────────────


def setup_scheduled_task():
    """
    Register a Windows Task Scheduler task that runs this script
    automatically 10 minutes after the current user logs in.
    Uses XML task definition for per-user logon trigger (no admin needed).
    """
    python_exe = sys.executable
    script_path = os.path.abspath(__file__)
    username = os.environ.get("USERDOMAIN", "") + "\\" + os.environ.get("USERNAME", "")

    # Build XML task definition — LogonTrigger with Delay works for per-user tasks
    task_xml = f"""<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo>
    <Description>Launches M365 Copilot Researcher agent with a morning brief prompt {LOGIN_DELAY_MINUTES} minutes after login.</Description>
  </RegistrationInfo>
  <Triggers>
    <LogonTrigger>
      <Enabled>true</Enabled>
      <UserId>{username}</UserId>
      <Delay>PT{LOGIN_DELAY_MINUTES}M</Delay>
    </LogonTrigger>
  </Triggers>
  <Principals>
    <Principal id="Author">
      <UserId>{username}</UserId>
      <LogonType>InteractiveToken</LogonType>
      <RunLevel>LeastPrivilege</RunLevel>
    </Principal>
  </Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <AllowHardTerminate>true</AllowHardTerminate>
    <StartWhenAvailable>true</StartWhenAvailable>
    <RunOnlyIfNetworkAvailable>true</RunOnlyIfNetworkAvailable>
    <AllowStartOnDemand>true</AllowStartOnDemand>
    <Enabled>true</Enabled>
    <Hidden>false</Hidden>
    <ExecutionTimeLimit>PT30M</ExecutionTimeLimit>
  </Settings>
  <Actions Context="Author">
    <Exec>
      <Command>{python_exe}</Command>
      <Arguments>"{script_path}"</Arguments>
      <WorkingDirectory>{SCRIPT_DIR}</WorkingDirectory>
    </Exec>
  </Actions>
</Task>"""

    # Write XML to a temp file and import it
    xml_path = os.path.join(SCRIPT_DIR, "_task_definition.xml")
    with open(xml_path, "w", encoding="utf-16") as f:
        f.write(task_xml)

    log.info(f"Creating scheduled task '{TASK_NAME}' ...")
    log.info(f"  Python : {python_exe}")
    log.info(f"  Script : {script_path}")
    log.info(f"  User   : {username}")
    log.info(f"  Trigger: {LOGIN_DELAY_MINUTES} minutes after logon")

    try:
        result = subprocess.run(
            ["schtasks", "/Create", "/TN", TASK_NAME, "/XML", xml_path, "/F"],
            capture_output=True, text=True, timeout=30
        )
        if result.returncode == 0:
            log.info("Scheduled task created successfully!")
            log.info(f"The script will run automatically {LOGIN_DELAY_MINUTES} min after you log in.")
            log.info(f"To remove it later:  python {os.path.basename(__file__)} --uninstall")
            log.info(f"To check status:     python {os.path.basename(__file__)} --status")
        else:
            log.error(f"Failed to create task (exit {result.returncode}):")
            log.error(result.stderr.strip())
    except Exception as e:
        log.error(f"Error creating scheduled task: {e}")
    finally:
        # Clean up the temp XML file
        if os.path.exists(xml_path):
            os.remove(xml_path)


def uninstall_scheduled_task():
    """Remove the scheduled task from Windows Task Scheduler."""
    cmd = ["schtasks", "/Delete", "/TN", TASK_NAME, "/F"]
    log.info(f"Removing scheduled task '{TASK_NAME}' ...")
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=15)
        if result.returncode == 0:
            log.info("Scheduled task removed successfully.")
        else:
            log.error(f"Failed to remove task: {result.stderr.strip()}")
    except Exception as e:
        log.error(f"Error removing scheduled task: {e}")


def show_task_status():
    """Show current status of the scheduled task."""
    cmd = ["schtasks", "/Query", "/TN", TASK_NAME, "/V", "/FO", "LIST"]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=15)
        if result.returncode == 0:
            log.info(f"Task '{TASK_NAME}' is registered:")
            for line in result.stdout.strip().splitlines():
                line = line.strip()
                if any(k in line for k in ["Status", "Next Run", "Last Run", "Task To Run", "Logon Mode"]):
                    print(f"  {line}")
        else:
            log.info(f"Task '{TASK_NAME}' is NOT registered.")
    except Exception as e:
        log.error(f"Error querying task: {e}")


# ─── Entry Point ─────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Automate M365 Copilot - Researcher Agent"
    )
    parser.add_argument(
        "--prompt",
        type=str,
        default=PROMPT_TEXT,
        help="Custom prompt to send (default: today's updates prompt)",
    )
    parser.add_argument(
        "--setup",
        action="store_true",
        help="Register a scheduled task to run 10 min after login",
    )
    parser.add_argument(
        "--uninstall",
        action="store_true",
        help="Remove the scheduled task",
    )
    parser.add_argument(
        "--status",
        action="store_true",
        help="Show the scheduled task status",
    )
    args = parser.parse_args()

    if args.setup:
        setup_scheduled_task()
    elif args.uninstall:
        uninstall_scheduled_task()
    elif args.status:
        show_task_status()
    else:
        run_automation(prompt_text=args.prompt)
