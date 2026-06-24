"""
Gmail Manager
=============
Automatically cleans and organizes your Gmail inbox.

First-time setup:
    python gmail_manager.py --setup

Normal use (after setup):
    python gmail_manager.py

Flags:
    --setup     Re-run the setup wizard (change settings, reconnect)
    --install   Register as a Windows startup task and exit
"""

# ── Bootstrap: auto-install packages before any other imports ────────────────
import sys
import subprocess

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

def _bootstrap_packages():
    packages = [
        "google-auth",
        "google-auth-oauthlib",
        "google-auth-httplib2",
        "google-api-python-client",
    ]
    try:
        import importlib
        missing = []
        mapping = {
            "google-auth":             "google.auth",
            "google-auth-oauthlib":    "google_auth_oauthlib",
            "google-auth-httplib2":    "google_auth_httplib2",
            "google-api-python-client":"googleapiclient",
        }
        for pkg, mod in mapping.items():
            try:
                importlib.import_module(mod)
            except ImportError:
                missing.append(pkg)

        if missing:
            print(f"Installing missing packages: {', '.join(missing)}")
            subprocess.check_call(
                [sys.executable, "-m", "pip", "install", "--quiet"] + missing
            )
            print("Packages installed.\n")
    except Exception as e:
        print(f"Warning: could not auto-install packages: {e}")
        print("Run manually:  pip install -r requirements.txt\n")

_bootstrap_packages()

# ── Standard imports (safe after bootstrap) ───────────────────────────────────
import os
import re
import time
import logging
import json
from datetime import datetime
from pathlib import Path

from google.auth.transport.requests import Request
from google.auth.exceptions import RefreshError
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

# ── Paths ─────────────────────────────────────────────────────────────────────

BASE_DIR         = Path(__file__).parent.resolve()
CONFIG_FILE      = BASE_DIR / "config.json"
CREDENTIALS_FILE = BASE_DIR / "credentials.json"
TOKEN_FILE       = BASE_DIR / "token.json"
LOG_FILE         = BASE_DIR / "gmail_manager.log"
SCOPES           = ["https://mail.google.com/"]

# ── Logging ───────────────────────────────────────────────────────────────────

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
    handlers=[
        logging.FileHandler(LOG_FILE, encoding="utf-8"),
        logging.StreamHandler(),
    ],
)
log = logging.getLogger(__name__)

# ── Config ────────────────────────────────────────────────────────────────────

_config_mtime: float = 0.0

DEFAULTS = {
    "check_interval": 60,
    "auto_delete_categories": ["in:spam", "category:promotions"],
    "blocked_senders": [],
    "blocked_keywords": [],
    "trash_instead_of_delete": True,
    "empty_trash": True,
    "empty_trash_older_than_days": 7,
    "enable_folder_sort": False,
    "folder_sort_query": "in:inbox",
    "folder_by": "sender_domain",
    "folder_prefix": "",
    "folder_archive": True,
}

def load_config(require=True) -> dict | None:
    if not CONFIG_FILE.exists():
        if require:
            log.error("config.json not found. Run setup:  python gmail_manager.py --setup")
            sys.exit(1)
        return None
    with open(CONFIG_FILE, encoding="utf-8") as f:
        cfg = json.load(f)
    for key, val in DEFAULTS.items():
        cfg.setdefault(key, val)
    return cfg

def reload_config_if_changed(cfg: dict) -> dict:
    """Return a fresh config if config.json was modified since last load."""
    global _config_mtime
    try:
        mtime = CONFIG_FILE.stat().st_mtime
        if mtime != _config_mtime:
            new_cfg = load_config(require=False)
            if new_cfg:
                _config_mtime = mtime
                log.info("config.json changed — settings reloaded.")
                return new_cfg
    except Exception:
        pass
    return cfg

# ── Authentication ────────────────────────────────────────────────────────────

