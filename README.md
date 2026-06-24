# Gmail Manager

Automatically clean and organize your Gmail inbox using the Gmail API.

- Removes spam, promotional, and unwanted emails on a schedule
- Sorts inbox emails into label-folders by sender, domain, category, or date
- Safely moves emails to Trash (recoverable) or permanently deletes them
- Auto-empties Trash after a configurable number of days
- Runs silently in the background — set it and forget it

## Quickstart

**1. Install Python 3.8+** from https://python.org if you don't have it.

**2. Download or clone this repo:**
```
git clone https://github.com/BIGMOS/gmail-manager.git
cd gmail-manager
```

**3. Run the main script — it handles everything automatically:**
```
python gmail_manager.py
```

On first run it detects that setup hasn't been done and launches the setup wizard automatically. The wizard will:
- Install all required packages (no manual `pip install` needed)
- Open Google Cloud Console in your browser with step-by-step instructions
- Auto-detect your credentials file if it's in your Downloads folder
- Ask how you want your email managed (plain-English questions, no coding)
- Connect to your Gmail account via Google's login page
- Optionally register Gmail Manager to start automatically at Windows login

After setup, the manager runs and checks your inbox on the interval you chose.

**To re-run setup at any time:**
```
python gmail_manager.py --setup
```

**To register as a Windows startup task:**
```
python gmail_manager.py --install
```

## What gets removed

| Category | Default |
|---|---|
| Spam | Removed |
| Promotions / marketing | Removed |
| Forum digests | Off (opt-in during setup) |
| Custom blocked senders | Add to `config.json` |
| Custom blocked keywords | Add to `config.json` |

## Folder sorting

When enabled, every inbox email is automatically filed into a Gmail label-folder named after the sender's domain (e.g. `amazon.com`, `linkedin.com`). Labels appear as folders in the Gmail sidebar. Emails can optionally be archived out of the inbox at the same time.

Sorting options (set during setup):
- **Sender domain** — one folder per domain (default)
- **Sender email** — one folder per address
- **Gmail category** — promotions, updates, social, etc.
- **Month received** — e.g. `2026-06`

## Configuration

All settings are stored in `config.json` and can be edited at any time without touching any code. Re-run `setup_wizard.py` to reconfigure interactively.

Key settings:

```json
{
  "check_interval": 60,
  "trash_instead_of_delete": true,
  "empty_trash": true,
  "empty_trash_older_than_days": 7,
  "enable_folder_sort": true,
  "folder_by": "sender_domain",
  "folder_archive": true,
  "blocked_senders": [],
  "blocked_keywords": []
}
```

## Automation features

- **Self-bootstrapping** — `gmail_manager.py` installs missing packages and launches setup automatically on first run. No manual steps.
- **Config hot-reload** — edit `config.json` while the manager is running and changes take effect on the next cycle. No restart needed.
- **Auto-reconnect** — expired tokens are refreshed automatically. If a refresh fails, a new browser login is triggered without crashing.
- **Exponential backoff** — transient errors and rate limits are retried automatically with increasing delays.
- **Windows auto-start** — optionally registers as a Task Scheduler startup task so it runs at every login with no terminal window.
- **Error recovery** — unexpected errors in a cycle are logged and skipped; the manager keeps running.

## Files

| File | Description |
|---|---|
| `gmail_manager.py` | Main script — the only file you need to run |
| `setup_wizard.py` | Setup wizard (auto-launched on first run, or via `--setup`) |
| `config.json` | Your settings (created by setup, hot-reloaded on change) |
| `requirements.txt` | Python package dependencies (auto-installed) |
| `credentials.json` | Your Google API credentials (you provide during setup) |
| `token.json` | Saved Gmail login token (created automatically) |
| `start_hidden.vbs` | Windows launcher that runs the manager with no terminal window |

## Requirements

- Python 3.8+
- A Google account
- Free Google Cloud project with Gmail API enabled (setup wizard walks you through this)

## Privacy

Your email is never sent anywhere outside your own machine. The script communicates directly with Google's Gmail API using your own credentials. No third-party servers are involved.

## License

MIT
