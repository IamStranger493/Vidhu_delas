"""Automated Accha Telugu Amazon Affiliate Deals Bot for Telegram (Option B - Safe Queue)."""

from __future__ import annotations

import argparse
import csv
import hashlib
import html
import io
import json
import os
from pathlib import Path
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

BASE_DIR = Path(__file__).resolve().parent
PRODUCTS_FILE = BASE_DIR / "products.json"
HISTORY_FILE = BASE_DIR / "posted_history.json"
ENV_FILE = BASE_DIR / ".env"

MAX_HISTORY_ITEMS = 1000
USER_AGENT = "AmazonDealsTeluguBot/1.0 (+https://github.com/)"


def load_dotenv(path: Path) -> None:
    """Load key=value pairs from a local .env file if present."""
    if not path.exists():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def make_item_id(title: str, url: str) -> str:
    """Create a stable short hash for deduplicating product posts."""
    normalized = f"{title.strip().lower()}|{url.strip()}"
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:16]


ANY_URL_RE = re.compile(r"https?://[^\s<>\"']+", re.IGNORECASE)

AMAZON_HOSTS = (
    "amazon.in",
    "www.amazon.in",
    "amazon.com",
    "www.amazon.com",
    "amzn.to",
    "amzn.in",
    "amzn.eu",
    "a.co",
    "link.amazon",
    "amzlinks.in",
)

SHORT_LINK_HOSTS = ("amzn.to", "amzn.in", "amzn.eu", "a.co", "link.amazon", "amzlinks.in")


def is_amazon_url(url: str) -> bool:
    """Return True if the URL belongs to Amazon or an Amazon short-link domain."""
    host = urllib.parse.urlsplit(url).netloc.lower()
    return host in AMAZON_HOSTS or host.endswith(".amazon.in")


def detect_store(url: str, title: str = "") -> str:
    """Detect store name from URL or title for cleaner button labels."""
    host = urllib.parse.urlsplit(url).netloc.lower()
    combined = f"{host} {title.lower()}"
    if is_amazon_url(url):
        return "Amazon"
    if "flipkart" in combined or "fkrt" in host:
        return "Flipkart"
    if "myntra" in combined or "myntr" in host:
        return "Myntra"
    if "ajio" in combined:
        return "Ajio"
    return "Online"


