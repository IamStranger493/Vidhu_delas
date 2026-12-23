# Accha Telugu Amazon Deals Telegram Bot (Option B - 100% Free & Policy-Safe)

Picks products from your **Google Sheet (CSV)** or `products.json`, attaches your **Amazon Associate Tag** (`?tag=yourtag-21`), generates a crisp **Accha Telugu** deal post via Google Gemini Free Tier, and publishes it to your **Telegram Channel**.

## Setup Steps

### 1. Declare Your Telegram Channel in Amazon Associates
1. Log in to [Amazon.in Associates Central](https://affiliate-program.amazon.in/).
2. Go to **Account Settings → Edit Your Website and Mobile App List**.
3. Add your Telegram channel URL (e.g. `https://t.me/your_deals_channel`) and save.

### 2. Create Your Product Queue (Google Sheet — Easiest!)
1. Create a Google Sheet with row 1 headers: `title`, `url`, `price_note`, `category`
2. Add Amazon.in product links whenever you find good deals.
3. Click **File → Share → Publish to web → Comma-separated values (.csv)** and copy the URL (`PRODUCTS_CSV_URL`).
*(Alternatively, you can add products directly to `products.json` in this repo.)*

### 3. Deploy on GitHub
1. Push `amazon-deals-bot` to a new GitHub repository.
2. Add these **Repository secrets** (`Settings → Secrets and variables → Actions`):
   - `GEMINI_API_KEY`
   - `TELEGRAM_BOT_TOKEN`
   - `TELEGRAM_CHANNEL_ID`
   - `AMAZON_ASSOCIATE_TAG` (e.g. `yourtag-21`)
   - `PRODUCTS_CSV_URL` *(optional — if omitted, uses `products.json`)*
3. Optionally trigger on a custom interval using `cron-job.org` (just like `telugu-news-bot`).
