# Flight Monitor

Automatic flight monitor for Germany–Argentina trips, combining **Google Flights** searches with public travel-deal RSS feeds. No paid API or API key is required for the RSS sources.

Get email, Telegram, and macOS notifications when prices drop below your threshold.

## Features

- Monitors round-trip flights across multiple German origin airports and Argentina destinations on Google Flights
- Discovers Argentina-related travel-deal posts from public RSS feeds
- Configurable date ranges, trip duration, and price thresholds
- Multi-channel alerts: **email** (HTML), **Telegram**, **macOS notifications**
- Direct Google Flights booking links in every alert
- Price history tracking (JSONL)
- Runs automatically via macOS LaunchAgent (or cron/systemd)

## Requirements

- Python 3.8+
- macOS (for LaunchAgent auto-scheduling; Linux works with cron)
- A Gmail account with an [App Password](#gmail-app-password)

## Quick Start

```bash
git clone https://github.com/YOUR_USERNAME/flight-monitor.git
cd flight-monitor
./setup.sh
```

The setup script will:
1. Create `config.json` from the template and ask for your email/password
2. Install Python dependencies in a virtual environment
3. Configure automatic execution via macOS LaunchAgent

## Configuration

All settings are in `config.json` (created from `config.example.json` on first run).

| Field | Description | Example |
|---|---|---|
| `origins` | List of departure airport IATA codes | `["MXP", "LIN", "BGY"]` |
| `destination` | Destination airport IATA code | `"MLE"` |
| `date_from` | Start of travel date range | `"2027-01-01"` |
| `date_to` | End of travel date range | `"2027-02-28"` |
| `nights_min` | Minimum trip duration (nights) | `7` |
| `nights_max` | Maximum trip duration (nights) | `10` |
| `adults` | Number of adult passengers | `2` |
| `price_threshold_pp` | Alert threshold (per person, round-trip) | `700` |
| `max_stops` | Maximum number of stops | `1` |
| `sample_every_n_days` | Sample departure dates every N days | `5` |
| `delay_between_searches` | Seconds between searches (avoid rate limits) | `4` |
| `email_to` | Recipient email address | `"you@gmail.com"` |
| `email_from` | Sender Gmail address | `"you@gmail.com"` |
| `email_cc` | CC email (optional) | `""` |
| `email_app_password` | Gmail App Password | see below |
| `telegram_bot_token` | Telegram bot token (optional) | `""` |
| `telegram_chat_id` | Telegram chat ID (optional) | `""` |
| `check_interval_hours` | Hours between automatic checks | `12` |
| `deal_feeds` | Public RSS feeds for deal discovery | see `config.example.json` |
| `deal_feed_lookback_hours` | Ignore RSS posts older than this window | `168` |
| `deal_feed_max_alerts` | Maximum RSS items per Telegram message | `5` |
| `destinations` | Argentina airport codes to monitor | `[\"EZE\", \"AEP\", \"ROS\"]` |
| `max_round_trip_combinations_per_run` | Search combinations in each run, rotated over time | `12` |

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

## Gmail App Password

Google requires an **App Password** for SMTP access (regular password won't work):

1. Go to [myaccount.google.com](https://myaccount.google.com)
2. **Security** → **2-Step Verification** (enable it if not already)
3. **Security** → **App passwords**
4. Create a new app password (select "Mail" or "Other")
5. Copy the 16-character password into `config.json` → `email_app_password`

## Telegram Notifications (Optional)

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

The example configuration is set to Germany → Buenos Aires (EZE/AEP) or Rosario (ROS), departures in March 2027, 12–17 nights, one adult, up to three stops, and up to 12 round-trip combinations per run. It checks every six hours and spreads the combinations over multiple runs to avoid a large burst of requests. The price threshold is not a final price guarantee.

**Important limitations:** baggage allowance, transfer protection/self-transfer, and final checkout price are not verified by the current Google Flights scraper. Every result is flagged to remind you to check the seller's final fare before booking.

## License

MIT
