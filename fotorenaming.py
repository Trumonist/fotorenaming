"""
FotoRenaming v1.0
Переименование фотографий по дате/времени съёмки из EXIF.
GUI приложение для Windows.

Author: MetaMind Team
"""

import json
import os
import struct
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

SUPPORTED_EXTENSIONS = {
    ".jpg", ".jpeg", ".png", ".heic", ".heif",
    ".raw", ".cr2", ".cr3", ".nef", ".arw", ".dng", ".orf", ".rw2",
    ".tiff", ".tif", ".bmp", ".webp",
}

FORMAT_PRESETS = {
    "yyyy-mm-dd - hh-mm-ss": "%Y-%m-%d - %H-%M-%S",
    "yyyy-mm-dd_hh-mm-ss": "%Y-%m-%d_%H-%M-%S",
    "yyyymmdd_hhmmss": "%Y%m%d_%H%M%S",
    "dd.mm.yyyy hh-mm-ss": "%d.%m.%Y %H-%M-%S",
}

LOG_FILENAME = "_rename_log.json"


def read_exif_datetime(filepath: str) -> datetime | None:
    """Read DateTimeOriginal from EXIF without external dependencies."""
    try:
        with open(filepath, "rb") as f:
            header = f.read(2)
            if header != b"\xff\xd8":  # Not JPEG
                return None

            while True:
                marker = f.read(2)
                if len(marker) < 2:
                    return None
                if marker[0] != 0xFF:
                    return None
                if marker[1] == 0xE1:  # APP1 (EXIF)
                    break
                if marker[1] in (0xDA, 0xD9):  # SOS or EOI — stop
                    return None
                # Skip this segment
                size_bytes = f.read(2)
                if len(size_bytes) < 2:
                    return None
                size = struct.unpack(">H", size_bytes)[0]
                f.seek(size - 2, 1)

            # Read APP1
            size_bytes = f.read(2)
            size = struct.unpack(">H", size_bytes)[0]
            exif_data = f.read(size - 2)

            if exif_data[:6] not in (b"Exif\x00\x00", b"Exif\x00\xff"):
                return None

            tiff_data = exif_data[6:]
            if len(tiff_data) < 8:
                return None

            byte_order = tiff_data[:2]
            if byte_order == b"II":
                endian = "<"
            elif byte_order == b"MM":
                endian = ">"
            else:
                return None

            ifd_offset = struct.unpack(endian + "I", tiff_data[4:8])[0]
            return _find_datetime_in_ifd(tiff_data, ifd_offset, endian, depth=0)

    except (OSError, struct.error):
        return None


def _find_datetime_in_ifd(
    tiff_data: bytes, ifd_offset: int, endian: str, depth: int
) -> datetime | None:
    """Search IFD entries for DateTimeOriginal (tag 0x9003) or DateTime (0x0132)."""
    if depth > 3 or ifd_offset + 2 > len(tiff_data):
        return None

    num_entries = struct.unpack(endian + "H", tiff_data[ifd_offset : ifd_offset + 2])[0]
    datetime_original = None
    exif_ifd_offset = None

    for i in range(num_entries):
        entry_offset = ifd_offset + 2 + i * 12
        if entry_offset + 12 > len(tiff_data):
            break

        tag = struct.unpack(endian + "H", tiff_data[entry_offset : entry_offset + 2])[0]
        value_offset = struct.unpack(
            endian + "I", tiff_data[entry_offset + 8 : entry_offset + 12]
        )[0]

        if tag == 0x8769:  # ExifIFD pointer
            exif_ifd_offset = value_offset

        if tag in (0x9003, 0x0132):  # DateTimeOriginal or DateTime
            count = struct.unpack(
                endian + "I", tiff_data[entry_offset + 4 : entry_offset + 8]
            )[0]
            if count <= 4:
                dt_bytes = tiff_data[entry_offset + 8 : entry_offset + 8 + count]
            else:
                dt_bytes = tiff_data[value_offset : value_offset + count]

            dt_str = dt_bytes.decode("ascii", errors="ignore").strip("\x00 ")
            try:
                parsed = datetime.strptime(dt_str, "%Y:%m:%d %H:%M:%S")
                if tag == 0x9003:
                    return parsed  # DateTimeOriginal is preferred
                datetime_original = parsed
            except ValueError:
                pass

    if exif_ifd_offset is not None:
        result = _find_datetime_in_ifd(tiff_data, exif_ifd_offset, endian, depth + 1)
        if result:
            return result

    return datetime_original


def get_file_datetime(filepath: str) -> tuple[datetime, str]:
    """Get datetime from EXIF or file modification date."""
    dt = read_exif_datetime(filepath)
    if dt:
        return dt, "EXIF"
    mtime = os.path.getmtime(filepath)
    return datetime.fromtimestamp(mtime), "file_modified"


