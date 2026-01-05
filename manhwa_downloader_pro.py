"""
🎴 MANHWA DOWNLOADER PRO
Phiên bản nâng cấp với UI modern, progress tracking, và nhiều tính năng mới
Hỗ trợ: toongod.org, manhwa18.cc
"""

import os
import re
import json
import time
import threading
import platform
import subprocess
import concurrent.futures
from datetime import datetime
from urllib.parse import urljoin, urlparse
from pathlib import Path
from collections import Counter

import requests
from bs4 import BeautifulSoup
from playwright.sync_api import sync_playwright

import customtkinter as ctk
from tkinter import messagebox, filedialog
import tkinter as tk  # Keep for some compatibility

# ══════════════════════════════════════════════════════════════
# 🎨 THEME & COLORS (Slate Dark)
# ══════════════════════════════════════════════════════════════

# Set customtkinter appearance
ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")

COLORS = {
    "bg_primary": "#1a1b26",      # Main background
    "bg_secondary": "#24283b",    # Card/section background
    "bg_tertiary": "#414868",     # Input fields
    "accent": "#7aa2f7",          # Primary accent (Blue)
    "accent_hover": "#89b4fa",    # Hover state
    "success": "#9ece6a",         # Green
    "warning": "#e0af68",         # Yellow/Orange
    "error": "#f7768e",           # Red
    "text": "#c0caf5",            # Primary text
    "text_dim": "#565f89",        # Secondary text
    "border": "#414868",          # Border color
}

# ══════════════════════════════════════════════════════════════
# ⚙️ CONFIG
# ══════════════════════════════════════════════════════════════

CHROME_PATH = None

# Lấy thư mục chứa script (tránh lỗi khi chạy từ System32)
_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))

# Chrome profile riêng cho mỗi platform để tránh conflict
if platform.system() == "Windows":
    CHROME_PROFILE = os.path.join(_SCRIPT_DIR, "chrome_profile_win")
else:
    CHROME_PROFILE = os.path.join(_SCRIPT_DIR, "chrome_profile_linux")

# Auto-detect environment: Windows uses Z:\Manhwa, WSL uses /mnt/z/Manhwa
def _get_base_dir():
    if platform.system() == "Windows":
        return r"Z:\Manhwa"
    else:
        # Check if WSL
        try:
            with open("/proc/version", "r") as f:
                if "microsoft" in f.read().lower():
                    return "/mnt/z/Manhwa"
        except:
            pass
        return os.path.join(_SCRIPT_DIR, "Downloaded_Manhwa")

BASE_DIR = _get_base_dir()
HISTORY_FILE = os.path.join(_SCRIPT_DIR, "download_history.json")
LOG_FILE = os.path.join(_SCRIPT_DIR, "download_log.txt")

DEFAULT_MAX_TABS = 4
DEFAULT_MAX_THREADS = 10
DEFAULT_MAX_RETRIES = 3

# Magic numbers as constants for clarity
MIN_IMAGE_SIZE = 1000  # Minimum bytes for valid image
DOWNLOAD_TIMEOUT = 25  # Seconds
MAX_BACKOFF = 3.0  # Maximum retry backoff in seconds
INITIAL_BACKOFF = 0.5  # Initial retry backoff in seconds
VALID_IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp"}
DEFAULT_IMAGE_EXT = ".jpg"

# Website presets
SITE_PRESETS = {
    "toongod.org": {
        "name": "ToonGod",
        "chapter_pattern": r"/chapter-[\d\-]+",
        "max_tabs": 4,
        "wait_time": 1500,
        "cloudflare": True,
    },
    "manhwa18.cc": {
        "name": "Manhwa18",
        "chapter_pattern": r"/chapter-[\d\-]+",
        "max_tabs": 3,
        "wait_time": 2000,
    },
    "damconuong.onl": {
        "name": "DamCoNuong",
        "chapter_pattern": r"/chuong-[\d\-]+|/chapter-[\d\-]+",
        "max_tabs": 3,
        "wait_time": 2000,
        "cloudflare": False,
    },
    "adultcomixxx.com": {
        "name": "AdultComiXXX",
        "chapter_pattern": r"/chapter-[\d\-]+",
        "max_tabs": 2,
        "wait_time": 3000,
        "cloudflare": True,
    },
}

IMAGE_DOMAINS = [
    "tngcdn.com", "cdn.toonxink.com", "tnlycdn", "toongod", 
    "manhwa18", "cdn.manhwa", "uploads", "images",
    "content", "manga", "comic", "chapter",
    "cdn", "img", "static", "media", "files", "data"
]

# Ưu tiên JPG/JPEG, fallback PNG/WEBP khi retry lenient
STRICT_IMAGE_EXTS = (".jpg", ".jpeg", ".png", ".webp")
LENIENT_IMAGE_EXTS = STRICT_IMAGE_EXTS

# Debug mode - set to False in production
DEBUG_IMAGES = os.environ.get("DEBUG_IMAGES", "false").lower() == "true"

EXCLUDE_PATTERNS = [
    # Loại trừ ảnh tĩnh/rác; bỏ "ad" vì dính hash chứa "ad"
    "logo", "icon", "banner", "avatar", "thumb",
    "button", "cloudflare", "loading", "placeholder",
    "favicon", "social", "share", "widget", "author",
    # Thêm patterns mới để filter ảnh quảng cáo/social
    "facebook", "discord", "twitter", "telegram",
    "sponsor", "header-bg", "bg-pattern", "background-",
    "sidebar", "recommend", "/ads/", "advertisement"
]

# ══════════════════════════════════════════════════════════════
# 📊 GLOBAL STATE
# ══════════════════════════════════════════════════════════════

class DownloadState:
    def __init__(self):
        self.reset()
    
    def reset(self):
        self.is_running = False
        self.is_paused = False
        self.is_cancelled = False
        self.total_images = 0
        self.downloaded_images = 0
        self.failed_images = 0
        self.current_chapter = ""
        self.total_chapters = 0
        self.completed_chapters = 0
        self.start_time = None
        self.total_bytes = 0
        self.downloaded_files = set()

state = DownloadState()

# Global storage for browser cookies (thread-safe)
_cookies_lock = threading.Lock()
_browser_cookies = {}
_browser_headers = {}

# Shared session pool for HTTP requests (connection reuse)
_session_pool_lock = threading.Lock()
_session_pool = None

# Lock for thread-safe chapter tracking in download tasks
_chapter_lock = threading.Lock()

def get_shared_session():
    """Get or create a shared requests session for connection pooling"""
    global _session_pool
    with _session_pool_lock:
        if _session_pool is None:
            _session_pool = requests.Session()
            # Configure connection pool
            adapter = requests.adapters.HTTPAdapter(
                pool_connections=20,
                pool_maxsize=20,
                max_retries=0  # We handle retries manually
            )
            _session_pool.mount('http://', adapter)
            _session_pool.mount('https://', adapter)
        return _session_pool

def reset_session_pool():
    """Reset session pool (call between download sessions)"""
    global _session_pool
    with _session_pool_lock:
        if _session_pool is not None:
            try:
                _session_pool.close()
            except:
                pass
            _session_pool = None

# ══════════════════════════════════════════════════════════════
# 🛠️ UTILITIES
# ══════════════════════════════════════════════════════════════

def mkdir(path):
    os.makedirs(path, exist_ok=True)

def get_timestamp():
    return datetime.now().strftime("%H:%M:%S")

def format_size(bytes_size):
    for unit in ['B', 'KB', 'MB', 'GB']:
        if bytes_size < 1024:
            return f"{bytes_size:.1f} {unit}"
        bytes_size /= 1024
    return f"{bytes_size:.1f} TB"

def format_time(seconds):
    if seconds < 60:
        return f"{int(seconds)}s"
    elif seconds < 3600:
        return f"{int(seconds//60)}:{int(seconds%60):02d}"
    else:
        return f"{int(seconds//3600)}:{int((seconds%3600)//60):02d}:{int(seconds%60):02d}"

def safe_int(value, default=1, min_val=1, max_val=9999):
    """Safely convert value to int with bounds checking"""
    try:
        result = int(value)
        return max(min_val, min(result, max_val))
    except (ValueError, TypeError):
        return default

def build_image_path(ch_dir, index, img_url):
    """Build image file path from URL with proper extension"""
    ext = Path(urlparse(img_url).path).suffix or DEFAULT_IMAGE_EXT
    if ext.lower() not in VALID_IMAGE_EXTS:
        ext = DEFAULT_IMAGE_EXT
    return os.path.join(ch_dir, f"page_{index:03d}{ext}")
def detect_site(url):
    """Detect website from URL and return preset"""
    for domain, preset in SITE_PRESETS.items():
        if domain in url:
            return preset
    return None

def chapter_num(url):
    m = re.search(r'chapter-(\d+)', url)
    return int(m.group(1)) if m else 0

def chapter_name(url):
    return url.rstrip("/").split("/")[-1]

def manga_name(url):
    parts = url.rstrip("/").split("/")
    for i, part in enumerate(parts):
        if "chapter" in part.lower() and i > 0:
            return parts[i-1]
    return parts[-1]

# ══════════════════════════════════════════════════════════════
# 💾 HISTORY MANAGEMENT (with caching to reduce I/O)
# ══════════════════════════════════════════════════════════════

