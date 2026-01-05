import os
import re
import threading
import concurrent.futures
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup
from playwright.sync_api import sync_playwright

import tkinter as tk
from tkinter import ttk, messagebox

# ======================================================
# CONFIG
# ======================================================

CHROME_PATH = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
CHROME_PROFILE = os.path.join(os.getcwd(), "playwright_chrome_profile")
BASE_DIR = os.path.join(os.getcwd(), "Downloaded_Images")

MAX_TABS = 4           # Số tabs mở song song để quét URLs
MAX_DOWNLOAD = 10      # Số luồng tải ảnh song song

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
}

# ======================================================
# UTILS
# ======================================================

def mkdir(path):
    os.makedirs(path, exist_ok=True)

def log(msg):
    log_box.after(0, lambda: (log_box.insert(tk.END, msg + "\n"), log_box.see(tk.END)))

def chapter_num(url):
    m = re.search(r'chapter-(\d+)', url)
    return int(m.group(1)) if m else 0

def chapter_name(url):
    return url.rstrip("/").split("/")[-1]

def manga_name(url):
    return url.rstrip("/").split("/")[-1]

# ======================================================
# BROWSER
# ======================================================

class Browser:
    def __init__(self):
        self.pw = None
        self.ctx = None

    def start(self):
        self.pw = sync_playwright().start()
        self.ctx = self.pw.chromium.launch_persistent_context(
            executable_path=CHROME_PATH,
            user_data_dir=CHROME_PROFILE,
            headless=False,
            args=[
                "--disable-blink-features=AutomationControlled",
                "--window-size=800,600",
                "--window-position=50,50",
            ]
        )

    def fetch_one(self, url):
        """Fetch 1 URL với page mới"""
        page = self.ctx.new_page()
        page.goto(url, timeout=60000)
        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(1500)
        html = page.content()
        page.close()
        return html

    def fetch_batch(self, urls):
        """Fetch nhiều URLs song song với nhiều tabs"""
        results = {}
        pages = []
        
        # Mở tabs và bắt đầu navigate
        for url in urls[:MAX_TABS]:
            page = self.ctx.new_page()
            page.goto(url, timeout=60000, wait_until="domcontentloaded")
            pages.append((url, page))
        
        # Chờ và lấy content
        for url, page in pages:
            try:
                page.wait_for_load_state("networkidle", timeout=30000)
                page.wait_for_timeout(1000)
                results[url] = page.content()
            except:
                results[url] = ""
            page.close()
        
        return results

    def close(self):
        self.ctx.close()
        self.pw.stop()

# ======================================================
# PARSE
# ======================================================

def parse_chapters(html, base_url):
    soup = BeautifulSoup(html, "html.parser")
    chs = set()
    for a in soup.find_all("a", href=True):
        link = urljoin(base_url, a["href"])
        if "/chapter-" in link:
            chs.add(link)
    return sorted(chs, key=chapter_num)

def parse_images(html, page_url):
    soup = BeautifulSoup(html, "html.parser")
    imgs = []
    for img in soup.find_all("img"):
        src = img.get("data-src") or img.get("src")
        if src:
            full = urljoin(page_url, src)
            if "tngcdn.com" in full and full.lower().endswith(".jpg"):
                imgs.append(full)
    return imgs

# ======================================================
# DOWNLOAD
# ======================================================

def download_img(task):
    url, path, referer = task
    try:
        h = HEADERS.copy()
        h["Referer"] = referer
        r = requests.get(url, headers=h, timeout=30)
        r.raise_for_status()
        with open(path, "wb") as f:
            f.write(r.content)
        return True
    except:
        return False

# ======================================================
# MAIN
# ======================================================

def start_job():
    url = url_entry.get().strip()
    if not url:
        messagebox.showerror("Lỗi", "Chưa nhập URL")
        return
    log_box.delete("1.0", tk.END)

    def worker():
        mkdir(BASE_DIR)
        name = manga_name(url)
        manga_dir = os.path.join(BASE_DIR, name)
        mkdir(manga_dir)

        log(f"📚 {name}\n")

        browser = Browser()
        browser.start()
        log("🌐 Chrome đã mở - Nếu có Cloudflare, bấm Verify rồi đợi\n")

        # Xác định chapters cần tải
        if "/chapter-" in url:
            chapters = [url]
        else:
            html = browser.fetch_one(url)
            all_chs = parse_chapters(html, url)
            start = int(spin_start.get())
            count = int(spin_count.get())
            chapters = [c for c in all_chs if chapter_num(c) >= start][:count]
            log(f"📖 {len(all_chs)} chapters | Tải: {len(chapters)} (từ chap {start})\n")

        # Thu thập URLs ảnh theo batch
        log("🔍 Đang quét ảnh...")
        all_tasks = []
        
        i = 0
        while i < len(chapters):
            batch = chapters[i:i + MAX_TABS]
            results = browser.fetch_batch(batch)
            
            for ch_url in batch:
                ch_name = chapter_name(ch_url)
                html = results.get(ch_url, "")
                imgs = parse_images(html, ch_url)
                
                if imgs:
                    ch_dir = os.path.join(manga_dir, ch_name)
                    mkdir(ch_dir)
                    for j, img_url in enumerate(imgs, 1):
                        path = os.path.join(ch_dir, f"page_{j:03d}.jpg")
                        all_tasks.append((img_url, path, ch_url))
                    log(f"   ✓ {ch_name}: {len(imgs)} ảnh")
                else:
                    log(f"   ✗ {ch_name}: không có ảnh")
            
            i += MAX_TABS

        browser.close()
        log(f"\n📊 Tổng: {len(all_tasks)} ảnh từ {len(chapters)} chapters\n")

        # Tải song song
        log(f"⬇️ Đang tải ({MAX_DOWNLOAD} luồng)...")
        
        ok = 0
        fail = 0
        with concurrent.futures.ThreadPoolExecutor(MAX_DOWNLOAD) as ex:
            for result in ex.map(download_img, all_tasks):
                if result:
                    ok += 1
                else:
                    fail += 1

        log(f"\n✅ Hoàn tất! Thành công: {ok}" + (f" | Lỗi: {fail}" if fail else ""))

    threading.Thread(target=worker, daemon=True).start()

# ======================================================
# GUI
# ======================================================

root = tk.Tk()
root.title("Manhwa Downloader")
root.geometry("700x550")

frame = ttk.Frame(root, padding=10)
frame.pack(fill="both", expand=True)

ttk.Label(frame, text="URL truyện hoặc chapter:").pack(anchor="w")
url_entry = ttk.Entry(frame, width=90)
url_entry.pack(pady=5)

opt = ttk.Frame(frame)
opt.pack(anchor="w", pady=5)

ttk.Label(opt, text="Từ chap").pack(side="left")
spin_start = ttk.Spinbox(opt, from_=1, to=999, width=5)
spin_start.set(1)
spin_start.pack(side="left", padx=5)

ttk.Label(opt, text="Số chap").pack(side="left")
spin_count = ttk.Spinbox(opt, from_=1, to=999, width=5)
spin_count.set(20)
spin_count.pack(side="left", padx=5)

ttk.Button(frame, text="🚀 Tải", command=start_job).pack(pady=10)

log_box = tk.Text(frame, height=25)
log_box.pack(fill="both", expand=True)

root.mainloop()