def generate_new_name(
    dt: datetime, ext: str, fmt: str, counts: dict[str, int]
) -> str:
    """Generate new filename with dedup suffix."""
    base = dt.strftime(fmt)
    name = base + ext.lower()
    key = name.lower()

    if key in counts:
        counts[key] += 1
        name = f"{base}_{counts[key]}{ext.lower()}"
    else:
        counts[key] = 0

    return name


def build_rename_plan(
    folder: str, recursive: bool, fmt: str
) -> list[dict]:
    """Build rename plan for all supported files in folder."""
    plan = []
    counts: dict[str, int] = {}

    if recursive:
        file_list = []
        for root, _dirs, files in os.walk(folder):
            for f in sorted(files):
                fp = os.path.join(root, f)
                if os.path.splitext(f)[1].lower() in SUPPORTED_EXTENSIONS:
                    file_list.append(fp)
    else:
        file_list = sorted(
            os.path.join(folder, f)
            for f in os.listdir(folder)
            if os.path.isfile(os.path.join(folder, f))
            and os.path.splitext(f)[1].lower() in SUPPORTED_EXTENSIONS
        )

    for fp in file_list:
        old_name = os.path.basename(fp)
        ext = os.path.splitext(old_name)[1]
        dt, source = get_file_datetime(fp)
        new_name = generate_new_name(dt, ext, fmt, counts)
        rel_dir = os.path.relpath(os.path.dirname(fp), folder)

        plan.append({
            "dir": os.path.dirname(fp),
            "rel_dir": rel_dir if rel_dir != "." else "",
            "old_name": old_name,
            "new_name": new_name,
            "source": source,
            "datetime": dt.isoformat(),
        })

    return plan


def execute_rename(plan: list[dict]) -> dict[str, str]:
    """Execute rename plan and return log for rollback."""
    log = {}
    for item in plan:
        old_path = os.path.join(item["dir"], item["old_name"])
        new_path = os.path.join(item["dir"], item["new_name"])
        if old_path != new_path and os.path.exists(old_path):
            os.rename(old_path, new_path)
            log[new_path] = old_path
    return log


def save_log(folder: str, log: dict[str, str]) -> str:
    """Save rename log to JSON."""
    log_path = os.path.join(folder, LOG_FILENAME)
    with open(log_path, "w", encoding="utf-8") as f:
        json.dump(log, f, ensure_ascii=False, indent=2)
    return log_path


def rollback_from_log(folder: str) -> int:
    """Rollback renames using log file. Returns count of restored files."""
    log_path = os.path.join(folder, LOG_FILENAME)
    if not os.path.exists(log_path):
        return -1

    with open(log_path, encoding="utf-8") as f:
        log = json.load(f)

    count = 0
    for new_path, old_path in log.items():
        if os.path.exists(new_path):
            os.rename(new_path, old_path)
            count += 1

    os.remove(log_path)
    return count