class HistoryManager:
    """Cached history manager to reduce file I/O operations"""
    _instance = None
    _lock = threading.Lock()
    
    def __new__(cls):
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = super().__new__(cls)
                    cls._instance._cache = None
                    cls._instance._dirty = False
        return cls._instance
    
    def _load(self):
        """Load history from file (only if not cached)"""
        if self._cache is None:
            try:
                if os.path.exists(HISTORY_FILE):
                    with open(HISTORY_FILE, "r", encoding="utf-8") as f:
                        self._cache = json.load(f)
                else:
                    self._cache = {"urls": [], "downloaded": {}}
            except (json.JSONDecodeError, IOError) as e:
                print(f"[History] Load error: {e}")
                self._cache = {"urls": [], "downloaded": {}}
        return self._cache
    
    def _save(self):
        """Save history to file (only if dirty)"""
        if self._dirty and self._cache is not None:
            try:
                with open(HISTORY_FILE, "w", encoding="utf-8") as f:
                    json.dump(self._cache, f, indent=2, ensure_ascii=False)
                self._dirty = False
            except IOError as e:
                print(f"[History] Save error: {e}")
    
    def get(self):
        with self._lock:
            return self._load()
    
    def add_url(self, url):
        with self._lock:
            history = self._load()
            if url in history["urls"]:
                history["urls"].remove(url)
            history["urls"].insert(0, url)
            history["urls"] = history["urls"][:15]
            self._dirty = True
            self._save()
    
    def mark_downloaded(self, manga, chapter):
        with self._lock:
            history = self._load()
            if manga not in history["downloaded"]:
                history["downloaded"][manga] = []
            if chapter not in history["downloaded"][manga]:
                history["downloaded"][manga].append(chapter)
                self._dirty = True
                self._save()
    
    def is_downloaded(self, manga, chapter):
        with self._lock:
            history = self._load()
            return chapter in history.get("downloaded", {}).get(manga, [])
    
    def clear(self):
        with self._lock:
            self._cache = {"urls": [], "downloaded": {}}
            self._dirty = True
            self._save()
    
    def invalidate_cache(self):
        """Force reload from file on next access"""
        with self._lock:
            self._cache = None
            self._dirty = False

# Singleton instance
_history_manager = HistoryManager()

# Compatibility functions (keep same API)
def load_history():
    return _history_manager.get()

def save_history(history):
    # Direct save handled internally by manager
    pass

def add_to_history(url):
    _history_manager.add_url(url)

def mark_downloaded(manga, chapter):
    _history_manager.mark_downloaded(manga, chapter)

def is_downloaded(manga, chapter):
    return _history_manager.is_downloaded(manga, chapter)

# ══════════════════════════════════════════════════════════════
# 🌐 BROWSER CLASS
# ══════════════════════════════════════════════════════════════

