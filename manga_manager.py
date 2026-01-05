"""
MANHWA SECRET - QUẢN LÝ TRUYỆN (v2.0 - IMPROVED)
Tool giúp thêm truyện, thêm chapter và cập nhật data.js tự động.
Author: Chill Guy Assistant
"""

import os
import shutil
import json
import re
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from PIL import Image, ImageTk
import threading

# Đường dẫn gốc của project
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CHAPTERS_DIR = os.path.join(BASE_DIR, "chapters")
DATA_JS_PATH = os.path.join(BASE_DIR, "assets", "js", "data.js")


def natural_sort_key(name):
    """
    Hàm sort tự nhiên cho tên chapter.
    Ví dụ: chapter-1a, chapter-1b, chapter-2, chapter-10 sẽ được sort đúng thứ tự.
    """
    # Tách phần số và chữ cái từ tên
    # Pattern: tìm số và phần chữ cái sau số (nếu có)
    match = re.search(r'(\d+)([a-zA-Z]*)$', name)
    if match:
        num = int(match.group(1))  # Phần số
        suffix = match.group(2).lower()  # Phần chữ (a, b, c...)
        # Trả về tuple để sort: (số, suffix)
        # suffix rỗng sẽ đứng trước 'a', 'a' trước 'b', etc.
        return (num, suffix)
    else:
        # Nếu không có số, sort theo alphabet
        return (float('inf'), name.lower())


