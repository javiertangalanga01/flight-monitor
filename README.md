# Flight Monitor

Automatic flight monitor for Germany–Argentina trips, combining **Google Flights** searches with public travel-deal RSS feeds. No paid API or API key is required for the RSS sources.

Get Telegram alerts for public deal-site posts and flight results below your configured threshold. Email and macOS notifications are optional.

## Features

- Stores a flexible Germany–Argentina route/date plan for later, explicitly permitted fare-search integrations
- Keeps the original Google Flights browser scraper disabled by default
- Discovers Argentina-related travel-deal posts from public RSS feeds
- Configurable date ranges, trip duration, and price thresholds
- Multi-channel alerts: **email** (HTML), **Telegram**, **macOS notifications**
- Local publication deduplication and price history for optional flight-search results
- Runs automatically via macOS LaunchAgent (or cron/systemd)

## Requirements

- Python 3.10 or newer
- Windows 10/11, macOS, or Linux
- Internet connection
- Telegram bot token and chat ID for Telegram alerts (optional until you configure alerts)
- A dedicated Gmail inbox and its App Password only if you choose to enable email-alert reading

## Quick Start

### Windows 10/11

1. Download or clone this repository.
2. Open PowerShell in the project folder.
3. Run:

```powershell
powershell -ExecutionPolicy Bypass -File .\setup_windows.ps1
```

4. Add your Telegram bot token and chat ID to your local `config.json` (never commit or send the token in chat).
5. Double-click `run_windows.bat` for a manual check.

The Windows setup creates an isolated Python environment, installs only the core RSS dependencies, and creates `config.json` only if it does not already exist. It does not install a browser or enable automated Google Flights browsing. It also does not configure automatic scheduling; that can be added later with Windows Task Scheduler.

### macOS / Linux

```bash
git clone https://github.com/javiertangalanga01/flight-monitor.git
cd flight-monitor
./setup.sh
```

## Configuration

All settings are in `config.json` (created from `config.example.json` on first run).

| Field | Description | Example |
|---|---|---|
| `origins` | German departure airports | `["FRA", "BER", "MUC", "DUS", "HAM", "LEJ", "STR", "CGN"]` |
| `destinations` | Argentina destination airports | `["EZE", "AEP", "ROS"]` |
| `date_from` / `date_to` | Flexible departure-date window | `"2027-03-01" / "2027-03-31"` |
| `nights_min` / `nights_max` | Trip duration in nights | `12 / 17` |
| `adults` | Number of adult passengers | `1` |
| `price_threshold_pp` | Round-trip alert threshold per person | `900` |
| `max_stops` | Maximum number of stops accepted | `3` |
| `sample_every_n_days` | Interval between sampled departure dates | `5` |
| `delay_between_searches` | Pause in seconds between Google Flights searches | `10` |
| `check_interval_hours` | Hours between scheduled checks | `6` |
| `max_round_trip_combinations_per_run` | Number of date/route combinations searched per run | `12` |
| `deal_feeds` | Public RSS feeds for deal discovery | see `config.example.json` |
| `deal_feed_lookback_hours` | Ignore RSS posts older than this window | `168` |
| `deal_feed_max_alerts` | Maximum RSS items per Telegram message | `5` |
| `telegram_bot_token` / `telegram_chat_id` | Telegram bot credentials (keep private) | `""` / `""` |
| `email_to`, `email_from`, `email_app_password` | Optional outgoing email notifications | leave blank to disable |
| `imap_alerts_enabled` | Read price alerts from dedicated Gmail inbox | `false` (default) |
| `imap_allowed_senders` | Exact sender addresses permitted to trigger Telegram alerts | `[]` until configured |
| `imap_lookback_days` | How far back to inspect new email | `14` |
| `imap_max_messages_per_poll` | Maximum recent emails inspected per check | `30` |
| `enable_google_flights_scraper` | Browser-based Google Flights access | `false` (default; intentionally disabled)

### Environment Variables

Secrets can also be set via environment variables (they override `config.json`):

