"""
Gmail Manager
=============
Monitors your Gmail inbox and automatically:
  - Removes spam, promotional, and unwanted emails
  - Sorts inbox emails into label-folders by sender

Run setup first if you haven't already:
    python setup_wizard.py

Then start the manager:
    python gmail_manager.py
"""

import sys
import os
import time
import logging
import json
import re
from datetime import datetime

# Force UTF-8 so emoji display correctly on all terminals (especially Windows)
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

try:
    from google.auth.transport.requests import Request
    from google.auth.exceptions import RefreshError
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow
    from googleapiclient.discovery import build
    from googleapiclient.errors import HttpError
except ImportError:
    print("\nMissing required packages. Please run setup first:")
    print("    python setup_wizard.py\n")
    sys.exit(1)

# ── File paths ────────────────────────────────────────────────────────────────

CONFIG_FILE      = "config.json"
CREDENTIALS_FILE = "credentials.json"
TOKEN_FILE       = "token.json"
LOG_FILE         = "gmail_manager.log"
SCOPES           = ["https://mail.google.com/"]

# ── Load config ───────────────────────────────────────────────────────────────

def load_config():
    if not os.path.exists(CONFIG_FILE):
        print(f"\nNo config file found ({CONFIG_FILE}).")
        print("Please run setup first:  python setup_wizard.py\n")
        sys.exit(1)

    with open(CONFIG_FILE, encoding="utf-8") as f:
        cfg = json.load(f)

    # Provide defaults for any keys missing from older config files
    defaults = {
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
    for key, value in defaults.items():
        cfg.setdefault(key, value)

    return cfg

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

# ── Authentication ────────────────────────────────────────────────────────────

def get_gmail_service():
    creds = None

    if os.path.exists(TOKEN_FILE):
        creds = Credentials.from_authorized_user_file(TOKEN_FILE, SCOPES)

    if not creds or not creds.valid:
        refreshed = False
        if creds and creds.expired and creds.refresh_token:
            log.info("Refreshing access token...")
            try:
                creds.refresh(Request())
                refreshed = True
            except RefreshError as e:
                log.warning(
                    f"Token refresh failed ({e}). Re-authorizing via browser..."
                )
                creds = None
                try:
                    os.remove(TOKEN_FILE)
                except OSError:
                    pass

        if not refreshed:
            if not os.path.exists(CREDENTIALS_FILE):
                print(f"\ncredentials.json not found.")
                print("Please run setup:  python setup_wizard.py\n")
                sys.exit(1)
            log.info("Opening browser for Gmail authorization...")
            flow = InstalledAppFlow.from_client_secrets_file(CREDENTIALS_FILE, SCOPES)
            creds = flow.run_local_server(port=0)

        with open(TOKEN_FILE, "w") as f:
            f.write(creds.to_json())
        log.info("Token saved.")

    service = build("gmail", "v1", credentials=creds)
    profile = service.users().getProfile(userId="me").execute()
    log.info(f"Connected to Gmail: {profile.get('emailAddress', '')}")
    return service

# ── Spam / deletion ───────────────────────────────────────────────────────────

def build_delete_query(cfg):
    parts = list(cfg["auto_delete_categories"])
    for sender in cfg["blocked_senders"]:
        parts.append(f"from:{sender}")
    for keyword in cfg["blocked_keywords"]:
        parts.append(f'subject:"{keyword}"')
    return " OR ".join(parts) if parts else None


def get_message_headers(service, msg_id, headers_wanted):
    try:
        msg = service.users().messages().get(
            userId="me", id=msg_id, format="metadata",
            metadataHeaders=headers_wanted,
        ).execute()
        headers = {h["name"]: h["value"] for h in msg["payload"]["headers"]}
        return msg, headers
    except Exception:
        return None, {}


def delete_message(service, cfg, msg_id, sender, subject):
    try:
        if cfg["trash_instead_of_delete"]:
            service.users().messages().trash(userId="me", id=msg_id).execute()
            log.info(f"[TRASH]  {sender[:50]}  |  {subject[:60]}")
        else:
            service.users().messages().delete(userId="me", id=msg_id).execute()
            log.info(f"[DELETE] {sender[:50]}  |  {subject[:60]}")
        return True
    except HttpError as e:
        log.warning(f"Failed to remove {msg_id}: {e}")
        return False


def scan_and_clean(service, cfg, stats):
    query = build_delete_query(cfg)
    if not query:
        return 0

    deleted = 0
    try:
        results = service.users().messages().list(
            userId="me", q=query, maxResults=500
        ).execute()
        messages = results.get("messages", [])

        if not messages:
            log.debug("No matching emails found.")
            return 0

        log.info(f"Found {len(messages)} email(s) to remove...")

        for msg in messages:
            _, headers = get_message_headers(service, msg["id"], ["From", "Subject"])
            sender  = headers.get("From", "Unknown")
            subject = headers.get("Subject", "(no subject)")
            if delete_message(service, cfg, msg["id"], sender, subject):
                deleted += 1
                stats["total_deleted"] += 1

        if deleted:
            log.info(f"Removed {deleted} email(s) | All-time: {stats['total_deleted']}")

    except HttpError as e:
        if e.resp.status == 429:
            log.warning("Rate limited — waiting 60s...")
            time.sleep(60)
        else:
            log.error(f"Gmail API error: {e}")

    return deleted


def empty_trash(service, cfg, stats):
    if not cfg["empty_trash"]:
        return 0

    query = "in:trash"
    days = cfg["empty_trash_older_than_days"]
    if days > 0:
        query += f" older_than:{days}d"

    purged = 0
    try:
        message_ids = []
        page_token = None
        while True:
            results = service.users().messages().list(
                userId="me", q=query, maxResults=500, pageToken=page_token
            ).execute()
            message_ids.extend(m["id"] for m in results.get("messages", []))
            page_token = results.get("nextPageToken")
            if not page_token:
                break

        if not message_ids:
            return 0

        log.info(f"Permanently deleting {len(message_ids)} message(s) from Trash...")

        for i in range(0, len(message_ids), 1000):
            chunk = message_ids[i:i + 1000]
            try:
                service.users().messages().batchDelete(
                    userId="me", body={"ids": chunk}
                ).execute()
                purged += len(chunk)
                stats["total_purged"] += len(chunk)
            except HttpError as e:
                if e.resp.status == 429:
                    log.warning("Rate limited during trash purge — waiting 60s...")
                    time.sleep(60)
                elif e.resp.status == 403:
                    log.error(
                        "Permission denied on batchDelete. Delete token.json and "
                        "re-authorize, then restart."
                    )
                    return purged
                else:
                    log.error(f"batchDelete error: {e}")

        if purged:
            log.info(f"Emptied {purged} from Trash | All-time purged: {stats['total_purged']}")

    except HttpError as e:
        log.error(f"Gmail API error emptying trash: {e}")

    return purged

# ── Folder sorting ────────────────────────────────────────────────────────────

_label_cache: dict = {}


def _sanitize(name: str) -> str:
    for ch in "\\{}":
        name = name.replace(ch, "_")
    return name.strip()


def get_or_create_label(service, label_name: str):
    if label_name in _label_cache:
        return _label_cache[label_name]

    try:
        if not _label_cache:
            resp = service.users().labels().list(userId="me").execute()
            for lbl in resp.get("labels", []):
                _label_cache[lbl["name"]] = lbl["id"]

        if label_name in _label_cache:
            return _label_cache[label_name]

        created = service.users().labels().create(
            userId="me",
            body={
                "name": label_name,
                "labelListVisibility": "labelShow",
                "messageListVisibility": "show",
            },
        ).execute()
        _label_cache[label_name] = created["id"]
        log.info(f"Created folder: {label_name}")
        return created["id"]

    except HttpError as e:
        log.warning(f"Could not create label '{label_name}': {e}")
        return None


def _folder_name(service, cfg, msg_id: str) -> str:
    prefix     = cfg["folder_prefix"]
    folder_by  = cfg["folder_by"]

    try:
        if folder_by == "category":
            msg, _ = get_message_headers(service, msg_id, ["From"])
            if msg:
                for lid in msg.get("labelIds", []):
                    if lid.startswith("CATEGORY_"):
                        return prefix + _sanitize(lid.replace("CATEGORY_", "").lower())
            return prefix + "uncategorized"

        elif folder_by == "date":
            _, headers = get_message_headers(service, msg_id, ["Date"])
            raw_date = headers.get("Date", "")
            try:
                from email.utils import parsedate_to_datetime
                return prefix + parsedate_to_datetime(raw_date).strftime("%Y-%m")
            except Exception:
                return prefix + "unknown-date"

        else:
            _, headers = get_message_headers(service, msg_id, ["From"])
            from_header = headers.get("From", "unknown@unknown")
            match = re.search(r"[\w.+\-]+@[\w.\-]+", from_header)
            address = match.group(0).lower() if match else from_header.lower()

            if folder_by == "sender_email":
                return prefix + _sanitize(address)
            else:
                return prefix + _sanitize(address.split("@")[-1])

    except Exception as e:
        log.warning(f"Could not determine folder for {msg_id}: {e}")
        return prefix + "unsorted"


def sort_into_folder(service, cfg, msg_id: str) -> bool:
    folder_name = _folder_name(service, cfg, msg_id)
    label_id = get_or_create_label(service, folder_name)
    if not label_id:
        return False

    try:
        body: dict = {"addLabelIds": [label_id]}
        if cfg["folder_archive"]:
            body["removeLabelIds"] = ["INBOX"]
        service.users().messages().modify(
            userId="me", id=msg_id, body=body
        ).execute()
        log.info(f"[SORT]   -> {folder_name}")
        return True
    except HttpError as e:
        log.warning(f"Failed to sort {msg_id}: {e}")
        return False


def scan_and_sort(service, cfg, stats):
    if not cfg["enable_folder_sort"]:
        return 0

    sorted_count = 0
    try:
        results = service.users().messages().list(
            userId="me", q=cfg["folder_sort_query"], maxResults=500
        ).execute()
        messages = results.get("messages", [])

        if not messages:
            log.debug("No inbox emails to sort.")
            return 0

        log.info(f"Sorting {len(messages)} inbox email(s)...")

        for msg in messages:
            if sort_into_folder(service, cfg, msg["id"]):
                sorted_count += 1
                stats["total_sorted"] += 1

        if sorted_count:
            log.info(f"Sorted {sorted_count} email(s) | All-time: {stats['total_sorted']}")

    except HttpError as e:
        if e.resp.status == 429:
            log.warning("Rate limited — waiting 60s...")
            time.sleep(60)
        else:
            log.error(f"Gmail API error during sort: {e}")

    return sorted_count

# ── Main loop ─────────────────────────────────────────────────────────────────

def main():
    cfg = load_config()

    interval = cfg["check_interval"]

    log.info("=" * 60)
    log.info("  Gmail Manager — Starting")
    log.info(f"  Check interval  : every {interval}s")
    log.info(f"  Delete mode     : {'Trash' if cfg['trash_instead_of_delete'] else 'Permanent'}")
    log.info(f"  Auto-delete     : {len(cfg['auto_delete_categories'])} categorie(s)")
    log.info(f"  Blocked senders : {len(cfg['blocked_senders'])}")
    log.info(f"  Empty trash     : {'ON' if cfg['empty_trash'] else 'OFF'}")
    log.info(f"  Folder sort     : {'ON (by=' + cfg['folder_by'] + ')' if cfg['enable_folder_sort'] else 'OFF'}")
    log.info("=" * 60)

    service = get_gmail_service()

    stats = {
        "total_deleted": 0,
        "total_purged": 0,
        "total_sorted": 0,
        "start_time": datetime.now(),
    }

    cycle = 0
    while True:
        cycle += 1
        log.debug(f"Cycle #{cycle}")

        scan_and_clean(service, cfg, stats)
        empty_trash(service, cfg, stats)
        scan_and_sort(service, cfg, stats)

        uptime = datetime.now() - stats["start_time"]
        h, rem  = divmod(int(uptime.total_seconds()), 3600)
        m       = rem // 60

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
        log.critical(f"Unexpected error: {e}", exc_info=True)
