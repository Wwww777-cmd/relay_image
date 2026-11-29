import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from config import MODES, load, save


def main():
    root = tk.Tk()
    root.title("中转生图 · 设置")
    root.minsize(565, 430)
    try:
        cfg = load()
    except Exception:
        messagebox.showerror("设置读取失败", "无法解密已保存的设置，请使用原 Windows 用户打开。", parent=root)
        root.destroy()
        return
    fields = {key: tk.StringVar(root, value=value) for key, value in cfg.items()}
    book = ttk.Notebook(root)
    book.pack(fill="both", expand=True, padx=16, pady=14)
    basic, advanced = (ttk.Frame(book, padding=14) for _ in range(2))
    for frame, name in ((basic, "连接"), (advanced, "高级设置")):
        book.add(frame, text=name)
        frame.columnconfigure(1, weight=1)

    def field(frame, row, label, key, **options):
        ttk.Label(frame, text=label).grid(row=row, column=0, sticky="w", padx=(0, 12), pady=7)
        entry = ttk.Entry(frame, textvariable=fields[key], **options)
        entry.grid(row=row, column=1, sticky="ew", pady=7)
        return entry

    ttk.Label(basic, text="接口格式").grid(row=0, column=0, sticky="w")
    modes = ttk.Combobox(basic, values=MODES, textvariable=fields["mode"], state="readonly")
    modes.grid(row=0, column=1, sticky="ew", pady=7)
    field(basic, 1, "API 端点", "endpoint")
    key_entry = field(basic, 2, "API Key", "key", show="●")
    visible = tk.BooleanVar()
    ttk.Checkbutton(basic, text="显示", variable=visible,
                    command=lambda: key_entry.configure(show="" if visible.get() else "●")
                    ).grid(row=2, column=2, padx=(6, 0))
    field(basic, 3, "模型名称", "model")
    field(basic, 4, "图片目录", "output")

    def browse():
        path = filedialog.askdirectory(parent=root, title="选择图片目录")
        if path:
            fields["output"].set(path)

    ttk.Button(basic, text="浏览…", command=browse).grid(row=4, column=2, padx=(6, 0))
    field(advanced, 0, "鉴权请求头", "header")
    field(advanced, 1, "鉴权前缀", "prefix")
    field(advanced, 2, "自定义结果路径", "result_path")
    field(advanced, 3, "图片编辑端点（选填）", "edit_endpoint")
    ttk.Label(advanced, text="留空时按接口格式自动推导编辑路径。自定义 JSON 编辑也使用此端点。").grid(row=4, column=0, columnspan=2, sticky="w", pady=(2, 6))
    ttk.Label(advanced, text="自定义请求 JSON").grid(row=5, column=0, sticky="nw", pady=7)
    template = tk.Text(advanced, width=42, height=7, wrap="word", font="TkFixedFont")
    template.grid(row=5, column=1, sticky="nsew", pady=7)
    advanced.rowconfigure(5, weight=1)
    template.insert("1.0", cfg["template"])

    def select_mode(event):
        gemini = fields["mode"].get() == MODES[2]
        fields["header"].set("x-goog-api-key" if gemini else "Authorization")
        fields["prefix"].set("" if gemini else "Bearer")

    modes.bind("<<ComboboxSelected>>", select_mode)

    def submit():
        values = {k: v.get().strip() for k, v in fields.items()}
        values["template"] = template.get("1.0", "end-1c").strip()
        try:
            save(values)
        except (ValueError, OSError) as exc:
            messagebox.showerror("无法保存", str(exc), parent=root)
            return
        messagebox.showinfo("中转生图", "设置已保存，下次生图时生效。", parent=root)
        root.destroy()

    buttons = ttk.Frame(root)
    buttons.pack(fill="x", padx=16, pady=(0, 14))
    ttk.Button(buttons, text="保存设置", command=submit).pack(side="right")
    ttk.Button(buttons, text="取消", command=root.destroy).pack(side="right", padx=8)
    root.mainloop()


if __name__ == "__main__":
    main()