class Browser:
    def __init__(self, log_func):
        self.pw = None
        self.ctx = None
        self.log = log_func

    def start(self):
        self.pw = sync_playwright().start()
        self.ctx = self.pw.chromium.launch_persistent_context(
            executable_path=CHROME_PATH,
            user_data_dir=CHROME_PROFILE,
            headless=False,
            args=[
                "--disable-blink-features=AutomationControlled",
                "--window-size=400,300",
                "--window-position=150,150",
                # Fix WSL issues
                "--disable-gpu",
                "--no-sandbox",
                # Suppress profile errors and dialogs
                "--no-first-run",
                "--no-default-browser-check",
                "--disable-notifications",
                "--disable-popup-blocking",
                "--disable-background-timer-throttling",
                "--disable-session-crashed-bubble",
                "--disable-infobars",
                "--disable-restore-session-state",
                # Prevent always-on-top behavior
                "--disable-features=TranslateUI",
                "--disable-hang-monitor",
            ],
            ignore_default_args=["--enable-automation"],  # Remove automation banner
        )

    def fetch_one(self, url, wait_time=1500):
        page = self.ctx.new_page()
        try:
            page.goto(url, timeout=60000)
            self._scroll_page(page)
            self._force_load_images(page)
            page.wait_for_timeout(wait_time)
            html = page.content()
        except Exception as e:
            self.log(f"Lỗi fetch {url}: {e}", "error")
            html = ""
        finally:
            page.close()
        return html

    def fetch_one_deep(self, url, wait_time=3000):
        """Fetch với scroll kỹ hơn - dùng cho retry khi không tìm thấy ảnh"""
        page = self.ctx.new_page()
        try:
            page.goto(url, timeout=60000)
            
            # Scroll chậm và kỹ hơn
            self._deep_scroll(page)
            self._force_load_images(page)
            page.wait_for_timeout(wait_time)
            
            # Scroll lại lần nữa để chắc chắn
            self._force_load_images(page)
            page.wait_for_timeout(1000)
            
            html = page.content()
        except Exception as e:
            self.log(f"Lỗi fetch deep {url}: {e}", "error")
            html = ""
        finally:
            page.close()
        return html

    def fetch_one_deep_reload(self, url, wait_time=3500):
        """Fetch retry: tải, cuộn kỹ, reload lại rồi cuộn tiếp để trigger lazy load cứng đầu."""
        page = self.ctx.new_page()
        try:
            page.goto(url, timeout=60000)
            self._deep_scroll(page)
            self._force_load_images(page)
            page.wait_for_timeout(wait_time)

            # Reload để lấy lại request/ảnh có thể bị lỗi token/lazy lần đầu
            page.reload(wait_until="domcontentloaded", timeout=60000)
            self._deep_scroll(page)
            self._force_load_images(page)
            page.wait_for_timeout(1200)

            html = page.content()
        except Exception as e:
            self.log(f"Lỗi fetch reload {url}: {e}", "error")
            html = ""
        finally:
            page.close()
        return html

    def get_cookie_header(self):
        """Ghép chuỗi Cookie từ context (để dùng với requests, tránh block Cloudflare)."""
        try:
            cookies = self.ctx.cookies()
            if not cookies:
                return ""
            return "; ".join(f"{c['name']}={c['value']}" for c in cookies if c.get("name") and c.get("value"))
        except Exception:
            return ""

    def _deep_scroll(self, page):
        """Cuộn chậm và kỹ từng phần trang"""
        try:
            page.evaluate("""
                async () => {
                    const delay = ms => new Promise(r => setTimeout(r, ms));
                    const viewportHeight = window.innerHeight;
                    let totalHeight = document.body.scrollHeight;
                    let currentPos = 0;
                    
                    // Cuộn chậm từng bước nhỏ
                    while (currentPos < totalHeight) {
                        window.scrollTo(0, currentPos);
                        await delay(200);
                        
                        // Trigger tất cả events
                        window.dispatchEvent(new Event('scroll'));
                        window.dispatchEvent(new Event('wheel'));
                        
                        currentPos += viewportHeight * 0.5;  // Cuộn 50% viewport
                        
                        // Cập nhật height vì có thể page load thêm content
                        totalHeight = document.body.scrollHeight;
                    }
                    
                    // Cuộn xuống cuối và đợi
                    window.scrollTo(0, document.body.scrollHeight);
                    await delay(500);
                    
                    // Cuộn về đầu
                    window.scrollTo(0, 0);
                    await delay(300);
                    
                    // Cuộn xuống lại
                    window.scrollTo(0, document.body.scrollHeight);
                    await delay(500);
                }
            """)
            page.wait_for_timeout(500)
        except:
            pass

    def _scroll_page(self, page, scroll_pause=300, max_scrolls=50):
        try:
            scroll_count = 0
            while scroll_count < max_scrolls:
                page.evaluate("window.scrollBy(0, window.innerHeight)")
                page.wait_for_timeout(scroll_pause)
                scroll_count += 1
                current_pos = page.evaluate("window.scrollY + window.innerHeight")
                total_height = page.evaluate("document.body.scrollHeight")
                if current_pos >= total_height:
                    break
            page.evaluate("window.scrollTo(0, 0)")
            page.wait_for_timeout(300)
            page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
            page.wait_for_timeout(800)
        except:
            pass

    def fetch_batch(self, urls, max_tabs=4, wait_time=1500):
        results = {}
        pages = []
        
        for url in urls[:max_tabs]:
            if state.is_cancelled:
                break
            try:
                page = self.ctx.new_page()
                page.goto(url, timeout=60000, wait_until="domcontentloaded")
                pages.append((url, page))
            except:
                results[url] = ""
        
        for url, page in pages:
            if state.is_cancelled:
                page.close()
                continue
            try:
                page.wait_for_load_state("networkidle", timeout=30000)
                self._force_load_images(page)
                page.wait_for_timeout(wait_time)
                results[url] = page.content()
            except:
                results[url] = ""
            page.close()
        
        return results

    def _force_load_images(self, page):
        try:
            page.evaluate("""
            async () => {
                const delay = ms => new Promise(r => setTimeout(r, ms));

                // Scroll chậm để trigger observer
                let lastHeight = 0;
                for (let i = 0; i < 20; i++) {
                    window.scrollTo(0, document.body.scrollHeight);
                    await delay(400);
                    const newHeight = document.body.scrollHeight;
                    if (newHeight === lastHeight) break;
                    lastHeight = newHeight;
                }

                // Force lazy attrs -> src
                document.querySelectorAll('img').forEach(img => {
                    const src =
                        img.dataset.src ||
                        img.dataset.original ||
                        img.dataset.lazy ||
                        img.dataset.cfsrc ||
                        img.getAttribute('data-src');

                    if (src && !img.src.includes(src)) {
                        img.src = src;
                    }

                    img.loading = 'eager';
                });

                // ĐỢI TẤT CẢ ẢNH LOAD XONG
                await Promise.all(
                    Array.from(document.images)
                        .filter(img => img.src)
                        .map(img => {
                            if (img.complete) return Promise.resolve();
                            return new Promise(res => {
                                img.onload = img.onerror = res;
                            });
                        })
                );
            }
            """)
            page.wait_for_timeout(800)
        except:
            pass

    def get_cookies(self):
        """Extract cookies từ browser context để dùng cho requests (thread-safe)"""
        global _browser_cookies
        try:
            cookies = self.ctx.cookies()
            cookie_dict = {}
            for cookie in cookies:
                cookie_dict[cookie['name']] = cookie['value']
            with _cookies_lock:
                _browser_cookies = cookie_dict
            self.log(f"Đã lấy {len(cookie_dict)} cookies từ browser", "info")
            return cookie_dict
        except Exception as e:
            self.log(f"Lỗi lấy cookies: {e}", "error")
            return {}

    def get_headers_for_referer(self, referer_url):
        """Tạo full headers với thông tin từ browser"""
        parsed = urlparse(referer_url)
        origin = f"{parsed.scheme}://{parsed.netloc}"
        
        return {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Accept": "image/avif,image/webp,image/apng,image/svg+xml,image/*,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9,vi;q=0.8",
            "Accept-Encoding": "gzip, deflate, br",
            "Connection": "keep-alive",
            "Referer": referer_url,
            "Origin": origin,
            "Sec-Ch-Ua": '"Not_A Brand";v="8", "Chromium";v="120", "Google Chrome";v="120"',
            "Sec-Ch-Ua-Mobile": "?0", 
            "Sec-Ch-Ua-Platform": '"Windows"',
            "Sec-Fetch-Dest": "image",
            "Sec-Fetch-Mode": "no-cors",
            "Sec-Fetch-Site": "cross-site",
        }

    def close(self):
        try:
            self.ctx.close()
            self.pw.stop()
        except:
            pass

# ══════════════════════════════════════════════════════════════
# 🔍 PARSING FUNCTIONS
# ══════════════════════════════════════════════════════════════

def parse_chapters(html, base_url):
    """Parse chapters từ HTML với container-based filtering + URL validation.
    
    QUAN TRỌNG: Chỉ chấp nhận chapter links có chứa manga slug từ base_url.
    Điều này đảm bảo không bị lấy nhầm chapters từ related/recommended.
    
    Ưu tiên tìm chapters trong các container phổ biến:
    - li.wp-manga-chapter (Madara theme - damconuong, manhwa18)
    - ul.row-content-chapter
    - .chapter-list, #chapter-list
    """
    soup = BeautifulSoup(html, "html.parser")
    chapters = set()
    
    # === EXTRACT MANGA SLUG FROM BASE URL ===
    # Ví dụ: https://damconuong.onl/truyen/tai-khoan-bi-mat-cua-nu-giao-su-2
    # -> manga_slug = "tai-khoan-bi-mat-cua-nu-giao-su-2"
    parsed_base = urlparse(base_url)
    base_path = parsed_base.path.rstrip("/")
    manga_slug = base_path.split("/")[-1] if base_path else ""
    
    # Nếu base_url đã là chapter link, lấy slug từ phần trước chapter
    if "/chapter-" in manga_slug or "/chuong-" in manga_slug:
        parts = base_path.split("/")
        for i, part in enumerate(parts):
            if "chapter" in part.lower() or "chuong" in part.lower():
                if i > 0:
                    manga_slug = parts[i - 1]
                break
    
    def extract_chapter_link(a_tag):
        """Trích xuất và validate link chapter từ thẻ <a>.
        
        Chỉ chấp nhận link nếu:
        1. Có pattern chapter/chuong
        2. VÀ chứa manga_slug (đảm bảo thuộc về manga đang tải)
        """
        href = a_tag.get("href", "")
        if not href:
            return None
        link = urljoin(base_url, href)
        link_clean = link.split("?")[0].rstrip("/")
        
        # Phải có pattern chapter/chuong
        if "/chapter-" not in link_clean and "/chuong-" not in link_clean:
            return None
        
        # === CRITICAL: Phải chứa manga_slug ===
        # Điều này loại bỏ chapters từ related/recommended
        if manga_slug and manga_slug not in link_clean:
            return None
        
        return link_clean
    
    # 1. Ưu tiên: Tìm trong các container chapter phổ biến (Madara Theme)
    chapter_containers = [
        # Madara Theme (damconuong.onl, manhwa18.cc và nhiều site khác)
        "li.wp-manga-chapter",
        "li.chapter-item",
        # Standard chapter lists
        ".chapter-list",
        "#chapter-list",
        "#chapterlist",
        ".list-chapter",
        "ul.row-content-chapter",
        ".version-chap",
        # Alternative selectors
        ".chapters-wrapper",
        ".manga-chapters",
        ".chapter-rows",
        "[class*='chapter-list']",
        "[id*='chapter-list']",
    ]
    
    # Thử từng container selector
    for selector in chapter_containers:
        try:
            container_elements = soup.select(selector)
            if container_elements:
                for element in container_elements:
                    for a in element.find_all("a", href=True):
                        chapter_link = extract_chapter_link(a)
                        if chapter_link:
                            chapters.add(chapter_link)
                # Nếu tìm thấy chapters trong container này, dùng luôn
                if chapters:
                    break
        except Exception:
            continue
    
    # 2. Fallback: Nếu không tìm thấy container hoặc không có chapter
    if not chapters:
        # Loại trừ các vùng sidebar, recommended, weekly, related
        exclude_selectors = [
            ".sidebar", "#sidebar",
            ".widget", ".widget-area",
            ".related", ".related-posts",
            ".recommended", ".recommendation",
            ".hot-today", ".top-weekly", ".top-monthly",
            ".c-sidebar", ".main-col-inner",
            ".sticky-sidebar", "aside",
            "nav", "footer", "header"
        ]
        
        # Tìm và loại bỏ các vùng không mong muốn
        excluded_elements = set()
        for selector in exclude_selectors:
            try:
                for el in soup.select(selector):
                    excluded_elements.add(el)
                    for child in el.find_all(True):
                        excluded_elements.add(child)
            except Exception:
                continue
        
        # Quét tất cả thẻ <a> nhưng bỏ qua các element trong vùng loại trừ
        for a in soup.find_all("a", href=True):
            if a in excluded_elements:
                continue
            is_excluded = False
            for parent in a.parents:
                if parent in excluded_elements:
                    is_excluded = True
                    break
            if is_excluded:
                continue
            
            chapter_link = extract_chapter_link(a)
            if chapter_link:
                chapters.add(chapter_link)
    
    return sorted(chapters, key=chapter_num)

def is_manga_image(url, lenient=False, from_reader_container=False):
    """Kiểm tra xem URL có phải ảnh manhwa không.
    
    Args:
        url: URL của ảnh
        lenient: Nếu True, sẽ mở rộng điều kiện filter (cho retry)
        from_reader_container: Nếu True, ảnh này được lấy từ container đọc truyện
                               -> tiêu chuẩn lọc ít khắt khe hơn
    """
    url_lower = url.lower()
    parsed = urlparse(url_lower)
    path = parsed.path
    ext = Path(path).suffix.lower()
    filename = path.split("/")[-1].lower()

    # ===== HARD REJECT: Các pattern chắc chắn không phải ảnh truyện =====
    for pattern in EXCLUDE_PATTERNS:
        if pattern in url_lower:
            return False
    
    # Skip các file không phải ảnh
    if ext in {".css", ".js", ".svg", ".woff", ".woff2", ".ttf", ".gif", ".ico"}:
        return False
    
    # ===== EXTENSION CHECKS =====
    allowed_exts = LENIENT_IMAGE_EXTS if lenient else STRICT_IMAGE_EXTS
    has_valid_ext = ext in allowed_exts
    
    # Với chế độ thường, không đúng ext thì bỏ qua
    if not has_valid_ext and not lenient:
        return False
    
    # ===== SPECIAL HANDLING FOR PNG/WEBP =====
    # PNG và WEBP thường là logo/icon. Chỉ chấp nhận nếu:
    # 1. Tên file chứa số (01.png, page_02.webp)
    # 2. Hoặc chứa từ khóa chapter/image/page
    # 3. Hoặc nằm trong reading container
    if ext in (".png", ".webp") and not from_reader_container:
        # Kiểm tra filename có chứa số không
        has_number_in_name = bool(re.search(r'\d+', filename))
        # Kiểm tra có keyword hợp lệ không
        valid_keywords = ["chapter", "image", "page", "img", "pic", "chap", "ep"]
        has_valid_keyword = any(kw in filename for kw in valid_keywords)
        
        if not (has_number_in_name or has_valid_keyword):
            return False
    
    # ===== ƯU TIÊN JPG/JPEG =====
    # Ảnh truyện chính thường là JPG
    is_preferred_format = ext in (".jpg", ".jpeg")
    
    # ===== FILENAME PATTERN CHECKS =====
    # Pattern tiêu chuẩn của ảnh truyện: số.jpg, 001.jpg, page_01.jpg, etc.
    if re.search(r'^\d+\.(jpg|jpeg|png|webp)$', filename):
        return True
    if re.search(r'^(page|p|img|image|ch|chap|pic)[_-]?\d+', filename):
        return True
    # Hash pattern phổ biến trên CDN: abc123def456.jpg
    if re.search(r'^[a-f0-9]{10,}\.(jpg|jpeg|png|webp)$', filename):
        return True
    
    # ===== DOMAIN CHECKS =====
    domain_match = any(domain in url_lower for domain in IMAGE_DOMAINS)
    
    # Nếu từ reading container và có extension hợp lệ -> chấp nhận
    if from_reader_container and has_valid_ext:
        return True
    
    # Nếu domain khớp và là định dạng ưu tiên -> chấp nhận
    if domain_match and is_preferred_format:
        return True
    
    # Domain khớp + extension hợp lệ + lenient mode
    if domain_match and has_valid_ext and lenient:
        return True
    
    # ===== PATH CHECKS =====
    # Các path chứa keyword liên quan đến manga/chapter
    path_keywords = ["chapter", "manga", "comic", "webtoon", "/uploads/", "/content/", "/images/"]
    path_match = any(kw in url_lower for kw in path_keywords)
    
    if path_match and has_valid_ext:
        return True
    
    # ===== LENIENT MODE EXTRAS =====
    if lenient:
        # Có extension hợp lệ và không bị loại trừ -> chấp nhận
        if has_valid_ext:
            return True
        # URL có nhiều segment (deep path) và domain cdn
        if url_lower.count('/') >= 4 and domain_match:
            return True
    
    return False

def parse_images(html, page_url, lenient=False):
    """Parse ảnh từ HTML với container-based filtering.
    
    Ưu tiên tìm ảnh trong các container đọc truyện:
    - div.reading-content (Madara theme - damconuong, manhwa18)
    - div.page-break (container chứa từng trang ảnh)
    - .chapter-content, .manga-reader, #chapter-reader
    
    Áp dụng filter chặt cho ảnh ngoài container.
    
    Args:
        html: Nội dung HTML
        page_url: URL của trang
        lenient: Nếu True, sẽ mở rộng điều kiện filter
    """
    soup = BeautifulSoup(html, "html.parser")
    imgs = []
    seen = set()
    all_found = []  # Debug: tất cả ảnh tìm được

    def try_add(src, from_reader=False):
        """Chuẩn hóa và add ảnh nếu hợp lệ.
        
        Args:
            src: URL nguồn ảnh
            from_reader: True nếu ảnh được lấy từ container đọc truyện
        """
        if not src or src.startswith("data:"):
            return
        # Loại bỏ khoảng trắng và ký tự xuống dòng
        src = src.strip()
        full = urljoin(page_url, src)
        
        if DEBUG_IMAGES:
            all_found.append(full)
        
        if full not in seen and is_manga_image(full, lenient, from_reader_container=from_reader):
            seen.add(full)
            imgs.append(full)

    def extract_images_from_element(element, from_reader=False):
        """Trích xuất tất cả ảnh từ một element."""
        for img in element.find_all("img"):
            # Thử nhiều data attribute theo thứ tự ưu tiên
            candidates = [
                img.get("data-src"),
                img.get("data-lazy-src"),
                img.get("data-original"),
                img.get("data-cfsrc"),
                img.get("data-full"),
                img.get("data-image"),
                img.get("data-lazyload"),
                img.get("data-bg"),
                img.get("data-echo"),
            ]
            
            # srcset - lấy URL đầu tiên
            srcset = img.get("srcset", "")
            if srcset:
                first_src = srcset.split(",")[0].split(" ")[0].strip()
                if first_src:
                    candidates.append(first_src)
            
            # data-srcset
            data_srcset = img.get("data-srcset")
            if data_srcset:
                first_src = data_srcset.split(",")[0].split(" ")[0].strip()
                if first_src:
                    candidates.append(first_src)
            
            # src là fallback cuối cùng
            candidates.append(img.get("src"))

            for cand in candidates:
                if cand:
                    try_add(cand, from_reader)

            # Ảnh trong <picture><source>
            picture = img.find_parent("picture")
            if picture:
                for source in picture.find_all("source"):
                    srcset = (source.get("srcset") or source.get("data-srcset") or "").strip()
                    if srcset:
                        first_src = srcset.split(",")[0].split(" ")[0].strip()
                        try_add(first_src, from_reader)
    
    # ===== 1. ƯU TIÊN: Tìm trong các container đọc truyện =====
    # Các selector container phổ biến, theo thứ tự ưu tiên
    reader_selectors = [
        # Madara Theme (damconuong.onl, manhwa18.cc)
        "div.reading-content",
        "div.page-break",  # Container cho từng trang ảnh
        ".read-container",
        # Standard selectors
        ".chapter-content",
        ".manga-reader",
        "#chapter-reader",
        ".content-manga",
        ".chapter-images",
        ".reader-content",
        ".viewer-content",
        # Fallback selectors
        ".entry-content .wp-block-image",
        ".page-content",
        "#viewer",
        "[class*='reading-content']",
        "[class*='chapter-content']",
    ]
    
    reader_containers = []
    for selector in reader_selectors:
        try:
            found = soup.select(selector)
            if found:
                reader_containers.extend(found)
        except Exception:
            continue
    
    # Loại bỏ duplicate containers
    reader_containers = list(dict.fromkeys(reader_containers))
    
    # Tìm ảnh trong các container đọc truyện (tiêu chuẩn lọc nhẹ hơn)
    if reader_containers:
        for container in reader_containers:
            extract_images_from_element(container, from_reader=True)
            
            # Tìm background-image trong style của container
            for div in container.select('[style*="background"]'):
                style = div.get("style", "")
                m = re.search(r'url\(["\']?(.*?)["\']?\)', style)
                if m:
                    try_add(m.group(1), from_reader=True)
    
    # ===== 2. FALLBACK: Nếu không tìm thấy ảnh trong container =====
    if not imgs:
        # Thử tìm trong toàn bộ trang với filter chặt
        extract_images_from_element(soup, from_reader=False)
    
    # ===== 3. NOSCRIPT: Một số site dùng để SEO/lazy loading =====
    for noscript in soup.find_all("noscript"):
        try:
            ns_soup = BeautifulSoup(noscript.decode_contents(), "html.parser")
            # Kiểm tra noscript có nằm trong reader container không
            parent = noscript.parent
            in_reader = False
            while parent:
                if parent in reader_containers:
                    in_reader = True
                    break
                parent = getattr(parent, 'parent', None)
            
            for img in ns_soup.find_all("img"):
                src = img.get("src") or img.get("data-src")
                if src:
                    try_add(src, from_reader=in_reader)
        except Exception:
            continue
    
    # ===== 4. BACKGROUND IMAGE FALLBACK =====
    if not imgs:
        for div in soup.select('[style*="background"]'):
            style = div.get("style", "")
            m = re.search(r'url\(["\']?(.*?)["\']?\)', style)
            if m:
                try_add(m.group(1), from_reader=False)
    
    # ===== DEBUG OUTPUT =====
    if DEBUG_IMAGES:
        if not imgs:
            print(f"[DEBUG] Không tìm thấy ảnh phù hợp từ {len(all_found)} ảnh tổng cộng")
            for url in all_found[:10]:
                print(f"  - {url[:100]}")
        else:
            print(f"[DEBUG] Tìm thấy {len(imgs)} ảnh từ {len(reader_containers)} container(s)")
    
    return imgs

# ══════════════════════════════════════════════════════════════
# ⬇️ DOWNLOAD FUNCTIONS
# ══════════════════════════════════════════════════════════════

def download_image(task, max_retries=3):
    """Download ảnh - sử dụng cookies từ browser để bypass CDN protection"""
    url, path, referer = task
    
    # Quick cancel check
    if state.is_cancelled:
        return False, 0
    
    # Skip nếu đã tải rồi
    if os.path.exists(path):
        try:
            size = os.path.getsize(path)
            if size > MIN_IMAGE_SIZE:
                return True, size
        except:
            pass
    
    # Parse origin từ referer
    parsed = urlparse(referer)
    origin = f"{parsed.scheme}://{parsed.netloc}"
    
    # Full headers để bypass CDN
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        "Accept": "image/avif,image/webp,image/apng,image/svg+xml,image/*,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9,vi;q=0.8",
        "Accept-Encoding": "gzip, deflate, br",
        "Connection": "keep-alive",
        "Referer": referer,
        "Origin": origin,
        "Sec-Ch-Ua": '"Not_A Brand";v="8", "Chromium";v="120", "Google Chrome";v="120"',
        "Sec-Ch-Ua-Mobile": "?0",
        "Sec-Ch-Ua-Platform": '"Windows"',
        "Sec-Fetch-Dest": "image",
        "Sec-Fetch-Mode": "no-cors",
        "Sec-Fetch-Site": "cross-site",
    }
    
    # Sử dụng cookies từ browser session (global, thread-safe)
    with _cookies_lock:
        cookies = dict(_browser_cookies) if _browser_cookies else None
    
    # Một số CDN (tnlycdn) block subdomain data.*, thử fallback sang domain gốc
    candidate_urls = [url]
    if "://data." in url:
        candidate_urls.append(url.replace("://data.", "://", 1))
    elif "//data." in url:
        candidate_urls.append(url.replace("//data.", "//", 1))
    
    # Use shared session for connection pooling
    session = get_shared_session()
    
    for cand in candidate_urls:
        backoff = INITIAL_BACKOFF
        for attempt in range(max_retries):
            try:
                r = session.get(cand, headers=headers, cookies=cookies, timeout=DOWNLOAD_TIMEOUT, allow_redirects=True)
                
                # Kiểm tra nếu bị block (403/captcha page). Nếu còn candidate khác thì thử tiếp.
                if r.status_code == 403 and cand != candidate_urls[-1]:
                    break
                
                # Thử thay đổi User-Agent nếu bị 403 trên candidate cuối
                if r.status_code == 403:
                    alt_ua = [
                        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.2 Safari/605.1.15",
                        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
                    ]
                    if attempt < len(alt_ua):
                        headers["User-Agent"] = alt_ua[attempt]
                        time.sleep(backoff)
                        continue
                
                r.raise_for_status()
                
                content = r.content
                content_type = r.headers.get('content-type', '')
                
                # Kiểm tra xem có phải ảnh thật không (tránh captcha HTML)
                if 'text/html' in content_type or b'<!DOCTYPE' in content[:100]:
                    if attempt < max_retries - 1:
                        time.sleep(backoff)
                        backoff = min(backoff * 2, MAX_BACKOFF)
                        continue
                    return False, 0
                
                if len(content) > MIN_IMAGE_SIZE:
                    with open(path, "wb") as f:
                        f.write(content)
                    return True, len(content)
            except Exception as e:
                if state.is_cancelled:
                    break
                if attempt < max_retries - 1:
                    time.sleep(backoff)
                    backoff = min(backoff * 2, MAX_BACKOFF)
        # Nếu thất bại với candidate hiện tại, thử candidate tiếp theo
    
    return False, 0

# ══════════════════════════════════════════════════════════════
# 🎴 MAIN APPLICATION CLASS (CustomTkinter UI)
# ══════════════════════════════════════════════════════════════

class ManhwaDownloaderApp:
    def __init__(self, root):
        self.root = root
        self.root.title("🎴 Manhwa Downloader Pro")
        self.root.geometry("900x700")
        self.root.minsize(800, 600)
        self.root.configure(fg_color=COLORS["bg_primary"])
        self.cf_page = None
        
        # Variables
        self.url_var = ctk.StringVar()
        self.mode_var = ctk.StringVar(value="all")
        self.start_var = ctk.StringVar(value="1")
        self.end_var = ctk.StringVar(value="999")
        self.tabs_var = ctk.IntVar(value=4)
        self.threads_var = ctk.IntVar(value=10)
        self.retry_var = ctk.IntVar(value=3)
        
        self.create_ui()
        self.load_url_history()
        
        self.root.protocol("WM_DELETE_WINDOW", self.on_closing)

    def create_ui(self):
        # Main container
        main_frame = ctk.CTkFrame(self.root, fg_color="transparent")
        main_frame.pack(fill="both", expand=True, padx=20, pady=20)
        
        # Header
        header_frame = ctk.CTkFrame(main_frame, fg_color="transparent")
        header_frame.pack(fill="x", pady=(0, 15))
        
        ctk.CTkLabel(
            header_frame,
            text="🎴 MANHWA DOWNLOADER PRO",
            font=ctk.CTkFont(size=24, weight="bold"),
            text_color=COLORS["accent"]
        ).pack(side="left")
        
        ctk.CTkLabel(
            header_frame,
            text="v2.1",
            font=ctk.CTkFont(size=12),
            text_color=COLORS["text_dim"]
        ).pack(side="left", padx=10)
        
        # Tab View
        self.tabview = ctk.CTkTabview(
            main_frame,
            fg_color=COLORS["bg_secondary"],
            segmented_button_fg_color=COLORS["bg_tertiary"],
            segmented_button_selected_color=COLORS["accent"],
            segmented_button_unselected_color=COLORS["bg_tertiary"],
            corner_radius=15
        )
        self.tabview.pack(fill="both", expand=True)
        
        # Create tabs
        self.tab_download = self.tabview.add("📥 Download")
        self.tab_settings = self.tabview.add("⚙️ Settings")
        self.tab_log = self.tabview.add("📝 Log")
        
        self.create_download_tab()
        self.create_settings_tab()
        self.create_log_tab()

    def create_download_tab(self):
        tab = self.tab_download
        
        # URL Section
        url_frame = ctk.CTkFrame(tab, fg_color=COLORS["bg_tertiary"], corner_radius=10)
        url_frame.pack(fill="x", padx=15, pady=15)
        
        ctk.CTkLabel(
            url_frame,
            text="🔗 URL Manga/Chapter",
            font=ctk.CTkFont(size=14, weight="bold"),
            text_color=COLORS["text"]
        ).pack(anchor="w", padx=15, pady=(15, 5))
        
        url_input_frame = ctk.CTkFrame(url_frame, fg_color="transparent")
        url_input_frame.pack(fill="x", padx=15, pady=(0, 15))
        
        self.url_entry = ctk.CTkEntry(
            url_input_frame,
            textvariable=self.url_var,
            placeholder_text="Dán URL manga hoặc chapter ở đây...",
            font=ctk.CTkFont(size=13),
            height=45,
            corner_radius=8,
            fg_color=COLORS["bg_secondary"],
            border_color=COLORS["border"]
        )
        self.url_entry.pack(side="left", fill="x", expand=True, padx=(0, 10))
        
        ctk.CTkButton(
            url_input_frame,
            text="📋",
            width=45,
            height=45,
            corner_radius=8,
            command=self.paste_url,
            fg_color=COLORS["bg_secondary"],
            hover_color=COLORS["accent"]
        ).pack(side="left")
        
        # URL History dropdown
        self.url_history_menu = ctk.CTkOptionMenu(
            url_frame,
            values=["Lịch sử URL..."],
            command=self.on_history_select,
            fg_color=COLORS["bg_secondary"],
            button_color=COLORS["accent"],
            button_hover_color=COLORS["accent_hover"],
            corner_radius=8,
            width=200
        )
        self.url_history_menu.pack(anchor="w", padx=15, pady=(0, 15))
        
        # Mode Selection
        mode_frame = ctk.CTkFrame(tab, fg_color=COLORS["bg_tertiary"], corner_radius=10)
        mode_frame.pack(fill="x", padx=15, pady=(0, 15))
        
        ctk.CTkLabel(
            mode_frame,
            text="📍 Chế độ tải",
            font=ctk.CTkFont(size=14, weight="bold"),
            text_color=COLORS["text"]
        ).pack(anchor="w", padx=15, pady=(15, 10))
        
        self.mode_selector = ctk.CTkSegmentedButton(
            mode_frame,
            values=["All", "From X", "Range", "New Only"],
            command=self.on_mode_change,
            font=ctk.CTkFont(size=12),
            fg_color=COLORS["bg_secondary"],
            selected_color=COLORS["accent"],
            selected_hover_color=COLORS["accent_hover"],
            unselected_color=COLORS["bg_secondary"],
            corner_radius=8
        )
        self.mode_selector.set("All")
        self.mode_selector.pack(fill="x", padx=15, pady=(0, 10))
        
        # Range inputs
        range_frame = ctk.CTkFrame(mode_frame, fg_color="transparent")
        range_frame.pack(fill="x", padx=15, pady=(0, 15))
        
        ctk.CTkLabel(range_frame, text="Từ chapter:", text_color=COLORS["text_dim"]).pack(side="left")
        self.start_entry = ctk.CTkEntry(
            range_frame, textvariable=self.start_var, width=80, 
            fg_color=COLORS["bg_secondary"], state="disabled"
        )
        self.start_entry.pack(side="left", padx=(5, 20))
        
        ctk.CTkLabel(range_frame, text="Đến:", text_color=COLORS["text_dim"]).pack(side="left")
        self.end_entry = ctk.CTkEntry(
            range_frame, textvariable=self.end_var, width=80,
            fg_color=COLORS["bg_secondary"], state="disabled"
        )
        self.end_entry.pack(side="left", padx=5)
        
        # Progress Section
        progress_frame = ctk.CTkFrame(tab, fg_color=COLORS["bg_tertiary"], corner_radius=10)
        progress_frame.pack(fill="x", padx=15, pady=(0, 15))
        
        ctk.CTkLabel(
            progress_frame,
            text="📊 Tiến trình",
            font=ctk.CTkFont(size=14, weight="bold"),
            text_color=COLORS["text"]
        ).pack(anchor="w", padx=15, pady=(15, 10))
        
        # Chapter progress
        self.chapter_label = ctk.CTkLabel(
            progress_frame,
            text="Chapter: ---",
            font=ctk.CTkFont(size=12),
            text_color=COLORS["text_dim"]
        )
        self.chapter_label.pack(anchor="w", padx=15)
        
        self.chapter_progress = ctk.CTkProgressBar(
            progress_frame,
            height=20,
            corner_radius=10,
            progress_color=COLORS["accent"],
            fg_color=COLORS["bg_secondary"]
        )
        self.chapter_progress.pack(fill="x", padx=15, pady=5)
        self.chapter_progress.set(0)
        
        # Total progress
        self.total_label = ctk.CTkLabel(
            progress_frame,
            text="Tổng: ---",
            font=ctk.CTkFont(size=12),
            text_color=COLORS["text_dim"]
        )
        self.total_label.pack(anchor="w", padx=15, pady=(10, 0))
        
        self.total_progress = ctk.CTkProgressBar(
            progress_frame,
            height=25,
            corner_radius=12,
            progress_color=COLORS["success"],
            fg_color=COLORS["bg_secondary"]
        )
        self.total_progress.pack(fill="x", padx=15, pady=5)
        self.total_progress.set(0)
        
        # Stats
        self.stats_label = ctk.CTkLabel(
            progress_frame,
            text="⚡ 0 B/s  |  📥 0/0 ảnh  |  💾 0 B  |  ⏱️ ETA: --:--",
            font=ctk.CTkFont(size=12),
            text_color=COLORS["accent"]
        )
        self.stats_label.pack(anchor="w", padx=15, pady=(5, 15))
        
        # Control Buttons
        btn_frame = ctk.CTkFrame(tab, fg_color="transparent")
        btn_frame.pack(fill="x", padx=15, pady=(0, 10))
        
        self.btn_start = ctk.CTkButton(
            btn_frame,
            text="🚀 Bắt đầu",
            font=ctk.CTkFont(size=14, weight="bold"),
            height=45,
            corner_radius=10,
            fg_color=COLORS["accent"],
            hover_color=COLORS["accent_hover"],
            command=self.start_download
        )
        self.btn_start.pack(side="left", padx=(0, 10))
        
        self.btn_pause = ctk.CTkButton(
            btn_frame,
            text="⏸️ Tạm dừng",
            font=ctk.CTkFont(size=13),
            height=45,
            corner_radius=10,
            fg_color=COLORS["bg_tertiary"],
            hover_color=COLORS["warning"],
            command=self.pause_download,
            state="disabled"
        )
        self.btn_pause.pack(side="left", padx=(0, 10))
        
        self.btn_resume = ctk.CTkButton(
            btn_frame,
            text="▶️ Tiếp tục",
            font=ctk.CTkFont(size=13),
            height=45,
            corner_radius=10,
            fg_color=COLORS["bg_tertiary"],
            hover_color=COLORS["success"],
            command=self.resume_download,
            state="disabled"
        )
        self.btn_resume.pack(side="left", padx=(0, 10))
        
        self.btn_cancel = ctk.CTkButton(
            btn_frame,
            text="❌ Hủy",
            font=ctk.CTkFont(size=13),
            height=45,
            corner_radius=10,
            fg_color=COLORS["bg_tertiary"],
            hover_color=COLORS["error"],
            command=self.cancel_download,
            state="disabled"
        )
        self.btn_cancel.pack(side="left")
        
        ctk.CTkButton(
            btn_frame,
            text="📂 Mở thư mục",
            font=ctk.CTkFont(size=13),
            height=45,
            corner_radius=10,
            fg_color=COLORS["bg_tertiary"],
            hover_color=COLORS["accent"],
            command=self.open_folder
        ).pack(side="right")

    def create_settings_tab(self):
        tab = self.tab_settings
        
        # Settings Card
        settings_frame = ctk.CTkFrame(tab, fg_color=COLORS["bg_tertiary"], corner_radius=10)
        settings_frame.pack(fill="x", padx=15, pady=15)
        
        ctk.CTkLabel(
            settings_frame,
            text="🔧 Cài đặt tải xuống",
            font=ctk.CTkFont(size=16, weight="bold"),
            text_color=COLORS["text"]
        ).pack(anchor="w", padx=20, pady=(20, 15))
        
        # Tabs setting
        self.create_slider_setting(settings_frame, "Browser Tabs:", self.tabs_var, 1, 8, 
                                   "Số tab browser mở đồng thời")
        
        # Threads setting
        self.create_slider_setting(settings_frame, "Download Threads:", self.threads_var, 1, 20,
                                   "Số luồng tải ảnh song song")
        
        # Retry setting
        self.create_slider_setting(settings_frame, "Max Retries:", self.retry_var, 1, 10,
                                   "Số lần thử lại khi tải thất bại")
        
        # Actions
        action_frame = ctk.CTkFrame(tab, fg_color=COLORS["bg_tertiary"], corner_radius=10)
        action_frame.pack(fill="x", padx=15, pady=(0, 15))
        
        ctk.CTkLabel(
            action_frame,
            text="🗂️ Quản lý",
            font=ctk.CTkFont(size=16, weight="bold"),
            text_color=COLORS["text"]
        ).pack(anchor="w", padx=20, pady=(20, 15))
        
        btn_row = ctk.CTkFrame(action_frame, fg_color="transparent")
        btn_row.pack(fill="x", padx=20, pady=(0, 20))
        
        ctk.CTkButton(
            btn_row,
            text="🗑️ Xóa lịch sử URL",
            fg_color=COLORS["bg_secondary"],
            hover_color=COLORS["error"],
            corner_radius=8,
            command=self.clear_history
        ).pack(side="left", padx=(0, 10))
        
        ctk.CTkButton(
            btn_row,
            text="📜 Xuất Log",
            fg_color=COLORS["bg_secondary"],
            hover_color=COLORS["accent"],
            corner_radius=8,
            command=self.export_log
        ).pack(side="left")

    def create_slider_setting(self, parent, label, variable, min_val, max_val, description):
        frame = ctk.CTkFrame(parent, fg_color="transparent")
        frame.pack(fill="x", padx=20, pady=(0, 15))
        
        label_frame = ctk.CTkFrame(frame, fg_color="transparent")
        label_frame.pack(fill="x")
        
        ctk.CTkLabel(
            label_frame,
            text=label,
            font=ctk.CTkFont(size=13),
            text_color=COLORS["text"]
        ).pack(side="left")
        
        value_label = ctk.CTkLabel(
            label_frame,
            text=str(variable.get()),
            font=ctk.CTkFont(size=13, weight="bold"),
            text_color=COLORS["accent"]
        )
        value_label.pack(side="right")
        
        slider = ctk.CTkSlider(
            frame,
            from_=min_val,
            to=max_val,
            number_of_steps=max_val - min_val,
            variable=variable,
            progress_color=COLORS["accent"],
            button_color=COLORS["accent"],
            button_hover_color=COLORS["accent_hover"],
            fg_color=COLORS["bg_secondary"]
        )
        slider.pack(fill="x", pady=(5, 0))
        
        # Update value label when slider changes
        def update_value(*args):
            value_label.configure(text=str(int(variable.get())))
        variable.trace_add("write", update_value)
        
        ctk.CTkLabel(
            frame,
            text=description,
            font=ctk.CTkFont(size=11),
            text_color=COLORS["text_dim"]
        ).pack(anchor="w", pady=(5, 0))

    def create_log_tab(self):
        tab = self.tab_log
        
        # Log frame
        log_frame = ctk.CTkFrame(tab, fg_color=COLORS["bg_tertiary"], corner_radius=10)
        log_frame.pack(fill="both", expand=True, padx=15, pady=15)
        
        # Header with buttons
        header = ctk.CTkFrame(log_frame, fg_color="transparent")
        header.pack(fill="x", padx=15, pady=(15, 10))
        
        ctk.CTkLabel(
            header,
            text="📝 Log Console",
            font=ctk.CTkFont(size=14, weight="bold"),
            text_color=COLORS["text"]
        ).pack(side="left")
        
        ctk.CTkButton(
            header,
            text="🗑️ Xóa",
            width=80,
            height=30,
            corner_radius=6,
            fg_color=COLORS["bg_secondary"],
            hover_color=COLORS["error"],
            command=self.clear_log
        ).pack(side="right")
        
        # Log textbox
        self.log_text = ctk.CTkTextbox(
            log_frame,
            font=ctk.CTkFont(family="Consolas", size=11),
            fg_color=COLORS["bg_secondary"],
            text_color=COLORS["text"],
            corner_radius=8,
            wrap="word"
        )
        self.log_text.pack(fill="both", expand=True, padx=15, pady=(0, 15))
        
        # Configure log tags (CTkTextbox uses tkinter Text internally)
        self.log_text._textbox.tag_configure("info", foreground=COLORS["accent"])
        self.log_text._textbox.tag_configure("success", foreground=COLORS["success"])
        self.log_text._textbox.tag_configure("warning", foreground=COLORS["warning"])
        self.log_text._textbox.tag_configure("error", foreground=COLORS["error"])
        self.log_text._textbox.tag_configure("time", foreground=COLORS["text_dim"])

    # ══════════════════════════════════════════════════════════════
    # UI Helper Methods
    # ══════════════════════════════════════════════════════════════

    def on_history_select(self, choice):
        if choice != "Lịch sử URL...":
            self.url_var.set(choice)

    def paste_url(self):
        try:
            url = self.root.clipboard_get()
            self.url_var.set(url)
        except:
            pass

    def on_mode_change(self, value):
        self.mode_var.set(value.lower().replace(" ", "_"))
        if value in ["From X", "Range"]:
            self.start_entry.configure(state="normal")
        else:
            self.start_entry.configure(state="disabled")
        
        if value == "Range":
            self.end_entry.configure(state="normal")
        else:
            self.end_entry.configure(state="disabled")

    # create_card is not needed with new customtkinter UI
    # Kept for backward compatibility if referenced elsewhere
    def create_card(self, parent, title):
        frame = ctk.CTkFrame(parent, fg_color=COLORS["bg_tertiary"], corner_radius=10)
        frame.pack(fill="x", pady=5, padx=15)
        if title:
            ctk.CTkLabel(frame, text=title, font=ctk.CTkFont(size=14, weight="bold"),
                        text_color=COLORS["text"]).pack(anchor="w", padx=15, pady=(15, 5))
        return frame

    def log(self, msg, level="info"):
        timestamp = get_timestamp()
        
        def update():
            # CTkTextbox uses insert method slightly differently
            self.log_text._textbox.insert(tk.END, f"[{timestamp}] ", "time")
            
            icons = {"info": "ℹ️", "success": "✅", "warning": "⚠️", "error": "❌"}
            icon = icons.get(level, "")
            
            self.log_text._textbox.insert(tk.END, f"{icon} {msg}\n", level)
            self.log_text._textbox.see(tk.END)
        
        self.root.after(0, update)

    def load_url_history(self):
        history = load_history()
        urls = history.get("urls", [])
        if urls:
            self.url_history_menu.configure(values=["Lịch sử URL..."] + urls)

    def paste_url(self):
        try:
            url = self.root.clipboard_get()
            self.url_var.set(url)
        except:
            pass

    def wait_cloudflare_verify(self, browser, url, site):
        """Mở trang để bạn bấm Verify Cloudflare rồi mới tiếp tục"""
        if not site or not site.get("cloudflare"):
            return None

        self.log("🛡️ Cloudflare: mở Chrome, bấm Verify rồi nhấn OK để tiếp tục", "warning")

        done_event = threading.Event()

        def prompt():
            try:
                messagebox.showinfo(
                    "Cloudflare",
                    "Trong cửa sổ Chrome vừa mở, hãy bấm Verify/I'm not a robot.\n"
                    "Chỉ nhấn OK sau khi đã Verify xong (tab sẽ được giữ nguyên)."
                )
            finally:
                done_event.set()

        # Mở hoặc tái sử dụng tab để tránh mở nhiều tab
        page = None
        if self.cf_page and not self.cf_page.is_closed():
            page = self.cf_page
            try:
                page.bring_to_front()
            except:
                pass
        else:
            page = browser.ctx.new_page()
            self.cf_page = page
            try:
                page.goto(url, timeout=60000)
            except Exception as e:
                self.log(f"Cloudflare page load cảnh báo: {e}", "warning")

        self.root.after(0, prompt)
        done_event.wait()

        # Giữ tab lại để cookie/cf token ổn định, bạn có thể tự đóng nếu muốn
        return page

    # This old on_mode_change is duplicated from tkinter version, not used with CTk
    # The new on_mode_change(self, value) is defined earlier for CTkSegmentedButton

    def update_buttons(self, running=False, paused=False):
        # CTkButton uses configure(state="normal"/"disabled")
        if running and not paused:
            self.btn_start.configure(state="disabled")
            self.btn_pause.configure(state="normal")
            self.btn_resume.configure(state="disabled")
            self.btn_cancel.configure(state="normal")
        elif running and paused:
            self.btn_start.configure(state="disabled")
            self.btn_pause.configure(state="disabled")
            self.btn_resume.configure(state="normal")
            self.btn_cancel.configure(state="normal")
        else:
            self.btn_start.configure(state="normal")
            self.btn_pause.configure(state="disabled")
            self.btn_resume.configure(state="disabled")
            self.btn_cancel.configure(state="disabled")

    def update_progress(self):
        # CTkProgressBar uses set() with value 0-1, CTkLabel uses configure()
        if state.total_images > 0:
            pct = state.downloaded_images / state.total_images
            self.total_progress.set(pct)
            self.total_label.configure(
                text=f"Tổng: {state.downloaded_images}/{state.total_images} ảnh ({pct*100:.1f}%)")
        
        if state.start_time:
            elapsed = time.time() - state.start_time
            speed = state.total_bytes / elapsed if elapsed > 0 else 0
            
            if speed > 0 and state.downloaded_images > 0:
                remaining = state.total_images - state.downloaded_images
                avg_size = state.total_bytes / state.downloaded_images
                eta = (remaining * avg_size) / speed
            else:
                eta = 0
            
            self.stats_label.configure(
                text=f"⚡ {format_size(speed)}/s  |  "
                     f"📥 {state.downloaded_images}/{state.total_images} ảnh  |  "
                     f"💾 {format_size(state.total_bytes)}  |  "
                     f"⏱️ ETA: {format_time(eta)}")

    def start_download(self):
        url = self.url_var.get().strip()
        if not url:
            messagebox.showerror("Lỗi", "Vui lòng nhập URL!")
            return
        
        add_to_history(url)
        self.load_url_history()
        
        state.reset()
        state.is_running = True
        self.update_buttons(running=True)
        
        self.log("=" * 50, "info")
        self.log(f"Bắt đầu tải: {url}", "info")
        
        threading.Thread(target=self.download_worker, args=(url,), daemon=True).start()

    def pause_download(self):
        state.is_paused = True
        self.update_buttons(running=True, paused=True)
        self.log("⏸️ Đã tạm dừng", "warning")

    def resume_download(self):
        state.is_paused = False
        self.update_buttons(running=True, paused=False)
        self.log("▶️ Tiếp tục tải", "info")

    def cancel_download(self):
        state.is_cancelled = True
        state.is_running = False
        self.update_buttons(running=False)
        self.log("❌ Đã hủy download", "error")

    def download_worker(self, url):
        browser = None  # Track browser for cleanup in finally
        try:
            # Reset session pool for fresh connections
            reset_session_pool()
            mkdir(BASE_DIR)
            name = manga_name(url)
            manga_dir = os.path.join(BASE_DIR, name)
            mkdir(manga_dir)
            
            site = detect_site(url)
            max_tabs = safe_int(self.tabs_var.get(), default=DEFAULT_MAX_TABS, min_val=1, max_val=8)
            max_threads = safe_int(self.threads_var.get(), default=DEFAULT_MAX_THREADS, min_val=1, max_val=20)
            max_retries = safe_int(self.retry_var.get(), default=DEFAULT_MAX_RETRIES, min_val=1, max_val=10)
            wait_time = site["wait_time"] if site else 1500
            
            self.log(f"📚 Manga: {name}", "info")
            if site:
                self.log(f"🌐 Website: {site['name']}", "info")
            
            browser = Browser(self.log)
            browser.start()
            self.log("🌐 Chrome đã mở - Nếu có Cloudflare, bấm Verify", "info")
            
            # Refocus app window after Chrome opens
            self.root.after(500, lambda: self.root.lift())
            self.root.after(500, lambda: self.root.focus_force())

            # Cho phép người dùng xác minh Cloudflare trước khi fetch
            verify_page = self.wait_cloudflare_verify(browser, url, site)
            initial_html = None
            if verify_page:
                try:
                    initial_html = verify_page.content()
                    # Lấy cookies từ browser sau khi vượt Cloudflare để dùng cho download
                    browser.get_cookies()
                except:
                    initial_html = None

            # Get chapters
            if "/chapter-" in url or "/chuong-" in url:
                chapters = [url]
            else:
                html = initial_html if initial_html else browser.fetch_one(url, wait_time)
                all_chapters = parse_chapters(html, url)

                # Nếu chưa thấy chapter và có Cloudflare, cho phép verify rồi thử lại
                if not all_chapters and site and site.get("cloudflare"):
                    self.log("🔁 Không thấy chapter, có thể chưa vượt Cloudflare. Hãy Verify rồi nhấn OK để thử lại.", "warning")
                    verify_page = self.wait_cloudflare_verify(browser, url, site)
                    try:
                        if verify_page:
                            verify_page.goto(url, timeout=60000)
                            verify_page.wait_for_timeout(wait_time + 1000)
                            html = verify_page.content()
                        else:
                            html = browser.fetch_one(url, wait_time + 1000)
                    except Exception:
                        html = browser.fetch_one(url, wait_time + 1000)
                    all_chapters = parse_chapters(html, url)
                
                # Get mode from CTkSegmentedButton
                mode_str = self.mode_selector.get()
                mode_map = {"All": 0, "From X": 1, "Range": 2, "New Only": 3}
                mode = mode_map.get(mode_str, 0)
                start = safe_int(self.start_var.get(), default=1)
                end = safe_int(self.end_var.get(), default=999)
                
                if mode == 0:  # All
                    chapters = all_chapters
                elif mode == 1:  # From X
                    chapters = [c for c in all_chapters if chapter_num(c) >= start]
                elif mode == 2:  # Range
                    chapters = [c for c in all_chapters if start <= chapter_num(c) <= end]
                else:  # Only new
                    chapters = [c for c in all_chapters 
                               if not is_downloaded(name, chapter_name(c))]
                
                self.log(f"📖 Tìm thấy {len(all_chapters)} chapters | Tải: {len(chapters)}", "info")
            
            if not chapters:
                self.log("Không có chapter nào để tải!", "warning")
                return  # finally block will handle cleanup
            
            state.total_chapters = len(chapters)
            
            # Collect all image tasks
            self.log("🔍 Đang quét ảnh...", "info")
            all_tasks = []
            
            i = 0
            while i < len(chapters) and not state.is_cancelled:
                batch = chapters[i:i + max_tabs]
                results = browser.fetch_batch(batch, max_tabs, wait_time)
                
                failed_chapters = []  # Các chapter cần retry
                
                for ch_url in batch:
                    if state.is_cancelled:
                        break
                    
                    ch_name = chapter_name(ch_url)
                    html = results.get(ch_url, "")
                    imgs = parse_images(html, ch_url)
                    
                    if imgs:
                        ch_dir = os.path.join(manga_dir, ch_name)
                        mkdir(ch_dir)
                        
                        for j, img_url in enumerate(imgs, 1):
                            path = build_image_path(ch_dir, j, img_url)
                            all_tasks.append((img_url, path, ch_url, ch_name))
                        
                        self.log(f"   ✓ {ch_name}: {len(imgs)} ảnh", "success")
                    else:
                        # Đánh dấu để retry sau
                        failed_chapters.append(ch_url)
                        self.log(f"   ⏳ {ch_name}: đang retry...", "warning")
                
                # Lưu cookies sau mỗi batch (ảnh CDN có thể set cookie riêng)
                browser.get_cookies()
                
                # Retry các chapter thất bại với wait time dài hơn
                for ch_url in failed_chapters:
                    if state.is_cancelled:
                        break
                    
                    ch_name = chapter_name(ch_url)
                    # Fetch lại với deep scroll + reload để ép lazy load
                    html = browser.fetch_one_deep_reload(ch_url, wait_time + 1000)
                    # Thử parse với lenient mode
                    imgs = parse_images(html, ch_url, lenient=True)
                    
                    if imgs:
                        ch_dir = os.path.join(manga_dir, ch_name)
                        mkdir(ch_dir)
                        
                        for j, img_url in enumerate(imgs, 1):
                            path = build_image_path(ch_dir, j, img_url)
                            all_tasks.append((img_url, path, ch_url, ch_name))
                        
                        self.log(f"   ✓ {ch_name}: {len(imgs)} ảnh (retry thành công)", "success")
                    else:
                        self.log(f"   ✗ {ch_name}: không tìm thấy ảnh sau retry", "error")
                
                i += max_tabs
            
            # Cập nhật cookies lần cuối trước khi đóng browser
            browser.get_cookies()
            # browser.close() is handled by finally block
            
            if state.is_cancelled:
                self.log("Download đã bị hủy", "error")
                return  # finally block will handle cleanup
            
            state.total_images = len(all_tasks)
            state.start_time = time.time()
            
            self.log(f"📊 Tổng: {len(all_tasks)} ảnh từ {len(chapters)} chapters", "info")
            self.log(f"⬇️ Đang tải ({max_threads} threads)...", "info")
            
            # Download images
            current_chapter = ""
            chapter_count = 0
            chapter_total = 0
            # Use Counter for efficient counting
            chapter_image_counts = Counter(ch_name for _, _, _, ch_name in all_tasks)
            
            def download_task(task):
                nonlocal current_chapter, chapter_count, chapter_total
                
                img_url, path, ch_url, ch_name = task

                # Respect pause/cancel trong worker threads
                while state.is_paused and not state.is_cancelled:
                    time.sleep(0.2)
                if state.is_cancelled:
                    return False
                
                if ch_name != current_chapter:
                    with _chapter_lock:
                        # Double-check inside lock to avoid race condition
                        if ch_name != current_chapter:
                            if current_chapter:
                                mark_downloaded(name, current_chapter)
                            current_chapter = ch_name
                            chapter_count = chapter_image_counts.get(ch_name, 0)
                            chapter_total = 0
                            self.root.after(0, lambda cn=ch_name: self.chapter_label.configure(
                                text=f"Chapter: {cn}"))
                            self.root.after(0, lambda: self.chapter_progress.set(0))
                
                success, size = download_image((img_url, path, ch_url), max_retries)
                
                if success:
                    state.downloaded_images += 1
                    state.total_bytes += size
                else:
                    state.failed_images += 1
                
                chapter_total += 1
                
                # Update UI less frequently to reduce overhead (every 5 images)
                if state.downloaded_images % 5 == 0 or state.downloaded_images == state.total_images:
                    if chapter_count > 0:
                        ch_pct = chapter_total / chapter_count
                        self.root.after(0, lambda p=ch_pct: self.chapter_progress.set(p))
                    self.root.after(0, self.update_progress)
                
                return success
            
            with concurrent.futures.ThreadPoolExecutor(max_threads) as executor:
                list(executor.map(download_task, all_tasks))
            
            # Mark last chapter
            if current_chapter:
                mark_downloaded(name, current_chapter)
            
            # Summary
            elapsed = time.time() - state.start_time
            self.log("=" * 50, "info")
            self.log(f"✅ HOÀN TẤT!", "success")
            self.log(f"   📥 Thành công: {state.downloaded_images}/{state.total_images}", "success")
            if state.failed_images > 0:
                self.log(f"   ❌ Lỗi: {state.failed_images}", "error")
            self.log(f"   💾 Dung lượng: {format_size(state.total_bytes)}", "info")
            self.log(f"   ⏱️ Thời gian: {format_time(elapsed)}", "info")
            self.log(f"   📂 Thư mục: {manga_dir}", "info")
            
        except Exception as e:
            self.log(f"Lỗi: {str(e)}", "error")
        
        finally:
            # Ensure browser is always closed
            if browser is not None:
                try:
                    browser.close()
                except Exception:
                    pass
            self.cf_page = None
            state.is_running = False
            self.root.after(0, lambda: self.update_buttons(running=False))

    def open_folder(self):
        """Open folder in file manager (cross-platform, WSL compatible)"""
        mkdir(BASE_DIR)
        try:
            system = platform.system()
            
            # Check if running in WSL (read file once)
            is_wsl = False
            try:
                with open("/proc/version", "r") as f:
                    version_info = f.read().lower()
                    is_wsl = "microsoft" in version_info or "wsl" in version_info
            except:
                pass
            
            if system == "Windows":
                os.startfile(BASE_DIR)
            elif is_wsl:
                # WSL: convert path and use explorer.exe
                try:
                    # Thử dùng wslpath trước
                    win_path = subprocess.check_output(
                        ["wslpath", "-w", BASE_DIR], 
                        text=True, stderr=subprocess.DEVNULL
                    ).strip()
                except:
                    # Fallback: chuyển đổi thủ công /mnt/X/... -> X:\...
                    if BASE_DIR.startswith("/mnt/") and len(BASE_DIR) > 5:
                        drive_letter = BASE_DIR[5].upper()
                        rest_path = BASE_DIR[6:].replace("/", "\\")
                        win_path = f"{drive_letter}:{rest_path}"
                    else:
                        win_path = None
                
                if win_path:
                    try:
                        subprocess.Popen(["explorer.exe", win_path])
                        return
                    except:
                        pass
                
                # Fallback cuối: hiện dialog với cả 2 đường dẫn
                messagebox.showinfo("Thư mục", f"Đường dẫn Windows:\\n{win_path or 'N/A'}\\n\\nĐường dẫn Linux:\\n{BASE_DIR}")
            elif system == "Darwin":
                subprocess.run(["open", BASE_DIR], check=True)
            else:
                try:
                    subprocess.run(["xdg-open", BASE_DIR], check=True)
                except:
                    messagebox.showinfo("Thư mục", f"Mở thư mục tại:\\n{BASE_DIR}")
        except Exception as e:
            messagebox.showinfo("Thư mục", f"Đường dẫn:\n{BASE_DIR}")

    def export_log(self):
        try:
            # CTkTextbox uses ._textbox to access internal Text widget
            content = self.log_text._textbox.get("1.0", tk.END)
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            filename = f"download_log_{timestamp}.txt"
            filepath = os.path.join(os.getcwd(), filename)
            
            with open(filepath, "w", encoding="utf-8") as f:
                f.write(content)
            
            self.log(f"📜 Log đã lưu: {filename}", "success")
            messagebox.showinfo("Thành công", f"Log đã lưu tại:\n{filepath}")
        except Exception as e:
            messagebox.showerror("Lỗi", f"Không thể xuất log: {e}")

    def clear_log(self):
        # CTkTextbox uses ._textbox to access internal Text widget
        self.log_text._textbox.delete("1.0", tk.END)

    def clear_history(self):
        if messagebox.askyesno("Xác nhận", "Xóa toàn bộ lịch sử URL?"):
            try:
                _history_manager.clear()
                if os.path.exists(HISTORY_FILE):
                    os.remove(HISTORY_FILE)
                _history_manager.invalidate_cache()
                self.url_history_menu.configure(values=["Lịch sử URL..."])
                self.log("🗑️ Đã xóa lịch sử", "info")
            except Exception as e:
                self.log(f"Lỗi xóa history: {e}", "error")

    def on_closing(self):
        if state.is_running:
            if messagebox.askyesno("Xác nhận", "Đang tải, bạn có muốn thoát?"):
                state.is_cancelled = True
                time.sleep(0.5)
                self.root.destroy()
        else:
            self.root.destroy()

# ══════════════════════════════════════════════════════════════
# 🚀 MAIN
# ══════════════════════════════════════════════════════════════

if __name__ == "__main__":
    root = ctk.CTk()  # Use CustomTkinter root window
    app = ManhwaDownloaderApp(root)
    root.mainloop()
