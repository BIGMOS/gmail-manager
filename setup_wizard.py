"""
Gmail Manager — Setup Wizard
=============================
Run this once to configure Gmail Manager on a new machine.

    python setup_wizard.py

It will:
  1. Install required Python packages
  2. Walk you through creating Google API credentials
  3. Ask how you want your email managed
  4. Save your settings to config.json
  5. Connect to Gmail and verify everything works

After setup is complete, run the manager with:

    python gmail_manager.py
"""

import sys
import os
import json
import subprocess

# ── UTF-8 so special characters display correctly on all terminals ────────────
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

CONFIG_FILE = "config.json"
CREDENTIALS_FILE = "credentials.json"
TOKEN_FILE = "token.json"

# ── Helpers ───────────────────────────────────────────────────────────────────

def title(text):
    width = 62
    print()
    print("=" * width)
    print(f"  {text}")
    print("=" * width)

def step(number, text):
    print(f"\n  STEP {number}  {text}")
    print("  " + "-" * 56)

def info(text):
    print(f"  {text}")

def warn(text):
    print(f"\n  !! {text}")

def success(text):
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
    """Present a numbered menu and return the chosen value."""
    print(f"\n  {question}")
    for i, (label, _value) in enumerate(choices):
        marker = " (default)" if i == default_index else ""
        print(f"    {i + 1}) {label}{marker}")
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

# ── Step functions ────────────────────────────────────────────────────────────

def check_python_version():
    step(1, "Checking Python version")
    major, minor = sys.version_info[:2]
    info(f"Python {major}.{minor} detected.")
    if major < 3 or (major == 3 and minor < 8):
        warn("Python 3.8 or newer is required.")
        warn(f"You are running Python {major}.{minor}.")
        warn("Please download Python from https://python.org and re-run this setup.")
        sys.exit(1)
    success("Python version is compatible.")


def install_dependencies():
    step(2, "Installing required packages")
    info("This installs the Google API libraries needed to connect to Gmail.")
    info("")

    req_file = os.path.join(os.path.dirname(__file__), "requirements.txt")
    if not os.path.exists(req_file):
        # Fallback: install the packages directly
        packages = [
            "google-auth",
            "google-auth-oauthlib",
            "google-auth-httplib2",
            "google-api-python-client",
        ]
    else:
        packages = None

    try:
        if packages:
            cmd = [sys.executable, "-m", "pip", "install"] + packages
        else:
            cmd = [sys.executable, "-m", "pip", "install", "-r", req_file]

        info("Running: " + " ".join(cmd[3:]))
        result = subprocess.run(cmd, capture_output=True, text=True)

        if result.returncode != 0:
            warn("pip reported an error:")
            print(result.stderr[-1000:])
            warn("You may need to install packages manually:")
            warn("  pip install google-auth google-auth-oauthlib google-auth-httplib2 google-api-python-client")
            if not ask_yes_no("Continue setup anyway?", default=False):
                sys.exit(1)
        else:
            success("Packages installed successfully.")
    except Exception as e:
        warn(f"Could not run pip automatically: {e}")
        warn("Please run this command manually, then re-run setup:")
        warn("  pip install -r requirements.txt")
        sys.exit(1)


def setup_google_credentials():
    step(3, "Setting up Google API credentials")

    if os.path.exists(CREDENTIALS_FILE):
        info(f"Found existing {CREDENTIALS_FILE}.")
        if ask_yes_no("Use the existing credentials file?", default=True):
            success(f"{CREDENTIALS_FILE} will be used.")
            return

    info("Gmail Manager needs permission to access your Gmail account.")
    info("This is done through Google's own login page — your password")
    info("is never seen or stored by this program.")
    info("")
    info("You need to create a free Google Cloud project to get credentials.")
    info("Follow these steps (takes about 5 minutes):")
    info("")
    info("  1. Open this link in your browser:")
    info("       https://console.cloud.google.com/")
    info("")
    info("  2. Sign in with the Google account you want to manage.")
    info("")
    info("  3. Click 'Select a project' at the top, then 'NEW PROJECT'.")
    info("     Name it anything, e.g. 'Gmail Manager'. Click 'Create'.")
    info("")
    info("  4. In the search bar at the top, search for 'Gmail API'.")
    info("     Click it, then click 'ENABLE'.")
    info("")
    info("  5. In the left menu go to: APIs & Services > OAuth consent screen")
    info("     - Choose 'External', click CREATE")
    info("     - Fill in 'App name' (e.g. Gmail Manager) and your email")
    info("     - Click SAVE AND CONTINUE through the remaining screens")
    info("")
    info("  6. In the left menu go to: APIs & Services > Credentials")
    info("     - Click '+ CREATE CREDENTIALS' > 'OAuth client ID'")
    info("     - Application type: Desktop app")
    info("     - Name it anything, click CREATE")
    info("     - Click 'DOWNLOAD JSON' and save the file")
    info("")
    info("  7. Rename the downloaded file to:  credentials.json")
    info(f"     Move it into this folder:  {os.path.abspath('.')}")
    info("")

    while True:
        pause("  Press Enter once you have placed credentials.json in this folder...")
        if os.path.exists(CREDENTIALS_FILE):
            success(f"{CREDENTIALS_FILE} found!")
            break
        warn(f"{CREDENTIALS_FILE} not found in {os.path.abspath('.')}.")
        info("Please check you renamed it correctly and placed it in the right folder.")