class MangaManager:
    def __init__(self, root):
        self.root = root
        self.root.title("🔥 MANHWA SECRET - Quản Lý Truyện v2.0")
        self.root.geometry("950x750")
        self.root.configure(bg="#0f0f12")
        self.root.minsize(900, 700)
        
        # Style
        self.setup_styles()
        
        # Load data hiện tại
        self.manga_list = self.load_data_js()
        
        # Batch folders cache
        self.batch_folders = []
        self.errors = []
        
        # Tạo tabs
        self.notebook = ttk.Notebook(root)
        self.notebook.pack(fill='both', expand=True, padx=10, pady=10)
        
        # Tab 1: Thêm truyện mới
        self.tab_new_manga = ttk.Frame(self.notebook)
        self.notebook.add(self.tab_new_manga, text="📚 Thêm Truyện Mới")
        self.create_new_manga_tab()
        
        # Tab 2: Thêm chapter
        self.tab_add_chapter = ttk.Frame(self.notebook)
        self.notebook.add(self.tab_add_chapter, text="📄 Thêm 1 Chapter")
        self.create_add_chapter_tab()
        
        # Tab 3: Thêm NHIỀU chapter cùng lúc
        self.tab_batch_chapter = ttk.Frame(self.notebook)
        self.notebook.add(self.tab_batch_chapter, text="📦 Thêm NHIỀU Chapter")
        self.create_batch_chapter_tab()
        
        # Tab 4: Sửa lỗi tên
        self.tab_fix = ttk.Frame(self.notebook)
        self.notebook.add(self.tab_fix, text="🔧 Sửa Lỗi Tên")
        self.create_fix_tab()
        
        # Tab 5: Quản lý truyện
        self.tab_manage = ttk.Frame(self.notebook)
        self.notebook.add(self.tab_manage, text="📋 Danh Sách")
        self.create_manage_tab()
        
        # Bind tab change event để refresh combo
        self.notebook.bind("<<NotebookTabChanged>>", self.on_tab_changed)

    def setup_styles(self):
        """Cấu hình style cho toàn bộ app"""
        self.style = ttk.Style()
        self.style.theme_use('clam')
        self.style.configure("TNotebook", background="#0f0f12")
        self.style.configure("TNotebook.Tab", background="#1a1a1a", foreground="white", padding=[20, 10])
        self.style.map("TNotebook.Tab", background=[("selected", "#ff0055")])
        self.style.configure("TFrame", background="#0f0f12")
        self.style.configure("TLabel", background="#0f0f12", foreground="white")
        self.style.configure("TButton", background="#ff0055", foreground="white", padding=[15, 8])
        self.style.configure("TEntry", fieldbackground="#1a1a1a", foreground="white")
        self.style.configure("TCombobox", fieldbackground="#1a1a1a", foreground="white", 
                           background="#1a1a1a", arrowcolor="white")
        self.style.map("TCombobox", fieldbackground=[("readonly", "#1a1a1a")])
        # Progress bar style
        self.style.configure("pink.Horizontal.TProgressbar", 
                           troughcolor='#1a1a1a', background='#ff0055')

    def on_tab_changed(self, event):
        """Refresh combos khi đổi tab"""
        self.update_all_combos()

    def load_data_js(self):
        """Đọc file data.js và parse thành list - IMPROVED PARSER"""
        try:
            if not os.path.exists(DATA_JS_PATH):
                self.show_warning_create_data()
                return []
            
            with open(DATA_JS_PATH, 'r', encoding='utf-8') as f:
                content = f.read()
            
            # Tìm phần array trong file
            match = re.search(r'const danhSachTruyen\s*=\s*\[(.*?)\];', content, re.DOTALL)
            if match:
                array_content = match.group(1)
                manga_list = []
                
                # Tìm các object bao gồm cả nested arrays
                # Pattern tìm object {...} có thể chứa arrays [...]
                obj_pattern = r'\{([^{}]*(?:\[[^\]]*\][^{}]*)*)\}'
                objects = re.findall(obj_pattern, array_content)
                
                for obj_content in objects:
                    try:
                        manga = self.parse_js_object(obj_content)
                        if manga:
                            manga_list.append(manga)
                    except Exception as e:
                        print(f"Lỗi parse object: {e}")
                        continue
                
                if manga_list:
                    print(f"✓ Đã load {len(manga_list)} truyện từ data.js")
                else:
                    print("⚠️ Không parse được truyện nào từ data.js")
                return manga_list
            else:
                print("⚠️ Không tìm thấy danhSachTruyen trong data.js")
                
        except FileNotFoundError:
            print(f"⚠️ Không tìm thấy file: {DATA_JS_PATH}")
        except Exception as e:
            print(f"❌ Lỗi đọc data.js: {e}")
        return []
    
    def parse_js_object(self, obj_content):
        """Parse một JS object string thành Python dict"""
        manga = {}
        
        # Tìm các key-value pairs
        # Pattern cho key: value (có thể là string, number, hoặc array)
        
        # Tìm ten
        ten_match = re.search(r'ten\s*:\s*["\'](.+?)["\']', obj_content)
        if ten_match:
            manga['ten'] = ten_match.group(1)
        
        # Tìm folder
        folder_match = re.search(r'folder\s*:\s*["\'](.+?)["\']', obj_content)
        if folder_match:
            manga['folder'] = folder_match.group(1)
        
        # Tìm soChap (number)
        sochap_match = re.search(r'soChap\s*:\s*(\d+)', obj_content)
        if sochap_match:
            manga['soChap'] = int(sochap_match.group(1))
        else:
            manga['soChap'] = 0
        
        # Tìm anhBia
        anhbia_match = re.search(r'anhBia\s*:\s*["\'](.+?)["\']', obj_content)
        if anhbia_match:
            manga['anhBia'] = anhbia_match.group(1)
        else:
            manga['anhBia'] = ""
        
        # Tìm moTa
        mota_match = re.search(r'moTa\s*:\s*["\'](.+?)["\']', obj_content)
        if mota_match:
            manga['moTa'] = mota_match.group(1)
        else:
            manga['moTa'] = ""
        
        # Tìm theLoai (array)
        theloai_match = re.search(r'theLoai\s*:\s*\[(.*?)\]', obj_content)
        if theloai_match:
            array_content = theloai_match.group(1)
            # Parse các phần tử trong array
            items = re.findall(r'["\'](.+?)["\']', array_content)
            manga['theLoai'] = items
        else:
            manga['theLoai'] = []
        
        # Kiểm tra có đủ thông tin cơ bản không
        if manga.get('ten') and manga.get('folder'):
            return manga
        return None

    def show_warning_create_data(self):
        """Hiển thị cảnh báo và tạo file data.js mẫu"""
        if messagebox.askyesno("Không tìm thấy data.js", 
                               f"File data.js không tồn tại.\n\nĐường dẫn: {DATA_JS_PATH}\n\nBạn có muốn tạo file mới không?"):
            os.makedirs(os.path.dirname(DATA_JS_PATH), exist_ok=True)
            self.manga_list = []
            self.save_data_js()
            messagebox.showinfo("Thành công", "Đã tạo file data.js mới!")

    def save_data_js(self):
        """Lưu manga_list vào data.js"""
        try:
            os.makedirs(os.path.dirname(DATA_JS_PATH), exist_ok=True)
            
            content = """/* FILE QUẢN LÝ DANH SÁCH TRUYỆN
   Được tạo tự động bởi Manga Manager v2.0
*/

const danhSachTruyen = [
"""
            for i, manga in enumerate(self.manga_list):
                content += f"""    {{
        ten: "{manga.get('ten', '')}",
        folder: "{manga.get('folder', '')}",
        soChap: {manga.get('soChap', 0)},
        anhBia: "{manga.get('anhBia', '')}",
        moTa: "{manga.get('moTa', '')}",
        theLoai: {json.dumps(manga.get('theLoai', []), ensure_ascii=False)}
    }}"""
                if i < len(self.manga_list) - 1:
                    content += ","
                content += "\n"
            
            content += "];\n"
            
            with open(DATA_JS_PATH, 'w', encoding='utf-8') as f:
                f.write(content)
            
            print(f"✓ Đã lưu {len(self.manga_list)} truyện vào data.js")
            return True
            
        except Exception as e:
            print(f"❌ Lỗi lưu data.js: {e}")
            messagebox.showerror("Lỗi", f"Không thể lưu data.js:\n{e}")
            return False

    def create_label(self, parent, text, row, col=0, sticky='w'):
        label = tk.Label(parent, text=text, bg="#0f0f12", fg="white", font=("Segoe UI", 11))
        label.grid(row=row, column=col, padx=10, pady=8, sticky=sticky)
        return label

    def create_entry(self, parent, row, col=1, width=50):
        entry = tk.Entry(parent, width=width, bg="#1a1a1a", fg="white", 
                        insertbackground="white", font=("Segoe UI", 11), relief="flat")
        entry.grid(row=row, column=col, padx=10, pady=8, sticky='w')
        return entry

    def create_button(self, parent, text, command, row=None, col=None, width=20, bg_color="#ff0055"):
        btn = tk.Button(parent, text=text, command=command, bg=bg_color, fg="white",
                       font=("Segoe UI", 11, "bold"), relief="flat", cursor="hand2",
                       activebackground="#cc0044", width=width)
        if row is not None:
            btn.grid(row=row, column=col, padx=10, pady=10)
        return btn

    def update_all_combos(self):
        """Cập nhật tất cả combo boxes với danh sách truyện mới nhất"""
        manga_names = [f"{m['ten']} ({m['folder']}) - {m['soChap']} chap" for m in self.manga_list]
        
        # Update combo ở Tab 2 (Thêm 1 Chapter)
        if hasattr(self, 'chapter_manga_combo'):
            current_selection = self.chapter_manga_combo.current()
            self.chapter_manga_combo['values'] = manga_names
            if manga_names:
                if current_selection >= 0 and current_selection < len(manga_names):
                    self.chapter_manga_combo.current(current_selection)
                else:
                    self.chapter_manga_combo.current(0)
        
        # Update combo ở Tab 3 (Thêm NHIỀU Chapter)
        if hasattr(self, 'batch_manga_combo'):
            current_selection = self.batch_manga_combo.current()
            self.batch_manga_combo['values'] = manga_names
            if manga_names:
                if current_selection >= 0 and current_selection < len(manga_names):
                    self.batch_manga_combo.current(current_selection)
                else:
                    self.batch_manga_combo.current(0)

    # ==================== TAB 1: THÊM TRUYỆN MỚI ====================
    def create_new_manga_tab(self):
        frame = tk.Frame(self.tab_new_manga, bg="#0f0f12")
        frame.pack(fill='both', expand=True, padx=20, pady=20)
        
        # Title
        title = tk.Label(frame, text="📚 THÊM TRUYỆN MỚI", bg="#0f0f12", fg="#ff0055",
                        font=("Segoe UI", 18, "bold"))
        title.grid(row=0, column=0, columnspan=3, pady=20)
        
        # Form fields
        self.create_label(frame, "Tên truyện:", 1)
        self.new_manga_name = self.create_entry(frame, 1)
        
        self.create_label(frame, "Tên folder (không dấu):", 2)
        self.new_manga_folder = self.create_entry(frame, 2)
        
        self.create_label(frame, "Link ảnh bìa:", 3)
        self.new_manga_cover = self.create_entry(frame, 3)
        
        self.create_label(frame, "Mô tả ngắn:", 4)
        self.new_manga_desc = self.create_entry(frame, 4)
        
        self.create_label(frame, "Thể loại (phân tách bằng dấu phẩy):", 5)
        self.new_manga_tags = self.create_entry(frame, 5)
        
        # Chọn folder ảnh chapter đầu tiên
        self.create_label(frame, "Folder ảnh Chapter 1 (tuỳ chọn):", 6)
        self.new_manga_chapter_path = self.create_entry(frame, 6, width=40)
        browse_btn = self.create_button(frame, "📁 Chọn", self.browse_new_chapter, width=10)
        browse_btn.grid(row=6, column=2, padx=5)
        
        # Submit button
        submit_btn = self.create_button(frame, "✅ THÊM TRUYỆN", self.add_new_manga)
        submit_btn.grid(row=7, column=0, columnspan=3, pady=30)
        
        # Log area
        log_label = tk.Label(frame, text="📋 Log:", bg="#0f0f12", fg="#888", font=("Segoe UI", 10))
        log_label.grid(row=8, column=0, sticky='w', padx=10)
        
        self.new_manga_log = tk.Text(frame, height=8, bg="#1a1a1a", fg="#00ff00", 
                                     font=("Consolas", 10), relief="flat")
        self.new_manga_log.grid(row=9, column=0, columnspan=3, sticky='ew', padx=10)

    def browse_new_chapter(self):
        folder = filedialog.askdirectory(title="Chọn folder chứa ảnh Chapter 1")
        if folder:
            self.new_manga_chapter_path.delete(0, tk.END)
            self.new_manga_chapter_path.insert(0, folder)

    def add_new_manga(self):
        name = self.new_manga_name.get().strip()
        folder = self.new_manga_folder.get().strip()
        cover = self.new_manga_cover.get().strip()
        desc = self.new_manga_desc.get().strip()
        tags = [t.strip() for t in self.new_manga_tags.get().split(',') if t.strip()]
        chapter_path = self.new_manga_chapter_path.get().strip()
        
        if not name or not folder:
            messagebox.showerror("Lỗi", "Vui lòng nhập tên truyện và tên folder!")
            return
        
        # Kiểm tra folder name hợp lệ (không có ký tự đặc biệt)
        if not re.match(r'^[a-zA-Z0-9_-]+$', folder):
            messagebox.showerror("Lỗi", "Tên folder chỉ được chứa chữ cái, số, gạch ngang và gạch dưới!")
            return
        
        # Kiểm tra trùng tên folder
        for m in self.manga_list:
            if m['folder'].lower() == folder.lower():
                messagebox.showerror("Lỗi", f"Folder '{folder}' đã tồn tại cho truyện '{m['ten']}'!")
                return
        
        # Tạo folder truyện
        manga_dir = os.path.join(CHAPTERS_DIR, folder)
        if os.path.exists(manga_dir):
            if not messagebox.askyesno("Cảnh báo", f"Folder '{folder}' đã tồn tại trên ổ đĩa. Tiếp tục?"):
                return
        else:
            os.makedirs(manga_dir)
        
        self.log(self.new_manga_log, f"✓ Tạo folder: {folder}")
        
        # Copy ảnh chapter 1 nếu có
        so_chap = 0
        if chapter_path and os.path.exists(chapter_path):
            chapter_dir = os.path.join(manga_dir, "chapter_01")
            os.makedirs(chapter_dir, exist_ok=True)
            
            images = sorted([f for f in os.listdir(chapter_path) 
                           if f.lower().endswith(('.jpg', '.jpeg', '.png', '.webp'))])
            
            if not images:
                self.log(self.new_manga_log, "⚠️ Không tìm thấy ảnh trong folder đã chọn")
            else:
                for i, img in enumerate(images, 1):
                    src = os.path.join(chapter_path, img)
                    dst = os.path.join(chapter_dir, f"page_{i}.jpg")
                    self.copy_and_convert_image(src, dst)
                
                so_chap = 1
                self.log(self.new_manga_log, f"✓ Đã copy {len(images)} ảnh vào chapter_01")
        
        # Thêm vào manga_list
        new_manga = {
            "ten": name,
            "folder": folder,
            "soChap": so_chap,
            "anhBia": cover or "https://via.placeholder.com/200x300",
            "moTa": desc or "Mô tả...",
            "theLoai": tags or ["Manhwa"]
        }
        self.manga_list.append(new_manga)
        self.save_data_js()
        
        self.log(self.new_manga_log, f"✓ Đã cập nhật data.js")
        self.log(self.new_manga_log, f"🎉 HOÀN THÀNH! Truyện '{name}' đã được thêm.")
        
        # Refresh all
        self.refresh_all()
        
        # Clear form
        self.new_manga_name.delete(0, tk.END)
        self.new_manga_folder.delete(0, tk.END)
        self.new_manga_cover.delete(0, tk.END)
        self.new_manga_desc.delete(0, tk.END)
        self.new_manga_tags.delete(0, tk.END)
        self.new_manga_chapter_path.delete(0, tk.END)
        
        messagebox.showinfo("Thành công", f"Đã thêm truyện '{name}'!")

    def copy_and_convert_image(self, src, dst):
        """Copy và convert ảnh sang JPG nếu cần"""
        ext = os.path.splitext(src)[1].lower()
        try:
            if ext != '.jpg' and ext != '.jpeg':
                im = Image.open(src)
                im = im.convert('RGB')
                im.save(dst, 'JPEG', quality=95)
            else:
                shutil.copy2(src, dst)
            return True
        except Exception as e:
            print(f"⚠️ Lỗi convert ảnh {src}: {e}")
            try:
                shutil.copy2(src, dst)
                return True
            except:
                return False

    # ==================== TAB 2: THÊM CHAPTER ====================
    def create_add_chapter_tab(self):
        frame = tk.Frame(self.tab_add_chapter, bg="#0f0f12")
        frame.pack(fill='both', expand=True, padx=20, pady=20)
        
        # Title
        title = tk.Label(frame, text="📄 THÊM CHAPTER MỚI", bg="#0f0f12", fg="#ff0055",
                        font=("Segoe UI", 18, "bold"))
        title.grid(row=0, column=0, columnspan=3, pady=20)
        
        # Info text
        info_text = tk.Label(frame, text="Chọn truyện và folder ảnh để thêm chapter tiếp theo",
                            bg="#0f0f12", fg="#aaa", font=("Segoe UI", 10))
        info_text.grid(row=1, column=0, columnspan=3, pady=5)
        
        # Chọn truyện
        self.create_label(frame, "Chọn truyện:", 2)
        self.chapter_manga_var = tk.StringVar()
        self.chapter_manga_combo = ttk.Combobox(frame, textvariable=self.chapter_manga_var,
                                                 width=47, state="readonly", font=("Segoe UI", 11))
        self.chapter_manga_combo.grid(row=2, column=1, padx=10, pady=8, sticky='w')
        self.chapter_manga_combo.bind("<<ComboboxSelected>>", self.on_chapter_manga_selected)
        
        # Info label để hiển thị số chapter hiện tại
        self.chapter_info_label = tk.Label(frame, text="", bg="#0f0f12", fg="#00ff88", 
                                           font=("Segoe UI", 11, "bold"))
        self.chapter_info_label.grid(row=2, column=2, padx=5, sticky='w')
        
        # Nút refresh
        refresh_btn = self.create_button(frame, "🔄", self.refresh_all, width=3, bg_color="#333")
        refresh_btn.grid(row=2, column=2, padx=(100, 0), sticky='e')
        
        # Folder ảnh
        self.create_label(frame, "Folder ảnh chapter mới:", 3)
        self.chapter_path = self.create_entry(frame, 3, width=40)
        browse_btn = self.create_button(frame, "📁 Chọn", self.browse_chapter_folder, width=10)
        browse_btn.grid(row=3, column=2, padx=5)
        
        # Submit
        submit_btn = self.create_button(frame, "✅ THÊM CHAPTER", self.add_chapter)
        submit_btn.grid(row=4, column=0, columnspan=3, pady=30)
        
        # Log
        log_label = tk.Label(frame, text="📋 Log:", bg="#0f0f12", fg="#888", font=("Segoe UI", 10))
        log_label.grid(row=5, column=0, sticky='w', padx=10)
        
        self.chapter_log = tk.Text(frame, height=12, bg="#1a1a1a", fg="#00ff00",
                                   font=("Consolas", 10), relief="flat")
        self.chapter_log.grid(row=6, column=0, columnspan=3, sticky='nsew', padx=10)
        
        frame.grid_rowconfigure(6, weight=1)
        
        # Initialize combo
        self.update_all_combos()

    def on_chapter_manga_selected(self, event=None):
        """Cập nhật info khi chọn truyện"""
        idx = self.chapter_manga_combo.current()
        if idx >= 0 and idx < len(self.manga_list):
            manga = self.manga_list[idx]
            next_chap = manga.get('soChap', 0) + 1
            self.chapter_info_label.config(text=f"→ Chapter {next_chap}")

    def browse_chapter_folder(self):
        folder = filedialog.askdirectory(title="Chọn folder chứa ảnh chapter")
        if folder:
            self.chapter_path.delete(0, tk.END)
            self.chapter_path.insert(0, folder)

    def add_chapter(self):
        if not self.chapter_manga_var.get():
            messagebox.showerror("Lỗi", "Vui lòng chọn truyện!\n\nNếu danh sách trống, hãy thêm truyện mới trước.")
            return
        
        chapter_path = self.chapter_path.get().strip()
        if not chapter_path or not os.path.exists(chapter_path):
            messagebox.showerror("Lỗi", "Vui lòng chọn folder ảnh hợp lệ!")
            return
        
        # Tìm manga được chọn
        idx = self.chapter_manga_combo.current()
        if idx < 0 or idx >= len(self.manga_list):
            messagebox.showerror("Lỗi", "Lựa chọn không hợp lệ!")
            return
        
        manga = self.manga_list[idx]
        
        # Tính số chapter mới
        current_chap = manga.get('soChap', 0)
        new_chap_num = current_chap + 1
        new_chap_str = f"chapter_{new_chap_num:02d}"
        
        manga_dir = os.path.join(CHAPTERS_DIR, manga['folder'])
        chapter_dir = os.path.join(manga_dir, new_chap_str)
        
        os.makedirs(chapter_dir, exist_ok=True)
        
        self.log(self.chapter_log, f"📁 Tạo folder: {new_chap_str}")
        
        # Copy và đổi tên ảnh
        images = sorted([f for f in os.listdir(chapter_path)
                        if f.lower().endswith(('.jpg', '.jpeg', '.png', '.webp'))])
        
        if not images:
            messagebox.showerror("Lỗi", "Không tìm thấy ảnh trong folder!")
            return
        
        for i, img in enumerate(images, 1):
            src = os.path.join(chapter_path, img)
            dst = os.path.join(chapter_dir, f"page_{i}.jpg")
            
            if self.copy_and_convert_image(src, dst):
                self.log(self.chapter_log, f"  ✓ {img} → page_{i}.jpg")
        
        # Cập nhật soChap
        self.manga_list[idx]['soChap'] = new_chap_num
        self.save_data_js()
        
        self.log(self.chapter_log, f"✓ Đã cập nhật data.js: soChap = {new_chap_num}")
        self.log(self.chapter_log, f"🎉 HOÀN THÀNH! Đã thêm Chapter {new_chap_num}")
        
        # Refresh và clear
        self.refresh_all()
        self.chapter_path.delete(0, tk.END)
        self.on_chapter_manga_selected()
        
        messagebox.showinfo("Thành công", f"Đã thêm Chapter {new_chap_num} cho '{manga['ten']}'!")

    # ==================== TAB 3: THÊM NHIỀU CHAPTER ====================
    def create_batch_chapter_tab(self):
        frame = tk.Frame(self.tab_batch_chapter, bg="#0f0f12")
        frame.pack(fill='both', expand=True, padx=20, pady=20)
        
        # Title
        title = tk.Label(frame, text="📦 THÊM NHIỀU CHAPTER CÙNG LÚC", bg="#0f0f12", fg="#ff0055",
                        font=("Segoe UI", 18, "bold"))
        title.grid(row=0, column=0, columnspan=3, pady=15)
        
        # Hướng dẫn
        guide = tk.Label(frame, text="Chọn folder CHA chứa nhiều folder chapter con.\nVí dụ: folder 'MyManga' chứa các folder 'chapter_01', 'chapter_02'...",
                        bg="#0f0f12", fg="#aaa", font=("Segoe UI", 10))
        guide.grid(row=1, column=0, columnspan=3, pady=10)
        
        # Chọn truyện - with REFRESH button
        self.create_label(frame, "Chọn truyện:", 2)
        
        combo_frame = tk.Frame(frame, bg="#0f0f12")
        combo_frame.grid(row=2, column=1, padx=10, pady=8, sticky='w')
        
        self.batch_manga_var = tk.StringVar()
        self.batch_manga_combo = ttk.Combobox(combo_frame, textvariable=self.batch_manga_var,
                                               width=42, state="readonly", font=("Segoe UI", 11))
        self.batch_manga_combo.pack(side='left')
        self.batch_manga_combo.bind("<<ComboboxSelected>>", self.on_batch_manga_selected)
        
        # Refresh button bên cạnh combo
        refresh_btn = self.create_button(combo_frame, "🔄", self.refresh_all, width=3, bg_color="#333")
        refresh_btn.pack(side='left', padx=5)
        
        # Info label cho batch
        self.batch_info_label = tk.Label(frame, text="", bg="#0f0f12", fg="#00ff88", 
                                         font=("Segoe UI", 11, "bold"))
        self.batch_info_label.grid(row=2, column=2, padx=5, sticky='w')
        
        # Folder chứa nhiều chapter
        self.create_label(frame, "Folder CHA (chứa các chapter):", 3)
        self.batch_path = self.create_entry(frame, 3, width=40)
        browse_btn = self.create_button(frame, "📁 Chọn", self.browse_batch_folder, width=10)
        browse_btn.grid(row=3, column=2, padx=5)
        
        # Checkbox reset chapter
        self.batch_reset_var = tk.BooleanVar(value=False)
        reset_check = tk.Checkbutton(frame, text="Reset số chapter về 0 (import từ đầu)",
                                     variable=self.batch_reset_var, bg="#0f0f12", fg="white",
                                     selectcolor="#333", activebackground="#0f0f12",
                                     activeforeground="white", font=("Segoe UI", 10))
        reset_check.grid(row=4, column=0, columnspan=3, pady=10)
        
        # Progress bar
        self.batch_progress_var = tk.DoubleVar(value=0)
        self.batch_progress = ttk.Progressbar(frame, style="pink.Horizontal.TProgressbar",
                                              variable=self.batch_progress_var, 
                                              maximum=100, length=400)
        self.batch_progress.grid(row=5, column=0, columnspan=3, pady=10)
        
        self.batch_progress_label = tk.Label(frame, text="", bg="#0f0f12", fg="#aaa", 
                                             font=("Segoe UI", 10))
        self.batch_progress_label.grid(row=6, column=0, columnspan=3)
        
        # Buttons
        btn_frame = tk.Frame(frame, bg="#0f0f12")
        btn_frame.grid(row=7, column=0, columnspan=3, pady=15)
        
        scan_btn = self.create_button(btn_frame, "🔍 QUÉT FOLDER", self.scan_batch_chapters)
        scan_btn.pack(side='left', padx=10)
        
        import_btn = self.create_button(btn_frame, "✅ IMPORT TẤT CẢ", self.import_batch_chapters)
        import_btn.pack(side='left', padx=10)
        
        # Log
        log_label = tk.Label(frame, text="📋 Log:", bg="#0f0f12", fg="#888", font=("Segoe UI", 10))
        log_label.grid(row=8, column=0, sticky='w', padx=10)
        
        self.batch_log = tk.Text(frame, height=10, bg="#1a1a1a", fg="#00ff00",
                                 font=("Consolas", 10), relief="flat")
        self.batch_log.grid(row=9, column=0, columnspan=3, sticky='nsew', padx=10, pady=5)
        
        frame.grid_rowconfigure(9, weight=1)
        
        # Initialize combo
        self.update_all_combos()

    def on_batch_manga_selected(self, event=None):
        """Cập nhật info khi chọn truyện"""
        idx = self.batch_manga_combo.current()
        if idx >= 0 and idx < len(self.manga_list):
            manga = self.manga_list[idx]
            current_chap = manga.get('soChap', 0)
            self.batch_info_label.config(text=f"Hiện có: {current_chap} chap")

    def browse_batch_folder(self):
        folder = filedialog.askdirectory(title="Chọn folder CHA chứa các folder chapter")
        if folder:
            self.batch_path.delete(0, tk.END)
            self.batch_path.insert(0, folder)

    def scan_batch_chapters(self):
        """Quét folder để tìm các subfolder chapter"""
        self.batch_log.delete(1.0, tk.END)
        self.batch_progress_var.set(0)
        self.batch_progress_label.config(text="")
        
        batch_path = self.batch_path.get().strip()
        if not batch_path or not os.path.exists(batch_path):
            messagebox.showerror("Lỗi", "Vui lòng chọn folder hợp lệ!")
            return
        
        self.log(self.batch_log, f"🔍 Đang quét: {batch_path}")
        self.log(self.batch_log, "-" * 50)
        
        # Tìm tất cả subfolder và sort theo thứ tự số học đúng
        self.batch_folders = []
        # Sử dụng natural_sort_key để sort chapter-1, chapter-1a, chapter-1b, chapter-2, ... chapter-10 đúng thứ tự
        sorted_items = sorted(os.listdir(batch_path), key=natural_sort_key)
        for item in sorted_items:
            item_path = os.path.join(batch_path, item)
            if os.path.isdir(item_path):
                # Đếm ảnh trong folder
                images = [f for f in os.listdir(item_path) 
                         if f.lower().endswith(('.jpg', '.jpeg', '.png', '.webp'))]
                if images:
                    self.batch_folders.append({
                        'name': item,
                        'path': item_path,
                        'image_count': len(images)
                    })
                    self.log(self.batch_log, f"📁 {item} → {len(images)} ảnh")
        
        if not self.batch_folders:
            self.log(self.batch_log, "❌ Không tìm thấy folder chapter nào chứa ảnh!")
        else:
            self.log(self.batch_log, "-" * 50)
            self.log(self.batch_log, f"✅ Tìm thấy {len(self.batch_folders)} chapter để import")
            self.log(self.batch_log, "\n💡 Nhấn 'IMPORT TẤT CẢ' để bắt đầu!")

    def import_batch_chapters(self):
        """Import tất cả chapters đã quét"""
        if not self.batch_folders:
            messagebox.showerror("Lỗi", "Vui lòng quét folder trước!")
            return
        
        if not self.batch_manga_var.get():
            messagebox.showerror("Lỗi", "Vui lòng chọn truyện!\n\nNếu danh sách trống, hãy thêm truyện mới trước.")
            return
        
        # Xác nhận
        count = len(self.batch_folders)
        idx = self.batch_manga_combo.current()
        if idx < 0 or idx >= len(self.manga_list):
            messagebox.showerror("Lỗi", "Lựa chọn không hợp lệ!")
            return
        
        manga = self.manga_list[idx]
        
        if not messagebox.askyesno("Xác nhận", 
                                    f"Import {count} chapter vào truyện:\n'{manga['ten']}'\n\nQuá trình có thể mất vài phút."):
            return
        
        # Disable buttons during import
        self.batch_progress_var.set(0)
        
        manga_dir = os.path.join(CHAPTERS_DIR, manga['folder'])
        os.makedirs(manga_dir, exist_ok=True)
        
        # Reset chapter count nếu cần
        if self.batch_reset_var.get():
            current_chap = 0
            self.log(self.batch_log, "\n🔄 Reset số chapter về 0")
        else:
            current_chap = manga.get('soChap', 0)
        
        self.log(self.batch_log, f"\n🚀 Bắt đầu import {count} chapter...")
        self.log(self.batch_log, "=" * 50)
        
        imported = 0
        for i, folder_info in enumerate(self.batch_folders):
            current_chap += 1
            new_chap_str = f"chapter_{current_chap:02d}"
            chapter_dir = os.path.join(manga_dir, new_chap_str)
            os.makedirs(chapter_dir, exist_ok=True)
            
            self.log(self.batch_log, f"\n📦 {folder_info['name']} → {new_chap_str}")
            
            # Copy ảnh
            src_path = folder_info['path']
            images = sorted([f for f in os.listdir(src_path)
                            if f.lower().endswith(('.jpg', '.jpeg', '.png', '.webp'))])
            
            for j, img in enumerate(images, 1):
                src = os.path.join(src_path, img)
                dst = os.path.join(chapter_dir, f"page_{j}.jpg")
                self.copy_and_convert_image(src, dst)
            
            self.log(self.batch_log, f"   ✓ Đã copy {len(images)} ảnh")
            imported += 1
            
            # Update progress
            progress = ((i + 1) / count) * 100
            self.batch_progress_var.set(progress)
            self.batch_progress_label.config(text=f"Đang xử lý: {i+1}/{count} ({progress:.0f}%)")
            self.root.update()
        
        # Cập nhật data.js
        self.manga_list[idx]['soChap'] = current_chap
        self.save_data_js()
        
        self.log(self.batch_log, "\n" + "=" * 50)
        self.log(self.batch_log, f"🎉 HOÀN THÀNH! Đã import {imported} chapter")
        self.log(self.batch_log, f"📊 Tổng số chapter hiện tại: {current_chap}")
        
        self.batch_progress_label.config(text=f"✅ Hoàn thành! Đã import {imported} chapter")
        
        # Clear batch folders
        self.batch_folders = []
        
        # Refresh
        self.refresh_all()
        self.on_batch_manga_selected()
        
        messagebox.showinfo("Hoàn thành", f"Đã import {imported} chapter cho '{manga['ten']}'!\nTổng: {current_chap} chapters")

    # ==================== TAB 4: SỬA LỖI TÊN ====================
    def create_fix_tab(self):
        frame = tk.Frame(self.tab_fix, bg="#0f0f12")
        frame.pack(fill='both', expand=True, padx=20, pady=20)
        
        # Title
        title = tk.Label(frame, text="🔧 SỬA LỖI TÊN CHAPTER", bg="#0f0f12", fg="#ff0055",
                        font=("Segoe UI", 18, "bold"))
        title.pack(pady=20)
        
        desc = tk.Label(frame, text="Quét và sửa các folder chapter bị đặt tên sai\n(ví dụ: 'chatpter_' → 'chapter_')",
                       bg="#0f0f12", fg="#aaa", font=("Segoe UI", 11))
        desc.pack(pady=10)
        
        # Buttons
        btn_frame = tk.Frame(frame, bg="#0f0f12")
        btn_frame.pack(pady=20)
        
        scan_btn = self.create_button(btn_frame, "🔍 QUÉT LỖI", self.scan_errors)
        scan_btn.pack(side='left', padx=10)
        
        fix_btn = self.create_button(btn_frame, "🔧 SỬA TẤT CẢ", self.fix_all_errors)
        fix_btn.pack(side='left', padx=10)
        
        # Log
        log_label = tk.Label(frame, text="📋 Log:", bg="#0f0f12", fg="#888", font=("Segoe UI", 10))
        log_label.pack(anchor='w', padx=10)
        
        self.fix_log = tk.Text(frame, height=15, bg="#1a1a1a", fg="#00ff00",
                               font=("Consolas", 10), relief="flat")
        self.fix_log.pack(fill='both', expand=True, padx=10, pady=10)

    def scan_errors(self):
        self.fix_log.delete(1.0, tk.END)
        self.log(self.fix_log, "🔍 Đang quét lỗi tên chapter...")
        
        if not os.path.exists(CHAPTERS_DIR):
            self.log(self.fix_log, f"❌ Không tìm thấy folder chapters: {CHAPTERS_DIR}")
            return
        
        self.errors = []
        
        for manga_folder in os.listdir(CHAPTERS_DIR):
            manga_path = os.path.join(CHAPTERS_DIR, manga_folder)
            if not os.path.isdir(manga_path):
                continue
            
            for chapter in os.listdir(manga_path):
                chapter_path = os.path.join(manga_path, chapter)
                if not os.path.isdir(chapter_path):
                    continue
                
                # Kiểm tra tên sai
                if chapter.startswith('chatpter_') or chapter.startswith('chaper_') or chapter.startswith('chpater_'):
                    correct_name = (chapter
                                   .replace('chatpter_', 'chapter_')
                                   .replace('chaper_', 'chapter_')
                                   .replace('chpater_', 'chapter_'))
                    self.errors.append({
                        'manga': manga_folder,
                        'old': chapter,
                        'new': correct_name,
                        'path': chapter_path
                    })
                    self.log(self.fix_log, f"⚠️ {manga_folder}/{chapter} → {correct_name}")
        
        if not self.errors:
            self.log(self.fix_log, "✅ Không tìm thấy lỗi nào!")
        else:
            self.log(self.fix_log, f"\n📊 Tổng cộng: {len(self.errors)} lỗi cần sửa")

    def fix_all_errors(self):
        if not self.errors:
            messagebox.showinfo("Thông báo", "Vui lòng quét lỗi trước!")
            return
        
        if not messagebox.askyesno("Xác nhận", f"Sửa {len(self.errors)} lỗi tên chapter?"):
            return
        
        fixed = 0
        for error in self.errors:
            old_path = error['path']
            new_path = os.path.join(os.path.dirname(old_path), error['new'])
            
            try:
                os.rename(old_path, new_path)
                self.log(self.fix_log, f"✓ Đã sửa: {error['old']} → {error['new']}")
                fixed += 1
            except Exception as e:
                self.log(self.fix_log, f"❌ Lỗi: {error['old']} - {e}")
        
        self.log(self.fix_log, f"\n🎉 Đã sửa {fixed}/{len(self.errors)} lỗi!")
        self.errors = []
        messagebox.showinfo("Hoàn thành", f"Đã sửa {fixed} lỗi!")

    # ==================== TAB 5: QUẢN LÝ TRUYỆN ====================
    def create_manage_tab(self):
        frame = tk.Frame(self.tab_manage, bg="#0f0f12")
        frame.pack(fill='both', expand=True, padx=20, pady=20)
        
        # Title
        title = tk.Label(frame, text="📋 DANH SÁCH TRUYỆN", bg="#0f0f12", fg="#ff0055",
                        font=("Segoe UI", 18, "bold"))
        title.pack(pady=20)
        
        # Buttons frame
        btn_frame = tk.Frame(frame, bg="#0f0f12")
        btn_frame.pack(pady=10)
        
        refresh_btn = self.create_button(btn_frame, "🔄 LÀM MỚI", self.refresh_all)
        refresh_btn.pack(side='left', padx=5)
        
        # Stats label
        self.stats_label = tk.Label(frame, text="", bg="#0f0f12", fg="#888", font=("Segoe UI", 10))
        self.stats_label.pack(pady=5)
        
        # Listbox with scrollbar
        list_frame = tk.Frame(frame, bg="#0f0f12")
        list_frame.pack(fill='both', expand=True, padx=10, pady=10)
        
        scrollbar = tk.Scrollbar(list_frame)
        scrollbar.pack(side='right', fill='y')
        
        self.manga_listbox = tk.Listbox(list_frame, bg="#1a1a1a", fg="white", 
                                        font=("Segoe UI", 11), height=15,
                                        selectbackground="#ff0055", relief="flat",
                                        yscrollcommand=scrollbar.set)
        self.manga_listbox.pack(fill='both', expand=True)
        scrollbar.config(command=self.manga_listbox.yview)
        
        self.refresh_manga_list()

    def refresh_all(self):
        """Refresh toàn bộ data và UI"""
        self.manga_list = self.load_data_js()
        self.refresh_manga_list()
        self.update_all_combos()
        
        # Update info labels
        if hasattr(self, 'chapter_info_label'):
            self.on_chapter_manga_selected()
        if hasattr(self, 'batch_info_label'):
            self.on_batch_manga_selected()

    def refresh_manga_list(self):
        if not hasattr(self, 'manga_listbox'):
            return
            
        self.manga_listbox.delete(0, tk.END)
        
        total_chapters = 0
        for manga in self.manga_list:
            chap_count = manga.get('soChap', 0)
            total_chapters += chap_count
            text = f"📖 {manga['ten']} | Folder: {manga['folder']} | Chapters: {chap_count}"
            self.manga_listbox.insert(tk.END, text)
        
        # Update stats
        if hasattr(self, 'stats_label'):
            self.stats_label.config(text=f"Tổng: {len(self.manga_list)} truyện | {total_chapters} chapters")
        
        self.update_all_combos()

    def log(self, widget, text):
        widget.insert(tk.END, text + "\n")
        widget.see(tk.END)
        widget.update()


def main():
    root = tk.Tk()
    app = MangaManager(root)
    root.mainloop()


if __name__ == "__main__":
    main()
