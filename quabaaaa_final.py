import os
import re
import time
import random
import requests
import threading
import subprocess
from urllib.parse import urlparse, urljoin
from bs4 import BeautifulSoup
import tkinter as tk
from tkinter import ttk, messagebox
import concurrent.futures

# ======================================================
# CONFIG
# ======================================================

BASE_DIR = os.path.join(os.getcwd(), "Downloaded_Images")
HEADERS = {"User-Agent": "Mozilla/5.0"}

# Pattern chính xác cho ảnh manhwa
MANHWA_PATTERN = re.compile(
    r"https://img\d+\.manhwa18\.cc/chapters/\d+/\d+/\d+-\d+\.jpg"
)

# ======================================================
# UTILS
# ======================================================

def create_dir(path):
    if not os.path.exists(path):
        os.makedirs(path, exist_ok=True)

def log(text):
    """Thread-safe logging to the text widget"""
    try:
        text_log.after(0, lambda: text_log.insert(tk.END, text + "\n"))
        text_log.after(0, lambda: text_log.see(tk.END))
    except Exception:
        pass

def extract_manga_name(url):
    """Trích xuất tên truyện từ URL"""
    # URL: https://manhwa18.cc/webtoon/touch-me-tease-me-uncensored
    # Kết quả: touch-me-tease-me-uncensored
    parts = url.rstrip('/').split('/')
    for i, part in enumerate(parts):
        if part == 'webtoon' and i + 1 < len(parts):
            return parts[i + 1]
    return parts[-1]  # Fallback: lấy phần cuối cùng

def extract_manhwa_images(soup, page_url):
    """Chỉ lấy ảnh khớp pattern manhwa, bỏ ảnh rác"""
    valid = []
    
    for img in soup.find_all("img"):
        src = img.get("src")
        if not src:
            continue
        img_url = urljoin(page_url, src)
        
        # CHỈ lấy ảnh khớp pattern manhwa18.cc
        if MANHWA_PATTERN.match(img_url):
            valid.append(img_url)
    
    return valid

def download_single_image(img_url, save_dir, idx, total_count):
    """Download a single image - running in a thread"""
    try:
        r = requests.get(img_url, headers=HEADERS, timeout=10)
        r.raise_for_status()

        filename = os.path.basename(urlparse(img_url).path)
        filepath = os.path.join(save_dir, filename)

        with open(filepath, "wb") as f:
            f.write(r.content)

        log(f"   ✔ Tải xong {idx}/{total_count}: {filename}")

    except Exception as e:
        log(f"❌ Lỗi tải {idx}/{total_count}: {e}")

def download_images(image_urls, save_dir, max_workers=5):
    create_dir(save_dir)
    total_imgs = len(image_urls)

    log(f"🚀 Tải {total_imgs} ảnh với {max_workers} luồng...")

    with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures = []
        for idx, img_url in enumerate(image_urls, start=1):
            future = executor.submit(download_single_image, img_url, save_dir, idx, total_imgs)
            futures.append(future)
        
        concurrent.futures.wait(futures)

def crawl_single_chapter(url, manga_folder):
    """Tải 1 chapter vào thư mục manga_folder/chapter-X"""
    try:
        chap_id = url.rstrip("/").split("/")[-1]
        log(f"\n🔍 Đang quét: {chap_id}")

        r = requests.get(url, headers=HEADERS, timeout=10)
        r.raise_for_status()

        soup = BeautifulSoup(r.text, "html.parser")
        imgs = extract_manhwa_images(soup, url)

        if not imgs:
            log(f"⚠ {chap_id}: Không tìm thấy ảnh manhwa.")
            return

        log(f"📌 {chap_id}: Tìm thấy {len(imgs)} ảnh.")

        # Lưu vào: manga_folder/chapter-X
        save_dir = os.path.join(manga_folder, chap_id)
        create_dir(save_dir)

        download_images(imgs, save_dir)

        log(f"🎉 Hoàn thành {chap_id}")

    except Exception as e:
        log(f"❌ Lỗi: {e}")

# ======================================================
# MULTI-CHAPTER
# ======================================================

def detect_all_chapters(main_url):
    """Tự động lấy tất cả chapter từ URL truyện chính"""
    log(f"🔎 Đang lấy danh sách chapter...")

    try:
        r = requests.get(main_url, headers=HEADERS, timeout=10)
        r.raise_for_status()
    except Exception as e:
        log(f"❌ Lỗi truy cập trang chính: {e}")
        return []

    soup = BeautifulSoup(r.text, "html.parser")
    links = soup.find_all("a", href=True)

    chapters = []
    base_url = main_url.rstrip('/')

    for a in links:
        href = a["href"]
        full_url = urljoin(main_url, href)
        
        # Chỉ lấy link có dạng: base_url/chapter-X
        if full_url.startswith(base_url + "/chapter-"):
            chapters.append(full_url)

    # Loại bỏ trùng lặp và sắp xếp theo số chapter
    chapters = sorted(set(chapters), key=lambda x: extract_chapter_number(x))

    log(f"📌 Tìm thấy {len(chapters)} chapter.")
    
    if chapters:
        log(f"✅ Chapter đầu: chapter-{extract_chapter_number(chapters[0])}")
        log(f"✅ Chapter cuối: chapter-{extract_chapter_number(chapters[-1])}")

    return chapters

def extract_chapter_number(url):
    """Trích xuất số chapter từ URL để sắp xếp"""
    match = re.search(r'/chapter-(\d+)', url)
    if match:
        return int(match.group(1))
    return 0

# ======================================================
# GUI
# ======================================================