def configure_settings():
    step(4, "Configure your preferences")
    info("Answer the questions below. Press Enter to accept the default.")
    cfg = {}

    # ── Spam / promotional email handling ────────────────────────────────────
    print()
    info("--- Spam & Promotional Emails ---")

    delete_spam = ask_yes_no(
        "Automatically remove spam emails?", default=True
    )
    delete_promotions = ask_yes_no(
        "Automatically remove promotional/marketing emails?", default=True
    )
    delete_forums = ask_yes_no(
        "Automatically remove forum digest emails?", default=False
    )

    categories = []
    if delete_spam:
        categories.append("in:spam")
    if delete_promotions:
        categories.append("category:promotions")
    if delete_forums:
        categories.append("category:forums")
    cfg["auto_delete_categories"] = categories

    if categories:
        trash_mode = ask_yes_no(
            "Send removed emails to Trash first? (safer — recoverable for 30 days)\n"
            "  Answer No to permanently delete immediately (cannot be undone)",
            default=True,
        )
        cfg["trash_instead_of_delete"] = trash_mode

        if trash_mode:
            empty = ask_yes_no(
                "Automatically empty the Trash of old emails? (PERMANENT, cannot undo)",
                default=True,
            )
            cfg["empty_trash"] = empty
            if empty:
                days = ask_int(
                    "Only empty emails older than how many days?",
                    default=7,
                    min_val=0,
                    max_val=365,
                )
                cfg["empty_trash_older_than_days"] = days
            else:
                cfg["empty_trash_older_than_days"] = 7
        else:
            cfg["empty_trash"] = False
            cfg["empty_trash_older_than_days"] = 7
    else:
        cfg["trash_instead_of_delete"] = True
        cfg["empty_trash"] = False
        cfg["empty_trash_older_than_days"] = 7

    # ── Folder sorting ────────────────────────────────────────────────────────
    print()
    info("--- Folder Sorting ---")
    info("Gmail Manager can automatically file your inbox emails into")
    info("folders (Gmail labels) so your inbox stays organized.")

    folder_sort = ask_yes_no(
        "Automatically sort inbox emails into folders?", default=True
    )
    cfg["enable_folder_sort"] = folder_sort

    if folder_sort:
        folder_by = ask_choice(
            "Create one folder per ...",
            [
                ("Sender's domain  (e.g. amazon.com, linkedin.com)", "sender_domain"),
                ("Sender's full email address", "sender_email"),
                ("Gmail category  (promotions, updates, social, etc.)", "category"),
                ("Month received  (e.g. 2026-06)", "date"),
            ],
            default_index=0,
        )
        cfg["folder_by"] = folder_by

        archive = ask_yes_no(
            "Remove emails from Inbox after filing into a folder?\n"
            "  (They still exist — just in the folder, not the inbox)",
            default=True,
        )
        cfg["folder_archive"] = archive
    else:
        cfg["folder_by"] = "sender_domain"
        cfg["folder_archive"] = True

    cfg["folder_sort_query"] = "in:inbox"
    cfg["folder_prefix"] = ""

    # ── Check interval ────────────────────────────────────────────────────────
    print()
    info("--- How often to check for new emails ---")
    interval = ask_choice(
        "Check Gmail every ...",
        [
            ("1 minute", 60),
            ("5 minutes", 300),
            ("15 minutes", 900),
            ("30 minutes", 1800),
        ],
        default_index=0,
    )
    cfg["check_interval"] = interval

    cfg["blocked_senders"] = []
    cfg["blocked_keywords"] = []

    return cfg


def save_config(cfg):
    step(5, "Saving your settings")
    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2)
    success(f"Settings saved to {CONFIG_FILE}")
    info("You can edit this file at any time to change your preferences.")


def authorize_gmail():
    step(6, "Connecting to Gmail")
    info("A browser window will open for you to sign in to Google.")
    info("This only happens once — your login is saved locally to token.json.")
    info("")
    pause("  Press Enter to open the browser...")

    # Delete stale token if present
    if os.path.exists(TOKEN_FILE):
        os.remove(TOKEN_FILE)

    try:
        from google_auth_oauthlib.flow import InstalledAppFlow
        from googleapiclient.discovery import build

        SCOPES = ["https://mail.google.com/"]
        flow = InstalledAppFlow.from_client_secrets_file(CREDENTIALS_FILE, SCOPES)
        creds = flow.run_local_server(port=0)

        with open(TOKEN_FILE, "w") as f:
            f.write(creds.to_json())

        service = build("gmail", "v1", credentials=creds)
        profile = service.users().getProfile(userId="me").execute()
        email = profile.get("emailAddress", "your account")
        success(f"Connected to Gmail as:  {email}")
        return True

    except FileNotFoundError:
        warn("credentials.json not found. Please re-run setup.")
        return False
    except Exception as e:
        warn(f"Could not connect to Gmail: {e}")
        warn("Check that credentials.json is valid and try again.")
        return False


def print_final_instructions():
    title("Setup Complete!")
    info("Everything is configured. To start Gmail Manager, run:")
    info("")
    info("    python gmail_manager.py")
    info("")
    info("To change your settings at any time, either:")
    info("  - Edit config.json directly, or")
    info("  - Re-run this setup:  python setup_wizard.py")
    info("")
    info("Log file:  gmail_manager.log")
    info("")


# ── Main ──────────────────────────────────────────────────────────────────────

def main():
    title("Gmail Manager — Setup Wizard")
    info("This wizard will set up Gmail Manager on your computer.")
    info("It takes about 5-10 minutes the first time.")
    info("")
    pause()

    check_python_version()
    install_dependencies()
    setup_google_credentials()
    cfg = configure_settings()
    save_config(cfg)
    connected = authorize_gmail()

    if connected:
        print_final_instructions()
        if ask_yes_no("Start Gmail Manager now?", default=True):
            print()
            os.execv(sys.executable, [sys.executable, "gmail_manager.py"])
    else:
        warn("Setup finished but Gmail connection failed.")
        warn("Fix the issue above, then run:  python gmail_manager.py")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n\n  Setup cancelled.")
