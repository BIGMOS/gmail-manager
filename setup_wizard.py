"""
Gmail Manager — Setup Wizard
=============================
Run this once to configure Gmail Manager on a new machine.

    python setup_wizard.py

It will:
  1. Install required Python packages automatically
  2. Walk you through creating Google API credentials
  3. Ask how you want your email managed
  4. Save your settings to config.json
  5. Connect to Gmail and verify everything works
  6. Optionally register Gmail Manager to start automatically at login

After setup, the manager starts itself. You never need to run it manually.
"""

import sys
import os
import json
import shutil
import subprocess
import webbrowser
from pathlib import Path

# ── UTF-8 so special characters display correctly on all terminals ────────────
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

BASE_DIR         = Path(__file__).parent.resolve()
CONFIG_FILE      = BASE_DIR / "config.json"
CREDENTIALS_FILE = BASE_DIR / "credentials.json"
TOKEN_FILE       = BASE_DIR / "token.json"
SCOPES           = ["https://mail.google.com/"]

# ── Display helpers ───────────────────────────────────────────────────────────

def title(text):
    print()
    print("=" * 62)
    print(f"  {text}")
    print("=" * 62)

def step(number, text):
    print(f"\n  STEP {number}  {text}")
    print("  " + "-" * 56)

def info(text=""):
    print(f"  {text}")

def warn(text):
    print(f"\n  !!  {text}")

def ok(text):
    print(f"\n  OK  {text}")

def ask_yes_no(question, default=True):
    hint = "[Y/n]" if default else "[y/N]"
    while True:
        raw = input(f"\n  {question} {hint}: ").strip().lower()
        if raw == "":
            return default
        if raw in ("y", "yes"):
            return True
        if raw in ("n", "no"):
            return False
        print("  Please type y or n.")

def ask_choice(question, choices, default_index=0):
    print(f"\n  {question}")
    for i, (label, _val) in enumerate(choices):
        marker = "  <-- default" if i == default_index else ""
        print(f"    {i + 1})  {label}{marker}")
    while True:
        raw = input(f"\n  Enter a number [1-{len(choices)}]: ").strip()
        if raw == "":
            return choices[default_index][1]
        if raw.isdigit() and 1 <= int(raw) <= len(choices):
            return choices[int(raw) - 1][1]
        print(f"  Please enter a number between 1 and {len(choices)}.")

def ask_int(question, default, min_val=0, max_val=9999):
    while True:
        raw = input(f"\n  {question} (default: {default}): ").strip()
        if raw == "":
            return default
        if raw.isdigit() and min_val <= int(raw) <= max_val:
            return int(raw)
        print(f"  Please enter a whole number between {min_val} and {max_val}.")

def pause(prompt="  Press Enter to continue..."):
    input(prompt)

# ── Steps ─────────────────────────────────────────────────────────────────────

def check_python_version():
    step(1, "Checking Python version")
    major, minor = sys.version_info[:2]
    info(f"Python {major}.{minor} detected.")
    if major < 3 or (major == 3 and minor < 8):
        warn(f"Python 3.8 or newer is required. You have {major}.{minor}.")
        warn("Download Python from https://python.org then re-run setup.")
        sys.exit(1)
    ok("Python version is compatible.")


def install_dependencies():
    step(2, "Installing required packages")
    info("Installing Google API libraries...")

    req_file = BASE_DIR / "requirements.txt"
    cmd = (
        [sys.executable, "-m", "pip", "install", "-r", str(req_file)]
        if req_file.exists()
        else [sys.executable, "-m", "pip", "install",
              "google-auth", "google-auth-oauthlib",
              "google-auth-httplib2", "google-api-python-client"]
    )

    try:
        result = subprocess.run(cmd, capture_output=True, text=True)
        if result.returncode != 0:
            warn("pip reported an error:\n" + result.stderr[-800:])
            if not ask_yes_no("Continue setup anyway?", default=False):
                sys.exit(1)
        else:
            ok("Packages installed.")
    except Exception as e:
        warn(f"Could not run pip: {e}")
        warn("Run manually:  pip install -r requirements.txt")
        sys.exit(1)


def _find_credentials_in_downloads() -> Path | None:
    """Look for a Google OAuth JSON file in the user's Downloads folder."""
    downloads = Path.home() / "Downloads"
    if not downloads.exists():
        return None
    candidates = []
    for f in downloads.glob("*.json"):
        try:
            data = json.loads(f.read_text(encoding="utf-8", errors="ignore"))
            if "installed" in data or "web" in data:
                candidates.append(f)
        except Exception:
            pass
    return candidates[0] if len(candidates) == 1 else None


