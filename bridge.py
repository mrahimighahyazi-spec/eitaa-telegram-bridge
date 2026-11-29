import os
import json
import time
import requests
import re
from bs4 import BeautifulSoup

# --- تنظیمات ---
CHANNEL_URL = "https://eitaa.com/basij_iasbs"
STATE_FILE = "state.json"
BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN")
TG_CHAT_ID = os.environ.get("TELEGRAM_CHANNEL")

if not BOT_TOKEN or not TG_CHAT_ID:
    print("ERROR: Secrets not found.")
    exit(1)

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"
}

def get_last_state():
    if os.path.exists(STATE_FILE):
        with open(STATE_FILE, "r") as f:
            return json.load(f).get("last_id", 0)
    return None

def save_state(last_id):
    with open(STATE_FILE, "w") as f:
        json.dump({"last_id": last_id}, f)

def split_text(text, limit=1024):
    """متن‌های طولانی را به تکه‌های مجاز برای تلگرام تقسیم می‌کند"""
    if len(text) <= limit:
        return [text]
    parts = []
    while text:
        if len(text) <= limit:
            parts.append(text)
            break
        split_idx = text.rfind('\n', 0, limit)
        if split_idx == -1:
            split_idx = text.rfind(' ', 0, limit)
        if split_idx == -1:
            split_idx = limit
        parts.append(text[:split_idx])
        text = text[split_idx:].lstrip()
    return parts

def send_to_telegram(text, image_url=None):
    # اگر عکس وجود دارد
    if image_url:
        url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendPhoto"
        
        # تقسیم متن برای ارسال به عنوان کپشن یا پیام جداگانه
        text_parts = split_text(text)
        caption = text_parts[0]
        remaining_texts = text_parts[1:]

        payload = {"chat_id": TG_CHAT_ID, "caption": caption[:1024], "parse_mode": "HTML"}
        try:
            img_data = requests.get(image_url, headers=HEADERS, timeout=30).content
            files = {"photo": ("image.jpg", img_data)}
            r = requests.post(url, data=payload, files=files, timeout=30)
            if r.status_code == 200:
                print(f"Photo sent successfully.")
            else:
                print(f"Failed to send photo: {r.text}. Sending as text...")
                remaining_texts.insert(0, caption) # اگر عکس ارسال نشد، متن آن هم دوباره فرستاده شود
        except Exception as e:
            print(f"Error sending photo: {e}")
            remaining_texts.insert(0, caption)
    else:
        remaining_texts = split_text(text)

    # ارسال بقیه متن (اگر وجود دارد)
    for part in remaining_texts:
        if not part.strip(): continue
        url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
        payload = {"chat_id": TG_CHAT_ID, "text": part, "parse_mode": "HTML", "disable_web_page_preview": False}
        try:
            r = requests.post(url, json=payload, timeout=30)
            if r.status_code == 200:
                print(f"Message part sent successfully.")
            else:
                print(f"Failed to send message part: {r.text}")
        except Exception as e:
            print(f"Error sending message: {e}")
        time.sleep(1)

def process_channel():
    print(f"Fetching {CHANNEL_URL}...")
    try:
        r = requests.get(CHANNEL_URL, headers=HEADERS, timeout=30)
        r.raise_for_status()
    except Exception as e:
        print(f"Failed to fetch channel: {e}")
        return

    soup = BeautifulSoup(r.text, "html.parser")
    posts = soup.find_all(attrs={"data-post": True})
    
    last_saved_id = get_last_state()
    new_last_id = last_saved_id if last_saved_id is not None else 0
    all_posts = []

    for post in posts:
        post_id_attr = post.get("data-post")
        if not post_id_attr: continue
        try:
            post_id = int(post_id_attr.split("/")[-1])
            all_posts.append((post_id, post))
        except ValueError:
            continue

    if not all_posts:
        print("No valid post IDs found.")
        return

    if last_saved_id is None or last_saved_id == 0:
        max_id = max(p[0] for p in all_posts)
        save_state(max_id)
        print(f"FIRST RUN: Saved max post ID {max_id}. No posts sent.")
        return

    all_posts.sort(key=lambda x: x[0])
    print(f"Last saved ID: {last_saved_id}")

    for post_id, post in all_posts:
        if post_id <= last_saved_id:
            continue

        print(f"Processing new post {post_id}...")

        # استخراج متن
        text_div = post.find("div", class_="etme_widget_message_text")
        text = text_div.get_text(separator="\n", strip=True) if text_div else ""

        # بررسی فایل ضمیمه (بهبود یافته)
        doc_div = post.find("div", class_="etme_widget_message_document_title")
        if doc_div:
            doc_name = doc_div.get_text(strip=True)
            # اضافه کردن یادداشت واضح‌تر
            text += f"\n\n📎 <b>توجه:</b> این پست در ایتا دارای فایل ضمیمه (<code>{doc_name}</code>) است که به دلیل محدودیت‌های فنی منتقل نشده است."

        # استخراج عکس
        image_url = None
        photo_div = post.find("a", class_="etme_widget_message_photo_wrap")
        if photo_div and photo_div.get("style"):
            match = re.search(r"url\('(.+?)'\)", photo_div["style"])
            if match:
                raw_url = match.group(1)
                if raw_url.startswith("/"):
                    image_url = "https://eitaa.com" + raw_url
                else:
                    image_url = raw_url

        if not text and not image_url:
            print(f"Post {post_id} empty, skipping.")
            new_last_id = post_id
            continue

        if not text and image_url:
            text = "📷 [عکس بدون متن]"
        
        send_to_telegram(text, image_url)
        new_last_id = post_id
        time.sleep(3) # تاخیر برای جلوگیری از مسدودی

    if new_last_id > (last_saved_id or 0):
        save_state(new_last_id)
        print(f"State updated to {new_last_id}")

if __name__ == "__main__":
    process_channel()