class FotoRenamingApp:
    """Main GUI application."""

    def __init__(self):
        self.root = tk.Tk()
        self.root.title("FotoRenaming v1.0")
        self.root.geometry("900x600")
        self.root.minsize(700, 400)

        self.folder_var = tk.StringVar()
        self.recursive_var = tk.BooleanVar(value=False)
        self.format_var = tk.StringVar(value="yyyy-mm-dd - hh-mm-ss")
        self.custom_format_var = tk.StringVar(value="%Y-%m-%d - %H-%M-%S")
        self.plan: list[dict] = []

        self._build_ui()

    def _build_ui(self):
        # Top frame — folder selection
        top = ttk.Frame(self.root, padding=10)
        top.pack(fill=tk.X)

        ttk.Label(top, text="Папка:").pack(side=tk.LEFT)
        ttk.Entry(top, textvariable=self.folder_var, width=50).pack(
            side=tk.LEFT, fill=tk.X, expand=True, padx=5
        )
        ttk.Button(top, text="Обзор...", command=self._browse).pack(side=tk.LEFT)

        # Options frame
        opts = ttk.Frame(self.root, padding=(10, 0, 10, 5))
        opts.pack(fill=tk.X)

        ttk.Checkbutton(
            opts, text="Включая подпапки", variable=self.recursive_var
        ).pack(side=tk.LEFT)

        ttk.Label(opts, text="  Формат:").pack(side=tk.LEFT)
        format_combo = ttk.Combobox(
            opts,
            textvariable=self.format_var,
            values=list(FORMAT_PRESETS.keys()) + ["Свой формат..."],
            state="readonly",
            width=25,
        )
        format_combo.pack(side=tk.LEFT, padx=5)
        format_combo.bind("<<ComboboxSelected>>", self._on_format_change)

        self.custom_entry = ttk.Entry(
            opts, textvariable=self.custom_format_var, width=25
        )
        # Hidden by default, shown when "Свой формат..." is selected

        ttk.Button(opts, text="Предпросмотр", command=self._preview).pack(
            side=tk.RIGHT
        )

        # Table frame
        table_frame = ttk.Frame(self.root, padding=10)
        table_frame.pack(fill=tk.BOTH, expand=True)

        columns = ("status", "folder", "old_name", "new_name", "source")
        self.tree = ttk.Treeview(
            table_frame, columns=columns, show="headings", selectmode="none"
        )
        self.tree.heading("status", text="")
        self.tree.heading("folder", text="Папка")
        self.tree.heading("old_name", text="Было")
        self.tree.heading("new_name", text="Станет")
        self.tree.heading("source", text="Источник")

        self.tree.column("status", width=30, stretch=False)
        self.tree.column("folder", width=120)
        self.tree.column("old_name", width=250)
        self.tree.column("new_name", width=250)
        self.tree.column("source", width=100)

        scrollbar = ttk.Scrollbar(table_frame, orient=tk.VERTICAL, command=self.tree.yview)
        self.tree.configure(yscrollcommand=scrollbar.set)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

        # Tag for file_modified rows
        self.tree.tag_configure("warn", background="#FFF3CD")

        # Bottom frame — actions
        bottom = ttk.Frame(self.root, padding=10)
        bottom.pack(fill=tk.X)

        self.status_label = ttk.Label(bottom, text="Выберите папку и нажмите Предпросмотр")
        self.status_label.pack(side=tk.LEFT, fill=tk.X, expand=True)

        ttk.Button(bottom, text="Откатить", command=self._rollback).pack(
            side=tk.RIGHT, padx=5
        )
        self.rename_btn = ttk.Button(
            bottom, text="Переименовать", command=self._rename, state=tk.DISABLED
        )
        self.rename_btn.pack(side=tk.RIGHT, padx=5)

    def _browse(self):
        folder = filedialog.askdirectory(title="Выберите папку с фотографиями")
        if folder:
            self.folder_var.set(folder)

    def _on_format_change(self, _event=None):
        if self.format_var.get() == "Свой формат...":
            self.custom_entry.pack(side=tk.LEFT, padx=5)
        else:
            self.custom_entry.pack_forget()

    def _get_format(self) -> str:
        if self.format_var.get() == "Свой формат...":
            return self.custom_format_var.get()
        return FORMAT_PRESETS.get(
            self.format_var.get(), "%Y-%m-%d - %H-%M-%S"
        )

    def _preview(self):
        folder = self.folder_var.get()
        if not folder or not os.path.isdir(folder):
            messagebox.showerror("Ошибка", "Выберите существующую папку")
            return

        fmt = self._get_format()
        self.plan = build_rename_plan(folder, self.recursive_var.get(), fmt)

        # Clear table
        for item in self.tree.get_children():
            self.tree.delete(item)

        if not self.plan:
            self.status_label.config(text="Фотографии не найдены")
            self.rename_btn.config(state=tk.DISABLED)
            return

        for item in self.plan:
            tag = "warn" if item["source"] == "file_modified" else ""
            icon = "⚠" if item["source"] == "file_modified" else "✓"
            self.tree.insert(
                "",
                tk.END,
                values=(icon, item["rel_dir"], item["old_name"], item["new_name"], item["source"]),
                tags=(tag,) if tag else (),
            )

        self.status_label.config(text=f"Найдено {len(self.plan)} файлов. Готово к переименованию.")
        self.rename_btn.config(state=tk.NORMAL)

    def _rename(self):
        if not self.plan:
            return

        folder = self.folder_var.get()
        confirm = messagebox.askyesno(
            "Подтверждение",
            f"Переименовать {len(self.plan)} файлов?\n\nЛог для отката будет сохранён.",
        )
        if not confirm:
            return

        log = execute_rename(self.plan)
        log_path = save_log(folder, log)
        self.rename_btn.config(state=tk.DISABLED)
        self.status_label.config(
            text=f"Переименовано {len(log)} файлов. Лог: {os.path.basename(log_path)}"
        )
        messagebox.showinfo(
            "Готово",
            f"Переименовано: {len(log)} файлов\nЛог отката: {log_path}",
        )

    def _rollback(self):
        folder = self.folder_var.get()
        if not folder or not os.path.isdir(folder):
            messagebox.showerror("Ошибка", "Выберите папку с логом отката")
            return

        count = rollback_from_log(folder)
        if count == -1:
            messagebox.showwarning(
                "Нет лога", f"Файл {LOG_FILENAME} не найден в выбранной папке"
            )
        elif count == 0:
            messagebox.showinfo("Откат", "Нечего откатывать — файлы уже в исходном состоянии")
        else:
            messagebox.showinfo("Откат", f"Восстановлено: {count} файлов")
            self.status_label.config(text=f"Откат: восстановлено {count} файлов")
            # Refresh preview
            self._preview()

    def run(self):
        self.root.mainloop()


if __name__ == "__main__":
    app = FotoRenamingApp()
    app.run()