def resolve_amazon_url(raw_url: str) -> str:
    """Resolve short Amazon share/affiliate links to canonical amazon.in URLs."""
    url = raw_url.strip()
    parsed = urllib.parse.urlsplit(url)
    if parsed.netloc.lower() not in SHORT_LINK_HOSTS:
        return url
    try:
        req = urllib.request.Request(
            url,
            headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"},
            method="GET",
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.geturl() or url
    except (urllib.error.URLError, TimeoutError):
        return url


def extract_title_from_url(url: str) -> str:
    """Extract a readable product title from an Amazon URL slug when no text is given."""
    path = urllib.parse.urlsplit(url).path.strip("/")
    parts = [p for p in path.split("/") if p]
    if "dp" in parts:
        idx = parts.index("dp")
        if idx > 0 and parts[idx - 1] not in ("gp", "product"):
            return parts[idx - 1].replace("-", " ").strip()
    return "Amazon Special Deal"


def attach_affiliate_tag(raw_url: str, associate_tag: str) -> str:
    """Attach Amazon Associate tag for Amazon URLs; preserve EarnKaro/other links untouched."""
    url = raw_url.strip()
    if not is_amazon_url(url):
        return url
    url = resolve_amazon_url(url)
    if not associate_tag:
        return url
    parsed = urllib.parse.urlsplit(url)
    # If short link couldn't be resolved, leave as-is
    if parsed.netloc.lower() in SHORT_LINK_HOSTS:
        return url
    query_params = urllib.parse.parse_qsl(parsed.query, keep_blank_values=True)
    filtered = [(k, v) for k, v in query_params if k.lower() != "tag"]
    filtered.append(("tag", associate_tag))
    new_query = urllib.parse.urlencode(filtered)
    return urllib.parse.urlunsplit(
        (parsed.scheme, parsed.netloc, parsed.path, new_query, parsed.fragment)
    )


def load_history() -> list[str]:
    """Load previously posted product IDs from posted_history.json."""
    if not HISTORY_FILE.exists():
        return []
    try:
        data = json.loads(HISTORY_FILE.read_text(encoding="utf-8"))
        return list(data.get("posted", []))
    except (json.JSONDecodeError, OSError):
        return []


def save_history(posted_ids: list[str]) -> None:
    """Persist posted product IDs to posted_history.json."""
    trimmed = posted_ids[-MAX_HISTORY_ITEMS:]
    HISTORY_FILE.write_text(
        json.dumps({"posted": trimmed}, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


def fetch_products_from_csv(csv_url: str) -> list[dict]:
    """Fetch product rows from a published Google Sheet CSV URL."""
    req = urllib.request.Request(csv_url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=20) as resp:
        text = resp.read().decode("utf-8-sig")

    reader = csv.DictReader(io.StringIO(text))
    products: list[dict] = []
    for row in reader:
        norm = {(k or "").strip().lower(): (v or "").strip() for k, v in row.items()}
        title = norm.get("title", "")
        url = norm.get("url", "")
        if not title or not url:
            continue
        products.append(
            {
                "id": make_item_id(title, url),
                "title": title,
                "url": url,
                "price_note": norm.get("price_note", ""),
                "category": norm.get("category", ""),
            }
        )
    return products


def load_products_from_json() -> list[dict]:
    """Load product rows from local products.json."""
    if not PRODUCTS_FILE.exists():
        return []
    data = json.loads(PRODUCTS_FILE.read_text(encoding="utf-8"))
    products: list[dict] = []
    for entry in data.get("products", []):
        title = str(entry.get("title", "")).strip()
        url = str(entry.get("url", "")).strip()
        if not title or not url:
            continue
        products.append(
            {
                "id": make_item_id(title, url),
                "title": title,
                "url": url,
                "price_note": str(entry.get("price_note", "")).strip(),
                "category": str(entry.get("category", "")).strip(),
            }
        )
    return products


def fetch_telegram_inbox_product(
    bot_token: str, admin_chat_id: str, posted_ids: set[str]
) -> tuple[dict | None, int | None]:
    """Read private messages sent to the bot and return the first Amazon link product."""
    endpoint = f"https://api.telegram.org/bot{bot_token}/getUpdates?timeout=5"
    req = urllib.request.Request(endpoint, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        print(f"[WARN] Could not check Telegram inbox: {exc}", file=sys.stderr)
        return None, None

    if not data.get("ok"):
        return None, None

    updates = data.get("result", [])
    print(f"[INFO] Telegram getUpdates returned {len(updates)} update(s).")

    for update in updates:
        update_id = update.get("update_id")
        msg = update.get("message") or {}
        chat = msg.get("chat") or {}
        if chat.get("type") != "private":
            print(f"[INFO] Skipping update {update_id}: chat type is '{chat.get('type')}'.")
            continue
        sender_id = str(chat.get("id", ""))
        if admin_chat_id and sender_id != admin_chat_id:
            print(f"[INFO] Skipping update {update_id}: sender {sender_id} != admin {admin_chat_id}.")
            continue

        text = (msg.get("text") or msg.get("caption") or "").strip()
        match = ANY_URL_RE.search(text)
        if not match:
            print(f"[INFO] Skipping update {update_id}: no URL in message.")
            continue

        raw_url = match.group(0).rstrip(".,);")
        resolved_url = resolve_amazon_url(raw_url) if is_amazon_url(raw_url) else raw_url
        clean_title = ANY_URL_RE.sub("", text).strip(" -:\n\t")
        if not clean_title:
            clean_title = (
                extract_title_from_url(resolved_url)
                if is_amazon_url(resolved_url)
                else "Special Online Deal"
            )

        item_id = make_item_id(clean_title, resolved_url)
        if item_id in posted_ids:
            continue

        if not admin_chat_id and sender_id:
            print(f"[INFO] Tip: Set TELEGRAM_ADMIN_CHAT_ID={sender_id} to lock bot inbox.")

        store = detect_store(resolved_url, clean_title)
        return (
            {
                "id": item_id,
                "title": clean_title,
                "url": resolved_url,
                "price_note": "",
                "category": f"{store} Deal",
            },
            update_id,
        )

    return None, None


def acknowledge_telegram_update(bot_token: str, update_id: int) -> None:
    """Confirm processed Telegram update so it is not returned again."""
    endpoint = f"https://api.telegram.org/bot{bot_token}/getUpdates?offset={update_id + 1}"
    req = urllib.request.Request(endpoint, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=10):
            pass
    except (urllib.error.URLError, TimeoutError):
        pass


def pick_next_product(csv_url: str, posted_ids: set[str]) -> dict | None:
    """Return the first unposted product from Google Sheet CSV or products.json."""
    products = fetch_products_from_csv(csv_url) if csv_url else load_products_from_json()
    for product in products:
        if product["id"] not in posted_ids:
            return product
    return None


def discover_gemini_models(api_key: str) -> list[str]:
    """Query Gemini API for available generateContent models, preferring stable Flash."""
    url = f"https://generativelanguage.googleapis.com/v1beta/models?key={api_key}"
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        print(f"[WARN] Could not list Gemini models: {exc}", file=sys.stderr)
        return []

    excluded = ("image", "tts", "audio", "embedding", "robotics", "computer-use")
    stable_flash: list[str] = []
    lite_flash: list[str] = []
    preview_flash: list[str] = []
    fallback_gemini: list[str] = []

    for entry in data.get("models", []):
        if "generateContent" not in entry.get("supportedGenerationMethods", []):
            continue
        name = entry.get("name", "").removeprefix("models/")
        lower = name.lower()
        if not lower.startswith("gemini") or any(tag in lower for tag in excluded):
            continue
        is_preview = any(tag in lower for tag in ("preview", "exp", "omni"))
        if "flash" in lower and not is_preview and "lite" not in lower:
            stable_flash.append(name)
        elif "flash" in lower and not is_preview:
            lite_flash.append(name)
        elif "flash" in lower:
            preview_flash.append(name)
        elif not is_preview:
            fallback_gemini.append(name)

    for group in (stable_flash, lite_flash, preview_flash, fallback_gemini):
        group.sort(reverse=True)
    return stable_flash + lite_flash + fallback_gemini + preview_flash


def generate_telugu_deal_post(product: dict, api_key: str, preferred_model: str) -> str:
    """Generate a crisp Accha Telugu product deal post via Gemini API."""
    prompt = (
        "ఈ ఆన్‌లైన్ ఉత్పత్తి గురించి టెలిగ్రామ్ ఛానెల్ కోసం ఆకర్షణీయమైన, స్వచ్ఛమైన అచ్చ తెలుగులో ఒక చిన్న డీల్ పోస్ట్ రాయండి.\n\n"
        "నియమాలు:\n"
        "1. పోస్ట్ 240 అక్షరాల లోపు ఉండాలి.\n"
        "2. సహజమైన అచ్చ తెలుగు వాడండి (బ్రాండ్ మరియు ఉత్పత్తి పేరు తప్ప).\n"
        "3. ధర లేదా ఆఫర్ వివరాలు ఇవ్వకపోతే మీరే ఊహించి అబద్ధపు ధరలు రాయకండి.\n"
        "4. చివరలో 2 సంబంధిత హ్యాష్‌ట్యాగ్‌లు (#TeluguDeals #OnlineDeals) చేర్చండి.\n"
        "5. కేవలం JSON format లో మాత్రమే జవాబు ఇవ్వండి: {\"post\": \"ఇక్కడ తెలుగు పోస్ట్\"}\n\n"
        f"ఉత్పత్తి: {product['title']}\n"
        f"ధర/ఆఫర్ గమనిక: {product['price_note'] or 'ఇవ్వలేదు'}\n"
        f"విభాగం: {product['category'] or 'సాధారణం'}\n"
    )

    payload = json.dumps(
        {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {
                "temperature": 0.4,
                "maxOutputTokens": 1024,
                "responseMimeType": "application/json",
            },
        }
    ).encode("utf-8")

    models: list[str] = []
    if preferred_model:
        models.append(preferred_model)
    for discovered in discover_gemini_models(api_key):
        if discovered not in models:
            models.append(discovered)
    if not models:
        models = ["gemini-flash-latest", "gemini-2.5-flash"]

    last_error: Exception | None = None
    data: dict = {}
    for model in models:
        endpoint = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{model}:generateContent?key={api_key}"
        )
        req = urllib.request.Request(
            endpoint,
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=35) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                print(f"[INFO] Used Gemini model: {model}")
                break
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")
            print(f"[WARN] Model '{model}' failed ({exc.code}): {body[:300]}", file=sys.stderr)
            last_error = exc
            if exc.code in (404, 429, 500, 502, 503, 504):
                continue
            raise
        except (TimeoutError, urllib.error.URLError) as exc:
            print(f"[WARN] Model '{model}' network/timeout error: {exc}", file=sys.stderr)
            last_error = exc
            continue
    else:
        raise RuntimeError(f"All Gemini models failed. Last error: {last_error}")

    candidates = data.get("candidates", [])
    if not candidates:
        raise RuntimeError(f"Gemini returned no candidates: {data}")

    parts = candidates[0].get("content", {}).get("parts", [])
    raw_text = "".join(
        part.get("text", "") for part in parts if not part.get("thought")
    ).strip()
    if not raw_text:
        raise RuntimeError("Gemini returned empty text.")

    try:
        text = str(json.loads(raw_text).get("post", "")).strip()
    except json.JSONDecodeError:
        text = raw_text

    if not text or len(text) < 20:
        raise RuntimeError(f"Gemini returned incomplete text: {raw_text!r}")
    return text


def normalize_channel_id(channel_id: str) -> str:
    """Normalize Telegram channel ID from t.me links or bare usernames."""
    cid = channel_id.strip()
    for prefix in ("https://t.me/", "http://t.me/", "t.me/"):
        if cid.lower().startswith(prefix):
            cid = cid[len(prefix):].strip("/")
            break
    if cid and not cid.startswith("@") and not cid.lstrip("-").isdigit():
        cid = f"@{cid}"
    return cid


def send_telegram_message(bot_token: str, channel_id: str, text: str) -> None:
    """Publish an HTML-formatted deal message to the Telegram channel."""
    normalized_id = normalize_channel_id(channel_id)
    endpoint = f"https://api.telegram.org/bot{bot_token}/sendMessage"
    payload = json.dumps(
        {
            "chat_id": normalized_id,
            "text": text,
            "parse_mode": "HTML",
            "disable_web_page_preview": False,
        }
    ).encode("utf-8")

    req = urllib.request.Request(
        endpoint,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            result = json.loads(resp.read().decode("utf-8"))
            if not result.get("ok"):
                raise RuntimeError(f"Telegram API error: {result}")
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        print(
            f"[ERROR] Telegram sendMessage failed ({exc.code}) for chat_id='{normalized_id}': {body}",
            file=sys.stderr,
        )
        raise


def post_form(endpoint: str, params: dict[str, str], timeout: int = 20) -> dict:
    """Send a URL-encoded POST request and return parsed JSON."""
    encoded = urllib.parse.urlencode(params).encode("utf-8")
    req = urllib.request.Request(
        endpoint,
        data=encoded,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def post_to_facebook_page(
    page_id: str, access_token: str, message: str, link: str
) -> str:
    """Publish a post with link preview to a Facebook Page via Graph API."""
    endpoint = f"https://graph.facebook.com/v27.0/{page_id}/feed"
    result = post_form(
        endpoint,
        {
            "message": message,
            "link": link,
            "access_token": access_token,
        },
    )
    return str(result.get("id", ""))


def post_to_threads(
    user_id: str, access_token: str, text: str, link: str
) -> str:
    """Publish a text post with link attachment to Meta Threads (2-step API)."""
    base = f"https://graph.threads.net/v1.0/{user_id}"
    container = post_form(
        f"{base}/threads",
        {
            "media_type": "TEXT",
            "text": text[:500],
            "link_attachment": link,
            "access_token": access_token,
        },
    )
    creation_id = container.get("id")
    if not creation_id:
        raise RuntimeError(f"Threads container creation failed: {container}")
    time.sleep(2)
    published = post_form(
        f"{base}/threads_publish",
        {
            "creation_id": str(creation_id),
            "access_token": access_token,
        },
    )
    return str(published.get("id", ""))


def main() -> int:
    parser = argparse.ArgumentParser(description="Accha Telugu Amazon Deals Telegram Bot")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Generate one deal post without sending to Telegram or saving history.",
    )
    args = parser.parse_args()

    load_dotenv(ENV_FILE)

    gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
    gemini_model = os.getenv("GEMINI_MODEL", "").strip()
    tg_token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    tg_channel = os.getenv("TELEGRAM_CHANNEL_ID", "").strip()
    tg_admin_chat = os.getenv("TELEGRAM_ADMIN_CHAT_ID", "").strip()
    associate_tag = os.getenv("AMAZON_ASSOCIATE_TAG", "").strip()
    products_csv_url = os.getenv("PRODUCTS_CSV_URL", "").strip()

    if not gemini_key:
        print("[ERROR] GEMINI_API_KEY is not set.", file=sys.stderr)
        return 1
    if not associate_tag:
        print("[ERROR] AMAZON_ASSOCIATE_TAG (e.g. yourtag-21) is not set.", file=sys.stderr)
        return 1
    if not args.dry_run and (not tg_token or not tg_channel):
        print(
            "[ERROR] TELEGRAM_BOT_TOKEN and TELEGRAM_CHANNEL_ID are required.",
            file=sys.stderr,
        )
        return 1

    history = load_history()
    posted_set = set(history)
    product: dict | None = None
    inbox_update_id: int | None = None

    if tg_token:
        product, inbox_update_id = fetch_telegram_inbox_product(
            tg_token, tg_admin_chat, posted_set
        )
    if not product:
        product = pick_next_product(products_csv_url, posted_set)
    if not product:
        print("[INFO] No unposted products in Telegram inbox or queue.")
        return 0

    affiliate_url = attach_affiliate_tag(product["url"], associate_tag)
    store = detect_store(affiliate_url, product["title"])
    telugu_post = generate_telugu_deal_post(product, gemini_key, gemini_model)

    cta_label = (
        f"{store} లో కొనుగోలు చేయండి"
        if store in ("Amazon", "Flipkart", "Myntra", "Ajio")
        else "ఆఫర్ చూడండి / కొనుగోలు చేయండి"
    )
    safe_post = html.escape(telugu_post)
    safe_url = html.escape(affiliate_url, quote=True)
    telegram_text = (
        f"{safe_post}\n\n"
        f'🛒 <a href="{safe_url}">{cta_label}</a>\n'
        f"<i>#ad | Paid link</i>"
    )

    if args.dry_run:
        print("=== DRY RUN OUTPUT ===")
        print(f"Product: {product['title']}")
        print(f"Affiliate URL: {affiliate_url}")
        print("-" * 40)
        print(telegram_text)
        return 0

    send_telegram_message(tg_token, tg_channel, telegram_text)
    print(f"[OK] Posted deal to {tg_channel}: {product['title']}")

    social_text = f"{telugu_post}\n\n#ad | Paid link"

    fb_page_id = os.getenv("FB_PAGE_ID", "").strip()
    fb_token = os.getenv("FB_PAGE_ACCESS_TOKEN", "").strip()
    if fb_page_id and fb_token:
        try:
            fb_id = post_to_facebook_page(fb_page_id, fb_token, social_text, affiliate_url)
            print(f"[OK] Posted deal to Facebook Page ({fb_id})")
        except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, RuntimeError) as exc:
            detail = exc.read().decode("utf-8", errors="replace") if isinstance(exc, urllib.error.HTTPError) else str(exc)
            print(f"[WARN] Facebook Page post failed: {detail[:300]}", file=sys.stderr)

    threads_uid = os.getenv("THREADS_USER_ID", "").strip()
    threads_token = os.getenv("THREADS_ACCESS_TOKEN", "").strip()
    if threads_uid and threads_token:
        try:
            th_id = post_to_threads(threads_uid, threads_token, social_text, affiliate_url)
            print(f"[OK] Posted deal to Threads ({th_id})")
        except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, RuntimeError) as exc:
            detail = exc.read().decode("utf-8", errors="replace") if isinstance(exc, urllib.error.HTTPError) else str(exc)
            print(f"[WARN] Threads post failed: {detail[:300]}", file=sys.stderr)

    if inbox_update_id is not None:
        acknowledge_telegram_update(tg_token, inbox_update_id)

    history.append(product["id"])
    save_history(history)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