| Variable | Overrides |
|---|---|
| `FLIGHT_EMAIL_TO` | `email_to` |
| `FLIGHT_EMAIL_FROM` | `email_from` |
| `FLIGHT_EMAIL_CC` | `email_cc` |
| `FLIGHT_EMAIL_PASSWORD` | `email_app_password` |
| `FLIGHT_TELEGRAM_TOKEN` | `telegram_bot_token` |
| `FLIGHT_TELEGRAM_CHAT_ID` | `telegram_chat_id` |
| `FLIGHT_IMAP_USERNAME` | Dedicated IMAP mailbox username (optional override) |
| `FLIGHT_IMAP_PASSWORD` | Dedicated IMAP app password (optional override) |

## Optional email alerts

Email is not required; Telegram is the intended alert channel. Only set these fields if you choose to enable Gmail SMTP notifications.

Google requires an **App Password** for SMTP access (regular password won't work):

1. Go to [myaccount.google.com](https://myaccount.google.com)
2. **Security** → **2-Step Verification** (enable it if not already)
3. **Security** → **App passwords**
4. Create a new app password (select "Mail" or "Other")
5. Copy the 16-character password into `config.json` → `email_app_password`

## Telegram Notifications

Telegram is the recommended alert channel. Keep the bot token private and never paste it into a public issue or commit.

1. Open Telegram, search for **@BotFather**
2. Send `/newbot`, follow the prompts, copy the **bot token**
3. Search for **@userinfobot**, send `/start` to get your **chat ID**
4. Add both values to `config.json`

## Useful Commands

```bash
# Manual test run
./venv/bin/python3 ./monitor.py

# View live logs
tail -f ./monitor.log

# View price history
cat ./price_history.jsonl

# View found deals
cat ./deals.txt

# Stop the monitor (macOS)
launchctl unload ~/Library/LaunchAgents/com.flightmonitor.plist

# Restart the monitor (macOS)
launchctl unload ~/Library/LaunchAgents/com.flightmonitor.plist && \
launchctl load ~/Library/LaunchAgents/com.flightmonitor.plist
```

## Public deal-site discovery

The monitor can read public RSS/Atom feeds from Travel-Dealz.de, Travel-Dealz.com, Fly4free and Mydealz. It filters titles and summaries for flight-related terms and Argentina, Buenos Aires, Rosario or the airport codes EZE/AEP/ROS. New matching posts can be sent to Telegram independently of Google Flights date searches.

**Important:** an RSS post is only a lead, not a confirmed available fare. Prices, dates, baggage allowance, transfer protection and final checkout price must be checked on the publisher or seller page. RSS monitoring does not automatically search or extract fares from metasearch engines.

The feed reader uses HTTPS, an explicit source-host allowlist, bounded response size, short request timeouts, redirect validation, recent-item filtering and a local deduplication file. It does not use a paid API, browser automation, proxy, login, CAPTCHA handling or payment method. A feed that is unavailable is logged and skipped.

### Google Flights browser access is off by default

The existing Google Flights Playwright scraper is retained as a separate, optional component, but `enable_google_flights_scraper` defaults to `false`. This is deliberate: before enabling automated browser access, check the website's current terms and robots rules. If disabled, the program checks only the configured RSS sources and exits without opening Google Flights. No automated Google Flights search is performed by the default setup.

## Dedicated inbox for metasearcher price alerts

This optional bridge reads price-alert emails from a separate Gmail account and forwards a short notification to Telegram. It is **off by default** and does not use your personal mailbox.

### One-time setup

1. Create a new Gmail account used only for flight alerts. Do not use your everyday account.
2. Enable Google 2-Step Verification on that account.
3. In the Google Account security settings, create an App Password for this dedicated mailbox. Google says App Passwords require 2-Step Verification and are a less-secure compatibility option; use them only for this isolated inbox. If Google does not offer the option, do not weaken account security to force it.
4. On your Windows computer, run:

```powershell
.\.venv\Scripts\python.exe save_imap_credentials.py
```

The password input is hidden. The script stores the credentials in the operating system's credential vault; it never writes them to `config.json` or to Git. To remove the saved credentials later, run:

```powershell
.\.venv\Scripts\python.exe save_imap_credentials.py --delete
```

5. Create price alerts in the travel sites you choose, and set their notification destination to this dedicated Gmail address. Skyscanner and KAYAK document their own email price-alert features.
6. When the first alert from a service arrives, inspect its exact sender address in Gmail. Add only that exact address to `imap_allowed_senders` in your local `config.json`, then set `imap_alerts_enabled` to `true`.

Example local configuration (use the actual sender addresses shown in your own inbox):

```json
{
  "imap_alerts_enabled": true,
  "imap_allowed_senders": [
    "price-alerts@example.com"
  ],
  "imap_lookback_days": 14,
  "imap_max_messages_per_poll": 30
}
```

### Read-only and privacy safeguards

- Connects only to Gmail's IMAP server over TLS on port 993.
- Opens INBOX in IMAP read-only mode and uses `BODY.PEEK`; it does not mark mail as read, move, delete, send, or change messages.
- Fetches headers and only the first simple text MIME part, with an 8 KB body limit. Nested/unsupported MIME parts are skipped. Attachments are never fetched.
- Requires an exact sender-address allowlist before forwarding anything.
- Filters for flight-related text and Argentina/Buenos Aires/Rosario, strips URLs from the preview, and forwards only the subject plus a short excerpt.
- Keeps only hashed message identifiers locally for deduplication; it does not save whole emails.
- If Telegram does not accept a notification, the matching email remains eligible for a later retry.

**Credential boundary:** IMAP access is read-only in this program, but a Google App Password is not a provider-issued, read-only OAuth token. It is a mail-app credential for that dedicated Google account. This is why the mailbox should contain only price alerts and nothing personal. Never put the App Password in GitHub or send it to ChatGPT.

Google documents that IMAP is always enabled for personal Gmail accounts and that App Passwords require 2-Step Verification. See the [Gmail IMAP help](https://support.google.com/mail/answer/7126229) and [Google App Password help](https://support.google.com/accounts/answer/185833).

## Metasearcher alerts

For metasearchers that do not provide an open, free API or RSS feed, prefer their own alert feature rather than crawling their search pages. Examples to investigate include Skyscanner, KAYAK, Trabber, Turismocity and Despegar. The optional dedicated-Gmail IMAP reader described above can relay approved alert emails; it does not crawl metasearch pages or automatically create the alerts.

## How It Works

1. Checks the configured public deal feeds and sends new Argentina-related flight-deal posts to Telegram as unverified leads.
2. Checks the dedicated Gmail inbox in read-only mode (only when enabled and only for exact approved senders).
3. Generates departure/return date combinations based on your configuration.
4. If (and only if) Google Flights browser access has been explicitly enabled in the local configuration, searches a limited batch of round-trip combinations and rotates through the full list between runs.
5. If that optional search is enabled, searches return-leg details for the selected combinations.
6. Filters by maximum stops, removes duplicates, and sorts by price.
7. If optional Google Flights results are found below the threshold, sends a Telegram message and optional desktop notification.
8. Saves price history to `price_history.jsonl` and deal records to `deals.txt`.

The example configuration is set to Germany → Buenos Aires (EZE/AEP) or Rosario (ROS), departures in March 2027, 12–17 nights, one adult, up to three stops, and up to 12 round-trip combinations per run. It checks every six hours. Google Flights browser access is disabled, so the default setup currently runs RSS deal discovery only; the route/date settings are ready for any later, permitted fare-search integration.

**Important limitations:** RSS posts are not live fare quotes. Baggage allowance, transfer protection/self-transfer, and final checkout price are not currently verified. Every result is a lead to check on the publisher or seller's page.

## Local testing

```powershell
.\.venv\Scripts\python.exe -m py_compile monitor.py deal_sources.py email_alerts.py save_imap_credentials.py test_deal_sources.py test_email_alerts.py
.\.venv\Scripts\python.exe -m unittest -v test_deal_sources.py test_email_alerts.py
```

## License

MIT