def get_gmail_service():
    creds = None

    if TOKEN_FILE.exists():
        creds = Credentials.from_authorized_user_file(str(TOKEN_FILE), SCOPES)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            log.info("Refreshing access token...")
            try:
                creds.refresh(Request())
            except RefreshError as e:
                log.warning(f"Token refresh failed ({e}). Re-authorizing...")
                creds = None
                TOKEN_FILE.unlink(missing_ok=True)

        if not creds or not creds.valid:
            if not CREDENTIALS_FILE.exists():
                log.error("credentials.json not found. Run:  python gmail_manager.py --setup")
                sys.exit(1)
            log.info("Opening browser for Gmail authorization...")
            flow = InstalledAppFlow.from_client_secrets_file(str(CREDENTIALS_FILE), SCOPES)
            creds = flow.run_local_server(port=0)

        TOKEN_FILE.write_text(creds.to_json())
        log.info("Token saved.")

    service = build("gmail", "v1", credentials=creds)
    profile = service.users().getProfile(userId="me").execute()
    log.info(f"Connected: {profile.get('emailAddress', '')}")
    return service


def reconnect(service):
    """Re-authenticate and return a fresh service object."""
    log.info("Reconnecting to Gmail...")
    TOKEN_FILE.unlink(missing_ok=True)
    return get_gmail_service()

# ── Retry helper ──────────────────────────────────────────────────────────────

def with_backoff(fn, *args, retries=4, base_delay=5, **kwargs):
    """Call fn(*args, **kwargs) with exponential backoff on transient errors."""
    delay = base_delay
    for attempt in range(retries):
        try:
            return fn(*args, **kwargs)
        except HttpError as e:
            if e.resp.status == 429:
                log.warning(f"Rate limited — retrying in {delay}s...")
            elif e.resp.status >= 500:
                log.warning(f"Server error {e.resp.status} — retrying in {delay}s...")
            else:
                raise
        except Exception as e:
            log.warning(f"Transient error ({e}) — retrying in {delay}s...")
        time.sleep(delay)
        delay = min(delay * 2, 120)
    return None  # All retries exhausted

# ── Deletion ──────────────────────────────────────────────────────────────────

def build_delete_query(cfg) -> str | None:
    parts = list(cfg["auto_delete_categories"])
    for s in cfg["blocked_senders"]:
        parts.append(f"from:{s}")
    for k in cfg["blocked_keywords"]:
        parts.append(f'subject:"{k}"')
    return " OR ".join(parts) if parts else None


def get_headers(service, msg_id, wanted):
    try:
        msg = service.users().messages().get(
            userId="me", id=msg_id, format="metadata",
            metadataHeaders=wanted,
        ).execute()
        return msg, {h["name"]: h["value"] for h in msg["payload"]["headers"]}
    except Exception:
        return None, {}


def scan_and_clean(service, cfg, stats):
    query = build_delete_query(cfg)
    if not query:
        return 0, service

    deleted = 0
    try:
        results = with_backoff(
            service.users().messages().list,
            userId="me", q=query, maxResults=500
        )
        if results is None:
            return 0, service
        messages = results.execute().get("messages", []) if callable(getattr(results, "execute", None)) else results.get("messages", [])

        # results is already executed above via with_backoff — redo cleanly
        resp = service.users().messages().list(userId="me", q=query, maxResults=500).execute()
        messages = resp.get("messages", [])

        if not messages:
            return 0, service

        log.info(f"Found {len(messages)} email(s) to remove...")

        for msg in messages:
            _, headers = get_headers(service, msg["id"], ["From", "Subject"])
            sender  = headers.get("From",    "Unknown")[:50]
            subject = headers.get("Subject", "(no subject)")[:60]
            try:
                if cfg["trash_instead_of_delete"]:
                    service.users().messages().trash(userId="me", id=msg["id"]).execute()
                    log.info(f"[TRASH]  {sender}  |  {subject}")
                else:
                    service.users().messages().delete(userId="me", id=msg["id"]).execute()
                    log.info(f"[DELETE] {sender}  |  {subject}")
                deleted += 1
                stats["total_deleted"] += 1
            except HttpError as e:
                log.warning(f"Could not remove {msg['id']}: {e}")

        if deleted:
            log.info(f"Removed {deleted} | All-time: {stats['total_deleted']}")

    except HttpError as e:
        if e.resp.status == 401:
            log.warning("Auth error — reconnecting...")
            service = reconnect(service)
        elif e.resp.status == 429:
            log.warning("Rate limited — waiting 60s...")
            time.sleep(60)
        else:
            log.error(f"Gmail API error: {e}")

    return deleted, service


