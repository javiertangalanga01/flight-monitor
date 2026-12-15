# Flight Monitor

Automatic flight monitor for Germany–Argentina trips, combining **Google Flights** searches with public travel-deal RSS feeds. No paid API or API key is required for the RSS sources.

Get Telegram alerts for public deal-site posts and flight results below your configured threshold. Email and macOS notifications are optional.

## Features

- Monitors round-trip flights across multiple German origin airports and Argentina destinations on Google Flights
- Discovers Argentina-related travel-deal posts from public RSS feeds
- Configurable date ranges, trip duration, and price thresholds
- Multi-channel alerts: **email** (HTML), **Telegram**, **macOS notifications**
- Direct Google Flights booking links in every alert
- Price history tracking (JSONL)
- Runs automatically via macOS LaunchAgent (or cron/systemd)

## Requirements

- Python 3.10 or newer
- Windows 10/11, macOS, or Linux
- Internet connection
- Telegram bot token and chat ID for Telegram alerts (optional until you configure alerts)
- A Gmail App Password only if you choose to enable email alerts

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

The Windows setup creates an isolated Python environment, installs the dependencies and the Chromium browser used by Playwright, and creates `config.json` only if it does not already exist. It does not configure automatic scheduling; that can be added later with Windows Task Scheduler.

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
| `email_to`, `email_from`, `email_app_password` | Optional email alert settings | leave blank to disable |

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

The feed reader uses HTTPS, an explicit source-host allowlist, bounded response size, short request timeouts, redirect validation, recent-item filtering and a local deduplication file. It does not use a paid API, browser automation, proxy, login, CAPTCHA handling or payment method. A feed that is unavailable is logged and skipped; Google Flights monitoring continues.

## How It Works

1. Checks the configured public deal feeds and sends new Argentina-related flight-deal posts to Telegram as unverified leads.
2. Generates departure/return date combinations based on your configuration.
3. Searches a limited batch of round-trip combinations on Google Flights and rotates through the full list between runs.
4. Searches return-leg details for the selected combinations.
5. Filters by maximum stops, removes duplicates, and sorts by price.
6. If a Google Flights result is below the threshold, sends an email, Telegram message, and macOS notification (where configured).
7. Saves price history to `price_history.jsonl` and deal records to `deals.txt`.

The example configuration is set to Germany → Buenos Aires (EZE/AEP) or Rosario (ROS), departures in March 2027, 12–17 nights, one adult, up to three stops, and up to 12 round-trip combinations per run. It checks every six hours and spreads the combinations over multiple runs to avoid one large burst of searches. With the current sample interval this is a broad, rotating scan rather than an exhaustive live search of every date every six hours. The price threshold is not a final price guarantee.

**Important limitations:** baggage allowance, transfer protection/self-transfer, and final checkout price are not verified by the current Google Flights scraper. Every result is flagged to remind you to check the seller's final fare before booking.

## Local testing

```powershell
.\.venv\Scripts\python.exe -m py_compile monitor.py deal_sources.py test_deal_sources.py
.\.venv\Scripts\python.exe -m unittest -v test_deal_sources.py
```

## License

MIT