def setup_google_credentials():
    step(3, "Google API credentials")

    if CREDENTIALS_FILE.exists():
        info(f"Found existing credentials.json.")
        if ask_yes_no("Use the existing credentials file?", default=True):
            ok("credentials.json will be used.")
            return

    info("Gmail Manager needs permission to access your Gmail account.")
    info("This uses Google's own login page — your password is never")
    info("seen or stored by this program.")
    info()
    info("You need a free Google Cloud project. The steps below take")
    info("about 5 minutes and only need to be done once.")
    info()

    # Auto-open Google Cloud Console
    if ask_yes_no("Open Google Cloud Console in your browser now?", default=True):
        webbrowser.open("https://console.cloud.google.com/")

    info()
    info("  Follow these steps in the browser:")
    info()
    info("  1. Sign in with the Google account you want to manage.")
    info()
    info("  2. Click 'Select a project' at the top > NEW PROJECT.")
    info("     Name it anything (e.g. Gmail Manager). Click Create.")
    info()
    info("  3. In the top search bar, search for 'Gmail API'.")
    info("     Click it, then click ENABLE.")
    info()
    info("  4. Left menu: APIs & Services > OAuth consent screen")
    info("     - Choose External > CREATE")
    info("     - App name: Gmail Manager   (your email in the field below)")
    info("     - Click SAVE AND CONTINUE through all screens")
    info()
    info("  5. Left menu: APIs & Services > Credentials")
    info("     - Click + CREATE CREDENTIALS > OAuth client ID")
    info("     - Application type: Desktop app")
    info("     - Click CREATE, then DOWNLOAD JSON")
    info()
    info(f"  6. Move the downloaded file into this folder:")
    info(f"       {BASE_DIR}")
    info( "     Rename it to:  credentials.json")
    info()

    while True:
        pause("  Press Enter once credentials.json is in this folder...")

        # First check the target folder
        if CREDENTIALS_FILE.exists():
            ok("credentials.json found!")
            return

        # Auto-scan Downloads as a convenience
        found = _find_credentials_in_downloads()
        if found:
            info(f"Found a credentials file in Downloads: {found.name}")
            if ask_yes_no("Copy it here automatically?", default=True):
                shutil.copy(found, CREDENTIALS_FILE)
                ok("credentials.json copied.")
                return

        warn(f"credentials.json not found in {BASE_DIR}")
        info("Check the filename and folder, then try again.")


def configure_settings():
    step(4, "Configure your preferences")
    info("Press Enter to accept the default for each question.")
    cfg = {}

    # ── Spam / promotions ─────────────────────────────────────────────────────
    info()
    info("--- Spam & Promotional Emails ---")

    categories = []
    if ask_yes_no("Automatically remove spam emails?", default=True):
        categories.append("in:spam")
    if ask_yes_no("Automatically remove promotional/marketing emails?", default=True):
        categories.append("category:promotions")
    if ask_yes_no("Automatically remove forum digest emails?", default=False):
        categories.append("category:forums")

    cfg["auto_delete_categories"] = categories

    if categories:
        cfg["trash_instead_of_delete"] = ask_yes_no(
            "Send removed emails to Trash first?\n"
            "  (Yes = recoverable for 30 days | No = permanently deleted immediately)",
            default=True,
        )
        if cfg["trash_instead_of_delete"]:
            cfg["empty_trash"] = ask_yes_no(
                "Automatically empty the Trash periodically? (PERMANENT — cannot undo)",
                default=True,
            )
            cfg["empty_trash_older_than_days"] = (
                ask_int("Only empty emails older than how many days?", default=7, min_val=0, max_val=365)
                if cfg["empty_trash"] else 7
            )
        else:
            cfg["empty_trash"] = False
            cfg["empty_trash_older_than_days"] = 7
    else:
        cfg["trash_instead_of_delete"] = True
        cfg["empty_trash"] = False
        cfg["empty_trash_older_than_days"] = 7

    # ── Folder sorting ────────────────────────────────────────────────────────
    info()
    info("--- Folder Sorting ---")
    info("Gmail Manager can file inbox emails into label-folders")
    info("automatically so your inbox stays organized.")

    cfg["enable_folder_sort"] = ask_yes_no(
        "Sort inbox emails into folders automatically?", default=True
    )

    if cfg["enable_folder_sort"]:
        cfg["folder_by"] = ask_choice(
            "Create one folder per ...",
            [
                ("Sender's domain  (e.g. amazon.com, linkedin.com)", "sender_domain"),
                ("Sender's full email address", "sender_email"),
                ("Gmail category  (promotions, updates, social, etc.)", "category"),
                ("Month received  (e.g. 2026-06)", "date"),
            ],
            default_index=0,
        )
        cfg["folder_archive"] = ask_yes_no(
            "Remove emails from Inbox after filing into a folder?\n"
            "  (They still exist — just in the folder, not the inbox)",
            default=True,
        )
    else:
        cfg["folder_by"] = "sender_domain"
        cfg["folder_archive"] = True

    cfg["folder_sort_query"] = "in:inbox"
    cfg["folder_prefix"] = ""

    # ── Check interval ────────────────────────────────────────────────────────
    info()
    info("--- Check Frequency ---")
    cfg["check_interval"] = ask_choice(
        "How often should Gmail Manager check for new emails?",
        [
            ("Every 1 minute", 60),
            ("Every 5 minutes", 300),
            ("Every 15 minutes", 900),
            ("Every 30 minutes", 1800),
        ],
        default_index=0,
    )

    cfg["blocked_senders"]  = []
    cfg["blocked_keywords"] = []
    return cfg