def empty_trash(service, cfg, stats):
    if not cfg["empty_trash"]:
        return 0

    query = "in:trash"
    days  = cfg["empty_trash_older_than_days"]
    if days > 0:
        query += f" older_than:{days}d"

    purged = 0
    try:
        ids, page_token = [], None
        while True:
            resp = service.users().messages().list(
                userId="me", q=query, maxResults=500, pageToken=page_token
            ).execute()
            ids.extend(m["id"] for m in resp.get("messages", []))
            page_token = resp.get("nextPageToken")
            if not page_token:
                break

        if not ids:
            return 0

        log.info(f"Permanently deleting {len(ids)} message(s) from Trash...")

        for i in range(0, len(ids), 1000):
            chunk = ids[i:i + 1000]
            try:
                service.users().messages().batchDelete(
                    userId="me", body={"ids": chunk}
                ).execute()
                purged += len(chunk)
                stats["total_purged"] += len(chunk)
            except HttpError as e:
                if e.resp.status == 429:
                    log.warning("Rate limited — waiting 60s...")
                    time.sleep(60)
                elif e.resp.status == 403:
                    log.error("Permission denied on batchDelete. Delete token.json and restart.")
                    return purged
                else:
                    log.error(f"batchDelete error: {e}")

        if purged:
            log.info(f"Trash emptied: {purged} | All-time: {stats['total_purged']}")

    except HttpError as e:
        log.error(f"Trash purge error: {e}")

    return purged

# ── Folder sorting ────────────────────────────────────────────────────────────

_label_cache: dict = {}


def _sanitize(name: str) -> str:
    for ch in "\\{}":
        name = name.replace(ch, "_")
    return name.strip()


def get_or_create_label(service, label_name: str) -> str | None:
    if label_name in _label_cache:
        return _label_cache[label_name]

    try:
        if not _label_cache:
            for lbl in service.users().labels().list(userId="me").execute().get("labels", []):
                _label_cache[lbl["name"]] = lbl["id"]

        if label_name in _label_cache:
            return _label_cache[label_name]

        created = service.users().labels().create(
            userId="me",
            body={"name": label_name,
                  "labelListVisibility": "labelShow",
                  "messageListVisibility": "show"},
        ).execute()
        _label_cache[label_name] = created["id"]
        log.info(f"Created folder: {label_name}")
        return created["id"]
    except HttpError as e:
        log.warning(f"Could not create label '{label_name}': {e}")
        return None


def _folder_name(service, cfg, msg_id: str) -> str:
    prefix    = cfg["folder_prefix"]
    folder_by = cfg["folder_by"]
    try:
        if folder_by == "category":
            msg, _ = get_headers(service, msg_id, ["From"])
            if msg:
                for lid in msg.get("labelIds", []):
                    if lid.startswith("CATEGORY_"):
                        return prefix + _sanitize(lid.replace("CATEGORY_", "").lower())
            return prefix + "uncategorized"

        elif folder_by == "date":
            _, headers = get_headers(service, msg_id, ["Date"])
            try:
                from email.utils import parsedate_to_datetime
                return prefix + parsedate_to_datetime(headers.get("Date", "")).strftime("%Y-%m")
            except Exception:
                return prefix + "unknown-date"

        else:
            _, headers = get_headers(service, msg_id, ["From"])
            from_hdr = headers.get("From", "unknown@unknown")
            match    = re.search(r"[\w.+\-]+@[\w.\-]+", from_hdr)
            address  = match.group(0).lower() if match else from_hdr.lower()
            return prefix + _sanitize(address if folder_by == "sender_email" else address.split("@")[-1])

    except Exception as e:
        log.warning(f"Could not determine folder for {msg_id}: {e}")
        return prefix + "unsorted"


def scan_and_sort(service, cfg, stats):
    if not cfg["enable_folder_sort"]:
        return 0

    sorted_count = 0
    try:
        messages = service.users().messages().list(
            userId="me", q=cfg["folder_sort_query"], maxResults=500
        ).execute().get("messages", [])

        if not messages:
            return 0

        log.info(f"Sorting {len(messages)} inbox email(s)...")

        for msg in messages:
            folder_name = _folder_name(service, cfg, msg["id"])
            label_id    = get_or_create_label(service, folder_name)
            if not label_id:
                continue
            try:
                body: dict = {"addLabelIds": [label_id]}
                if cfg["folder_archive"]:
                    body["removeLabelIds"] = ["INBOX"]
                service.users().messages().modify(
                    userId="me", id=msg["id"], body=body
                ).execute()
                log.info(f"[SORT]   -> {folder_name}")
                sorted_count += 1
                stats["total_sorted"] += 1
            except HttpError as e:
                log.warning(f"Failed to sort {msg['id']}: {e}")

        if sorted_count:
            log.info(f"Sorted {sorted_count} | All-time: {stats['total_sorted']}")

    except HttpError as e:
        if e.resp.status == 429:
            log.warning("Rate limited — waiting 60s...")
            time.sleep(60)
        else:
            log.error(f"Sort error: {e}")

    return sorted_count