def open_folder():
    """Mở thư mục Downloaded_Images"""
    if os.path.exists(BASE_DIR):
        subprocess.Popen(f'explorer "{os.path.abspath(BASE_DIR)}"')
    else:
        messagebox.showwarning("Chưa có thư mục", "Thư mục chưa được tạo!")

def start_download():
    url_input = entry_url.get().strip()

    if not url_input:
        messagebox.showerror("Thiếu URL", "Bạn chưa nhập link!")
        return

    text_log.delete("1.0", tk.END)

    def worker():
        create_dir(BASE_DIR)
        
        log(f"📁 Thư mục gốc: {os.path.abspath(BASE_DIR)}")
        log(f"{'='*60}\n")

        # Lấy tên truyện từ URL
        manga_name = extract_manga_name(url_input)
        manga_folder = os.path.join(BASE_DIR, manga_name)
        create_dir(manga_folder)
        
        log(f"📚 Tên truyện: {manga_name}")
        log(f"📁 Thư mục lưu: {manga_folder}\n")

        if "/chapter-" in url_input:
            # 1. User dán CHAPTER đơn lẻ
            log("📖 Chế độ: Tải 1 chapter")
            crawl_single_chapter(url_input, manga_folder)
        else:
            # 2. User dán LINK TRUYỆN → scan chapter
            log("📚 Chế độ: Tải nhiều chapter")
            chapters = detect_all_chapters(url_input)

            if not chapters:
                log("❌ Không tìm thấy chapter!")
                return

            # Lấy thông số từ spinbox
            try:
                start_chapter = int(spinbox_start.get())
                max_chapters = int(spinbox_chapters.get())
            except:
                start_chapter = 1
                max_chapters = 10
            
            # Lọc chapter từ chapter bắt đầu
            filtered_chapters = [c for c in chapters if extract_chapter_number(c) >= start_chapter]
            
            # Lấy đúng số lượng cần tải
            chapters_to_download = filtered_chapters[:max_chapters]
            
            # Hiển thị danh sách chapter sẽ tải
            chapter_numbers = [extract_chapter_number(c) for c in chapters_to_download]
            log(f"🔥 Sẽ tải {len(chapters_to_download)} chapter:")
            log(f"📋 Danh sách: chapter-{', chapter-'.join(map(str, chapter_numbers))}")
            log(f"⚡ Tải 3 chapter cùng lúc\n")
            
            # Cảnh báo nếu chapter không liên tục
            expected = list(range(1, max_chapters + 1))
            if chapter_numbers != expected[:len(chapter_numbers)]:
                log(f"⚠️ LƯU Ý: Một số chapter bị thiếu trên website (7, 8, 9...)")
                log(f"   Website chỉ có các chapter: {chapter_numbers}\n")
            
            # Tải nhiều chapter song song (GIỚI HẠN 3)
            max_chapter_workers = 3
            completed_count = [0]  # Dùng list để có thể thay đổi trong closure
            total_to_download = len(chapters_to_download)
            
            with concurrent.futures.ThreadPoolExecutor(max_workers=max_chapter_workers) as executor:
                futures = []
                for chap in chapters_to_download:
                    future = executor.submit(crawl_single_chapter, chap, manga_folder)
                    futures.append(future)
                
                # Chờ tất cả hoàn thành
                for future in concurrent.futures.as_completed(futures):
                    completed_count[0] += 1
                    try:
                        future.result()
                        log(f"✅ Tiến trình: {completed_count[0]}/{total_to_download}")
                    except Exception as e:
                        log(f"❌ Lỗi: {e}")

        log("\n======== 🎉 TẢI HOÀN THÀNH ========")
        log(f"📁 Thư mục: {manga_folder}")

    threading.Thread(target=worker).start()

# ----------------------------------------------------------------

root = tk.Tk()
root.title("Manhwa Downloader - FINAL FIX")
root.geometry("800x650")

frame = ttk.Frame(root, padding=10)
frame.pack(fill="both", expand=True)

# Hiển thị đường dẫn thư mục
label_path = ttk.Label(frame, text=f"📁 Thư mục gốc: {os.path.abspath(BASE_DIR)}", 
                       foreground="blue", font=("Arial", 9, "bold"))
label_path.pack(anchor="w", pady=(0, 10))

label = ttk.Label(frame, text="Dán URL truyện hoặc URL chapter:")
label.pack(anchor="w")

entry_url = ttk.Entry(frame, width=90)
entry_url.pack(pady=5)

# Frame cho chọn chapter
frame_chapters = ttk.Frame(frame)
frame_chapters.pack(anchor="w", pady=5)

label_start = ttk.Label(frame_chapters, text="Từ chapter thứ:")
label_start.pack(side="left")

spinbox_start = ttk.Spinbox(frame_chapters, from_=1, to=500, width=6)
spinbox_start.set(1)  # Mặc định từ chapter 1
spinbox_start.pack(side="left", padx=(5, 15))

label_count = ttk.Label(frame_chapters, text="Số chapter cần tải:")
label_count.pack(side="left")

spinbox_chapters = ttk.Spinbox(frame_chapters, from_=1, to=150, width=6)
spinbox_chapters.set(10)
spinbox_chapters.pack(side="left", padx=5)

# Frame cho 2 nút
btn_frame = ttk.Frame(frame)
btn_frame.pack(pady=10)

btn = ttk.Button(btn_frame, text="🚀 Tải ngay", command=start_download)
btn.pack(side="left", padx=5)

btn_open = ttk.Button(btn_frame, text="📂 Mở thư mục", command=open_folder)
btn_open.pack(side="left", padx=5)

label_log = ttk.Label(frame, text="Log:")
label_log.pack(anchor="w")

text_log = tk.Text(frame, height=25)
text_log.pack(fill="both", expand=True)

root.mainloop()