def save_config(cfg):
    step(5, "Saving settings")
    CONFIG_FILE.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    ok(f"Settings saved to config.json")
    info("Edit config.json at any time to change preferences.")


def authorize_gmail():
    step(6, "Connecting to Gmail")
    info("A browser window will open for you to sign in.")
    info("This only happens once — the login is saved to token.json.")
    info()
    pause("  Press Enter to open the browser...")

    TOKEN_FILE.unlink(missing_ok=True)

    try:
        from google_auth_oauthlib.flow import InstalledAppFlow
        from googleapiclient.discovery import build

        flow = InstalledAppFlow.from_client_secrets_file(str(CREDENTIALS_FILE), SCOPES)
        creds = flow.run_local_server(port=0)
        TOKEN_FILE.write_text(creds.to_json())

        service = build("gmail", "v1", credentials=creds)
        profile = service.users().getProfile(userId="me").execute()
        ok(f"Connected to Gmail as:  {profile.get('emailAddress', 'your account')}")
        return True
    except FileNotFoundError:
        warn("credentials.json not found. Please re-run setup.")
        return False
    except Exception as e:
        warn(f"Could not connect to Gmail: {e}")
        return False


def setup_autostart():
    """Register gmail_manager.py as a Windows startup task via Task Scheduler."""
    step(7, "Auto-start at login (optional)")
    info("Gmail Manager can start automatically every time you log in")
    info("to Windows — no need to run it manually.")
    info()

    if not ask_yes_no("Start Gmail Manager automatically when you log in?", default=True):
        info("Skipped. Run manually with:  python gmail_manager.py")
        return

    script = BASE_DIR / "gmail_manager.py"
    python  = sys.executable
    task_name = "GmailManager"

    # Build a VBScript launcher that runs Python hidden (no terminal window)
    vbs_path = BASE_DIR / "start_hidden.vbs"
    vbs_path.write_text(
        f'CreateObject("WScript.Shell").Run """"{python}"""" """"{script}"""", 0, False\n',
        encoding="utf-8",
    )

    cmd = [
        "schtasks", "/Create", "/F",
        "/TN", task_name,
        "/TR", f'wscript.exe "{vbs_path}"',
        "/SC", "ONLOGON",
        "/RL", "HIGHEST",
    ]

    try:
        result = subprocess.run(cmd, capture_output=True, text=True)
        if result.returncode == 0:
            ok(f"Registered as Windows startup task: {task_name}")
            info("Gmail Manager will now start automatically at every login.")
            info("To remove it later, run:  schtasks /Delete /TN GmailManager /F")
        else:
            warn("Could not register startup task:")
            warn(result.stderr.strip() or result.stdout.strip())
            info("You can start it manually with:  python gmail_manager.py")
    except Exception as e:
        warn(f"Startup registration failed: {e}")
        info("You can start it manually with:  python gmail_manager.py")


# ── Main ──────────────────────────────────────────────────────────────────────

def run_setup():
    title("Gmail Manager — Setup Wizard")
    info("This wizard sets up Gmail Manager on your computer.")
    info("It takes about 5-10 minutes the first time.")
    info()
    pause()

    check_python_version()
    install_dependencies()
    setup_google_credentials()
    cfg = configure_settings()
    save_config(cfg)
    connected = authorize_gmail()

    if connected:
        setup_autostart()
        title("Setup Complete!")
        info("Gmail Manager is ready.")
        info()
        info("Start it now with:  python gmail_manager.py")
        info("Log file:           gmail_manager.log")
        info("Change settings:    edit config.json  or re-run setup_wizard.py")
        info()
        if ask_yes_no("Start Gmail Manager now?", default=True):
            print()
            os.execv(sys.executable, [sys.executable, str(BASE_DIR / "gmail_manager.py")])
    else:
        warn("Setup finished but Gmail connection failed.")
        warn("Fix the issue above, then run:  python gmail_manager.py")


if __name__ == "__main__":
    try:
        run_setup()
    except KeyboardInterrupt:
        print("\n\n  Setup cancelled.")