# ── Auto-start installer ──────────────────────────────────────────────────────

def install_autostart():
    """Register this script as a Windows Task Scheduler startup task."""
    script   = BASE_DIR / "gmail_manager.py"
    vbs_path = BASE_DIR / "start_hidden.vbs"
    vbs_path.write_text(
        f'CreateObject("WScript.Shell").Run """"{sys.executable}"""" """"{script}"""", 0, False\n',
        encoding="utf-8",
    )
    cmd = [
        "schtasks", "/Create", "/F",
        "/TN", "GmailManager",
        "/TR", f'wscript.exe "{vbs_path}"',
        "/SC", "ONLOGON",
        "/RL", "HIGHEST",
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode == 0:
        print("Registered as Windows startup task: GmailManager")
        print("Gmail Manager will now start automatically at every login.")
        print("To remove:  schtasks /Delete /TN GmailManager /F")
    else:
        print("Could not register startup task:")
        print(result.stderr.strip() or result.stdout.strip())

# ── Main loop ─────────────────────────────────────────────────────────────────

def main():
    args = sys.argv[1:]

    if "--setup" in args:
        from setup_wizard import run_setup
        run_setup()
        return

    if "--install" in args:
        install_autostart()
        return

    # Auto-run setup if config or credentials are missing
    if not CONFIG_FILE.exists() or not CREDENTIALS_FILE.exists():
        log.info("First run detected — launching setup wizard...")
        try:
            from setup_wizard import run_setup
            run_setup()
        except Exception as e:
            log.error(f"Setup failed: {e}")
        return

    global _config_mtime
    cfg = load_config()
    _config_mtime = CONFIG_FILE.stat().st_mtime

    interval = cfg["check_interval"]

    log.info("=" * 60)
    log.info("  Gmail Manager — Starting")
    log.info(f"  Check interval  : every {interval}s")
    log.info(f"  Delete mode     : {'Trash' if cfg['trash_instead_of_delete'] else 'Permanent'}")
    log.info(f"  Auto-delete     : {len(cfg['auto_delete_categories'])} category(s)")
    log.info(f"  Empty trash     : {'ON' if cfg['empty_trash'] else 'OFF'}")
    log.info(f"  Folder sort     : {'ON (by=' + cfg['folder_by'] + ')' if cfg['enable_folder_sort'] else 'OFF'}")
    log.info(f"  Config hot-reload: ON (edit config.json anytime — no restart needed)")
    log.info("=" * 60)

    service = get_gmail_service()

    stats = {
        "total_deleted": 0,
        "total_purged":  0,
        "total_sorted":  0,
        "start_time":    datetime.now(),
    }

    cycle = 0
    while True:
        cycle += 1
        log.debug(f"Cycle #{cycle}")

        # Hot-reload config if the file changed
        cfg = reload_config_if_changed(cfg)
        interval = cfg["check_interval"]

        try:
            _, service = scan_and_clean(service, cfg, stats)
            empty_trash(service, cfg, stats)
            scan_and_sort(service, cfg, stats)
        except Exception as e:
            log.error(f"Unexpected error in cycle #{cycle}: {e}", exc_info=True)
            log.info("Continuing to next cycle...")

        uptime = datetime.now() - stats["start_time"]
        h, rem = divmod(int(uptime.total_seconds()), 3600)
        m      = rem // 60

        log.info(
            f"Sleeping {interval}s | Uptime: {h}h {m}m | "
            f"Deleted: {stats['total_deleted']} | "
            f"Purged: {stats['total_purged']} | "
            f"Sorted: {stats['total_sorted']}"
        )
        time.sleep(interval)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        log.info("Stopped by user.")
    except SystemExit:
        pass
    except Exception as e:
        log.critical(f"Fatal error: {e}", exc_info=True)
