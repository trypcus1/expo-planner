import uuid
import tkinter as tk
from tkinter import ttk, messagebox

from client_c import api_client as api

BG = "#ffffff"
HEADER_BG = "#1e293b"
ACCENT = "#2563eb"
TEXT_MUTED = "#475569"


def new_cmd() -> str:
    return f"cmd-c-{uuid.uuid4().hex[:12]}"


def apply_theme(root: tk.Tk):
    root.configure(bg=BG)
    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except tk.TclError:
        pass
    style.configure(".", font=("Segoe UI", 9), background=BG, foreground="#0f172a")
    style.configure("TFrame", background=BG)
    style.configure("Card.TLabelframe", background=BG, relief="solid", borderwidth=1, bordercolor="#cbd5e1")
    style.configure("Card.TLabelframe.Label", background=BG, foreground="#1e293b", font=("Segoe UI", 10, "bold"))
    style.configure("TLabel", background=BG, foreground="#0f172a")
    style.configure("Muted.TLabel", background=BG, foreground=TEXT_MUTED)
    style.configure("TButton", padding=(10, 5), font=("Segoe UI", 9), background="#e2e8f0", foreground="#0f172a")
    style.map("TButton", background=[("active", "#cbd5e1")])
    style.configure("Accent.TButton", padding=(12, 6), font=("Segoe UI", 9, "bold"), background=ACCENT, foreground="#ffffff")
    style.map("Accent.TButton", background=[("active", "#1d4ed8")])
    style.configure("Danger.TButton", padding=(12, 6), font=("Segoe UI", 9, "bold"), background="#dc2626", foreground="#ffffff")
    style.map("Danger.TButton", background=[("active", "#b91c1c")])
    style.configure("TNotebook", background=BG, borderwidth=0)
    style.configure("TNotebook.Tab", padding=(12, 6), font=("Segoe UI", 9, "bold"), background="#e2e8f0", foreground="#334155")
    style.map("TNotebook.Tab", background=[("selected", BG)], foreground=[("selected", ACCENT)])
    style.configure(
        "Treeview",
        rowheight=28,
        font=("Segoe UI", 9),
        background="#ffffff",
        fieldbackground="#ffffff",
        foreground="#0f172a",
        bordercolor="#cbd5e1",
    )
    style.configure(
        "Treeview.Heading",
        font=("Segoe UI", 9, "bold"),
        background="#e2e8f0",
        foreground="#1e293b",
        padding=(6, 5),
    )
    style.map("Treeview", background=[("selected", "#dbeafe")], foreground=[("selected", "#1e3a8a")])


def style_text(widget: tk.Text):
    widget.configure(
        font=("Segoe UI", 9),
        bg="#f8fafc",
        fg="#0f172a",
        relief="flat",
        bd=1,
        highlightthickness=1,
        highlightbackground="#cbd5e1",
        padx=8,
        pady=6,
        wrap="word",
    )


def make_striped_tree(parent, columns, height=10):
    frame = ttk.Frame(parent)
    tree = ttk.Treeview(frame, columns=[c[0] for c in columns], show="headings", height=height)
    for col, title, width in columns:
        tree.heading(col, text=title)
        tree.column(col, width=width, anchor="w")
    vsb = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
    tree.configure(yscrollcommand=vsb.set)
    tree.pack(side="left", fill="both", expand=True)
    vsb.pack(side="right", fill="y")
    tree.tag_configure("even", background="#ffffff")
    tree.tag_configure("odd", background="#f8fafc")
    return frame, tree


class AppC(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("C — Бюро монтажа (Вариант 03)")
        self.geometry("1240x800")
        self.minsize(1024, 680)
        apply_theme(self)

        self.orders = []
        self._orders_by_iid = {}
        self.current_order = None
        self.current_plan = None
        self.cell_widgets = {}
        self._c2_cells_by_key = {}
        self._c4_summary_by_zone = {}
        self._c4_snapshot_id = ""

        header = tk.Frame(self, bg=HEADER_BG, height=54)
        header.pack(fill="x")
        header.pack_propagate(False)
        tk.Label(header, text="Бюро монтажа (C)", bg=HEADER_BG, fg="#ffffff", font=("Segoe UI", 12, "bold")).pack(
            side="left", padx=14
        )
        self.top_var = tk.StringVar(value="Профиль: Монтажник | Наряд не выбран")
        tk.Label(header, textvariable=self.top_var, bg=HEADER_BG, fg="#cbd5e1", font=("Segoe UI", 9)).pack(
            side="right", padx=14
        )

        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill="both", expand=True, padx=10, pady=10)

        self.tab_c1 = ttk.Frame(self.notebook)
        self.tab_c2 = ttk.Frame(self.notebook)
        self.tab_c3 = ttk.Frame(self.notebook)
        self.tab_c4 = ttk.Frame(self.notebook)

        self.notebook.add(self.tab_c1, text="C1 План обхода")
        self.notebook.add(self.tab_c2, text="C2 Наряд на сборку")
        self.notebook.add(self.tab_c3, text="C3 Замечания")
        self.notebook.add(self.tab_c4, text="C4 Сданные зоны")

        self._build_c1()
        self._build_c2()
        self._build_c3()
        self._build_c4()

        self.after(200, self.load_orders)

    # ---------- C1 ----------
    def _build_c1(self):
        f = self.tab_c1
        top = ttk.LabelFrame(f, text="Выбор наряда и загрузка плана обхода", style="Card.TLabelframe", padding=10)
        top.pack(fill="x", padx=4, pady=(4, 8))

        ttk.Label(top, text="Наряд:").pack(side="left", padx=4)
        self.c1_order_combo = ttk.Combobox(top, state="readonly", width=78)
        self.c1_order_combo.pack(side="left", padx=4)
        self.c1_order_combo.bind("<<ComboboxSelected>>", lambda e: self.c1_load_plan())
        ttk.Button(top, text="Обновить наряды", command=self.load_orders).pack(side="left", padx=6)
        ttk.Button(top, text="Загрузить план", style="Accent.TButton", command=self.c1_load_plan).pack(side="left", padx=6)

        self.c1_context_var = tk.StringVar(value="Выберите наряд и нажмите «Загрузить план»")
        ttk.Label(f, textvariable=self.c1_context_var, style="Muted.TLabel", padding=(6, 4)).pack(anchor="w")

        legend = ttk.Frame(f, padding=(6, 2))
        legend.pack(fill="x")
        ttk.Label(legend, text="Легенда:", font=("Segoe UI", 9, "bold")).pack(side="left", padx=(0, 6))
        self._legend_pill(legend, "#f0fdf4", "#166534", "Занято, питание в норме")
        self._legend_pill(legend, "#fef3c7", "#92400e", "Ожидает проверки")
        self._legend_pill(legend, "#dcfce7", "#166534", "Монтаж подтверждён")
        self._legend_pill(legend, "#fee2e2", "#991b1b", "Без питания / возврат / закрыто")
        self._legend_pill(legend, "#f1f5f9", "#475569", "Свободно")

        self.c1_grid_frame = ttk.LabelFrame(
            f, text="Схема зала: номер в маршруте (#), наличие питания (⚡) и статус", style="Card.TLabelframe", padding=8
        )
        self.c1_grid_frame.pack(fill="x", padx=4, pady=4)

        text_card = ttk.LabelFrame(f, text="Текстовое представление маршрута и доступность", style="Card.TLabelframe", padding=6)
        text_card.pack(fill="both", expand=True, padx=4, pady=4)
        self.c1_route_text = tk.Text(text_card, height=9)
        style_text(self.c1_route_text)
        self.c1_route_text.pack(fill="both", expand=True)

    def _legend_pill(self, parent, bg, fg, text):
        lbl = tk.Label(parent, text=text, bg=bg, fg=fg, font=("Segoe UI", 8), padx=6, pady=2, relief="solid", bd=1)
        lbl.pack(side="left", padx=3)

    def load_orders(self):
        try:
            data = api.list_orders()
            self.orders = data["orders"]
            self._orders_by_iid = {}
            vals = []
            for o in self.orders:
                iid = str(o["id"])
                self._orders_by_iid[iid] = o
                key = (
                    f"Наряд id={o['id']} | зона {o['zone_code']} | сетка id={o['grid_revision_id']} "
                    f"(ред.{o['revision_no']}, {o['orientation']}, {o['rows_count']}×{o['cols_count']}) | "
                    f"{o['status']} | занято {o['occupied_count']}, подтв. {o['confirmed_count']}, без питания {o['no_power_count']}"
                )
                vals.append(key)
            self.c1_order_combo["values"] = vals
            if vals and self.c1_order_combo.current() < 0:
                self.c1_order_combo.current(0)
                self.c1_load_plan()
        except api.ApiError as e:
            messagebox.showerror("C1", str(e))

    def c1_load_plan(self):
        idx = self.c1_order_combo.current()
        if idx < 0 or not self.orders:
            return
        o = self.orders[idx]
        self.current_order = o
        try:
            plan = api.get_order_plan(o["id"])
            self.current_plan = plan
            od = plan["order"]
            edit_text = "открыт для правок" if plan["editable"] else "ЗАКРЫТ для правок (устаревшее основание)"
            self.c1_context_var.set(
                f"Зона {od['zone_code']} | наряд id={od['id']} | основание сетки id={plan['basis_version']} | "
                f"статус наряда: {od['status']} ({edit_text})"
            )
            self.top_var.set(f"Профиль: Монтажник | Зона {od['zone_code']} | Наряд {od['id']} ({od['status']})")
            self.render_c1_grid(plan)
            self.c1_route_text.delete("1.0", "end")
            closed_list = [c["address"] for c in plan["cells"] if c["is_closed_position"]]
            self.c1_route_text.insert(
                "1.0",
                f"Маршрут обхода (чередование направления по рядам):\n{plan['route_text']}\n\n"
                f"Точка питания в V1: колонка {plan['power_point_col']} в каждом ряду.\n"
                f"Закрытые позиции (нет питания или возврат): {', '.join(closed_list) or 'нет'}\n"
                f"Правки: {'разрешены' if plan['editable'] else 'ЗАБЛОКИРОВАНЫ (наряд закрыт)'}",
            )
            self.refresh_addresses_for_selected_order()
            self.refresh_c3_overlay()
        except api.ApiError as e:
            messagebox.showerror("C1", str(e))

    def render_c1_grid(self, plan):
        for w in self.c1_grid_frame.winfo_children():
            w.destroy()
        self.cell_widgets = {}
        od = plan["order"]
        rows = od["rows_count"]
        cols = od["cols_count"]
        cells = {(c["row"], c["col"]): c for c in plan["cells"]}
        for r in range(1, rows + 1):
            for c in range(1, cols + 1):
                cell = cells.get((r, c))
                if not cell:
                    continue
                addr = cell["address"]
                bg = "#f1f5f9"
                fg = "#475569"
                border = "#cbd5e1"
                if cell["status"] == "occupied":
                    route = cell.get("route_index")
                    ex = cell.get("exhibitor_code") or ""
                    pwr = "⚡" if cell.get("has_power") else "нет⚡"
                    parts = [f"#{route}  Адрес {addr}", f"{ex} ({pwr})"]
                    if cell.get("result_decision"):
                        parts.append(f"решение: {cell['result_decision']}")
                    if cell.get("is_closed_position"):
                        parts.append("ЗАКРЫТО / НЕТ ПИТАНИЯ")
                    text = "\n".join(parts)
                    if cell.get("is_closed_position") or cell.get("result_decision") == "no_power":
                        bg, fg, border = "#fee2e2", "#991b1b", "#fca5a5"
                    elif cell.get("result_decision") == "confirmed":
                        bg, fg, border = "#dcfce7", "#166534", "#86efac"
                    elif cell.get("has_power") and cell.get("needs_power"):
                        bg, fg, border = "#f0fdf4", "#166534", "#86efac"
                    else:
                        bg, fg, border = "#fef3c7", "#92400e", "#fcd34d"
                else:
                    text = f"Адрес {addr}\nсвободно"
                lbl = tk.Label(
                    self.c1_grid_frame,
                    text=text,
                    width=22,
                    height=4,
                    relief="solid",
                    bd=1,
                    bg=bg,
                    fg=fg,
                    font=("Segoe UI", 8, "bold"),
                    justify="center",
                )
                lbl.grid(row=r, column=c, padx=5, pady=5, sticky="nsew")
                self.cell_widgets[(r, c)] = lbl
        for c in range(1, cols + 1):
            self.c1_grid_frame.grid_columnconfigure(c, weight=1)

    # ---------- C2 ----------
    def _build_c2(self):
        f = self.tab_c2
        top = ttk.LabelFrame(f, text="Подтверждение монтажа по адресу (проверка площади и питания)", style="Card.TLabelframe", padding=10)
        top.pack(fill="x", padx=4, pady=(4, 8))

        ttk.Label(top, text="Занятый адрес:").grid(row=0, column=0, sticky="w", padx=4, pady=4)
        self.c2_address_combo = ttk.Combobox(top, state="readonly", width=64)
        self.c2_address_combo.grid(row=0, column=1, columnspan=2, sticky="w", padx=4)

        ttk.Label(top, text="Комментарий:").grid(row=1, column=0, sticky="w", padx=4, pady=4)
        self.c2_comment_var = tk.StringVar(value="Площадь и питание проверены")
        ttk.Entry(top, textvariable=self.c2_comment_var, width=56).grid(row=1, column=1, columnspan=2, sticky="w", padx=4)

        bar = ttk.Frame(top)
        bar.grid(row=2, column=0, columnspan=3, sticky="w", padx=4, pady=8)
        ttk.Button(bar, text="Подтвердить монтаж", style="Accent.TButton", command=self.c2_confirm).pack(side="left", padx=(0, 8))
        ttk.Button(bar, text="Перейти в C3: вернуть без питания", command=self.c2_to_c3).pack(side="left")

        self.c2_info_var = tk.StringVar(value="Выберите адрес")
        ttk.Label(f, textvariable=self.c2_info_var, style="Muted.TLabel", padding=(6, 4)).pack(anchor="w")

        res_card = ttk.LabelFrame(f, text="Результат операции", style="Card.TLabelframe", padding=6)
        res_card.pack(fill="both", expand=True, padx=4, pady=4)
        self.c2_result_text = tk.Text(res_card, height=12)
        style_text(self.c2_result_text)
        self.c2_result_text.pack(fill="both", expand=True)

    def refresh_addresses_for_selected_order(self):
        if not self.current_plan:
            return
        occupied = [c for c in self.current_plan["cells"] if c["status"] == "occupied"]
        vals = []
        self._c2_cells_by_key = {}
        for c in occupied:
            key = (
                f"Адрес {c['address']} | {c['exhibitor_code']} {c['exhibitor_name']} | "
                f"питание: {'есть' if c['has_power'] else 'нет'} | нужно: {'да' if c['needs_power'] else 'нет'} | "
                f"решение: {c['result_decision'] or 'нет'}"
            )
            self._c2_cells_by_key[key] = c
            vals.append(key)
        self.c2_address_combo["values"] = vals
        self.c3_address_combo["values"] = vals
        if vals and self.c2_address_combo.current() < 0:
            self.c2_address_combo.current(0)
        if vals and self.c3_address_combo.current() < 0:
            self.c3_address_combo.current(0)
        self.c2_info_var.set(
            f"Текущий наряд id={self.current_order['id']}, статус {self.current_order['status']}. "
            f"Правки: {'разрешены' if self.current_plan['editable'] else 'ЗАПРЕЩЕНЫ (наряд закрыт)'}."
        )

    def c2_confirm(self):
        if not self.current_plan or not self.current_order:
            messagebox.showwarning("C2", "Сначала выберите наряд в C1")
            return
        key = self.c2_address_combo.get()
        cell = self._c2_cells_by_key.get(key)
        if not cell:
            messagebox.showwarning("C2", "Выберите адрес")
            return
        try:
            res = api.confirm_mount(
                self.current_order["id"],
                {
                    "command_id": new_cmd(),
                    "actor": "C:installer",
                    "basis_version": self.current_plan["basis_version"],
                    "row_no": cell["row"],
                    "col_no": cell["col"],
                    "area_ok": True,
                    "power_ok": True,
                    "comment": self.c2_comment_var.get(),
                },
            )
            self.c2_result_text.delete("1.0", "end")
            self.c2_result_text.insert("1.0", f"Монтаж подтверждён:\n{res}\n")
            self.c1_load_plan()
        except api.ApiError as e:
            self.c2_result_text.delete("1.0", "end")
            self.c2_result_text.insert(
                "1.0",
                f"Отказ подтверждения: {e}\nДетали: {e.payload}\n"
                f"Если у адреса нет питания, используйте вкладку C3 «Вернуть место без питания».",
            )

    def c2_to_c3(self):
        key = self.c2_address_combo.get()
        if key:
            self.c3_address_combo.set(key)
        self.notebook.select(self.tab_c3)

    # ---------- C3 ----------
    def _build_c3(self):
        f = self.tab_c3
        top = ttk.LabelFrame(f, text="Замечания монтажника: вернуть место без питания в B", style="Card.TLabelframe", padding=10)
        top.pack(fill="x", padx=4, pady=(4, 8))

        ttk.Label(top, text="Адрес:").grid(row=0, column=0, sticky="w", padx=4, pady=4)
        self.c3_address_combo = ttk.Combobox(top, state="readonly", width=64)
        self.c3_address_combo.grid(row=0, column=1, columnspan=2, sticky="w", padx=4)

        ttk.Label(top, text="Причина / замечание:").grid(row=1, column=0, sticky="w", padx=4, pady=4)
        self.c3_comment_var = tk.StringVar(value="Точка питания недоступна")
        ttk.Entry(top, textvariable=self.c3_comment_var, width=58).grid(row=1, column=1, columnspan=2, sticky="w", padx=4)

        ttk.Button(top, text="Вернуть место без питания в B", style="Danger.TButton", command=self.c3_return_no_power).grid(
            row=2, column=0, columnspan=2, sticky="w", padx=4, pady=8
        )

        self.c3_overlay_var = tk.StringVar(value="")
        ttk.Label(f, textvariable=self.c3_overlay_var, style="Muted.TLabel", padding=(6, 4), wraplength=1100).pack(anchor="w")

        res_card = ttk.LabelFrame(f, text="Сопоставление короткого пути и закрытых позиций / результат", style="Card.TLabelframe", padding=6)
        res_card.pack(fill="both", expand=True, padx=4, pady=4)
        self.c3_result_text = tk.Text(res_card, height=12)
        style_text(self.c3_result_text)
        self.c3_result_text.pack(fill="both", expand=True)

    def refresh_c3_overlay(self):
        if not self.current_plan:
            self.c3_overlay_var.set("")
            return
        route = self.current_plan["route_order"]
        closed = [c["address"] for c in self.current_plan["cells"] if c["is_closed_position"]]
        self.c3_overlay_var.set(
            f"Короткий путь (маршрут обхода): {', '.join(route) or 'нет'} | "
            f"Фактически закрытые позиции: {', '.join(closed) or 'нет'} | "
            f"Правки: {'разрешены' if self.current_plan['editable'] else 'заблокированы'}"
        )

    def c3_return_no_power(self):
        if not self.current_plan or not self.current_order:
            messagebox.showwarning("C3", "Сначала выберите наряд в C1")
            return
        key = self.c3_address_combo.get()
        cell = self._c2_cells_by_key.get(key)
        if not cell:
            messagebox.showwarning("C3", "Выберите адрес")
            return
        comment = self.c3_comment_var.get().strip()
        if len(comment) < 2:
            messagebox.showwarning("C3", "Укажите причину и конкретный адрес в замечании")
            return
        try:
            res = api.return_no_power(
                self.current_order["id"],
                {
                    "command_id": new_cmd(),
                    "actor": "C:installer",
                    "basis_version": self.current_plan["basis_version"],
                    "row_no": cell["row"],
                    "col_no": cell["col"],
                    "comment": comment,
                },
            )
            self.c3_result_text.delete("1.0", "end")
            self.c3_result_text.insert(
                "1.0",
                f"Место возвращено без питания:\n{res}\n"
                f"Координаты и решение отправлены в B; ожидайте публикацию замены.",
            )
            self.c1_load_plan()
        except api.ApiError as e:
            messagebox.showerror("C3", str(e))

    # ---------- C4 ----------
    def _build_c4(self):
        f = self.tab_c4
        top = ttk.LabelFrame(f, text="Отбор сводки и сохранение кода отбора для выгрузки в B", style="Card.TLabelframe", padding=10)
        top.pack(fill="x", padx=4, pady=(4, 8))

        self.c4_only_decision_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(top, text="Только зоны с адресами, требующими решения", variable=self.c4_only_decision_var).pack(
            side="left", padx=4
        )
        ttk.Label(top, text="Зона:").pack(side="left", padx=(10, 4))
        self.c4_zone_filter_var = tk.StringVar(value="")
        ttk.Entry(top, textvariable=self.c4_zone_filter_var, width=8).pack(side="left", padx=2)
        ttk.Button(top, text="Обновить сводку", style="Accent.TButton", command=self.load_c4).pack(side="left", padx=6)

        ttk.Label(top, text="Код отбора:").pack(side="left", padx=(14, 4))
        self.c4_filter_code_var = tk.StringVar(value="FILTER-H1")
        ttk.Entry(top, textvariable=self.c4_filter_code_var, width=14).pack(side="left", padx=2)
        ttk.Button(top, text="Сохранить отбор", command=self.c4_save_filter).pack(side="left", padx=6)

        self.c4_summary_var = tk.StringVar(value="Нажмите «Обновить сводку»")
        ttk.Label(f, textvariable=self.c4_summary_var, style="Muted.TLabel", padding=(6, 4)).pack(anchor="w")

        frame, self.c4_tree = make_striped_tree(
            f,
            [
                ("zone", "Зона", 60),
                ("order_id", "Наряд", 60),
                ("order_status", "Статус наряда", 100),
                ("occupied", "Занято", 70),
                ("confirmed", "Подтв.", 70),
                ("no_power", "Без питания", 90),
                ("blocking", "Мешающие адреса", 220),
                ("accepted", "Сдано", 70),
            ],
            height=7,
        )
        frame.pack(fill="both", expand=True, padx=4, pady=4)
        self.c4_tree.bind("<<TreeviewSelect>>", self.on_c4_zone_select)

        det_card = ttk.LabelFrame(f, text="Первичные строки выбранной зоны (адреса, требующие решения)", style="Card.TLabelframe", padding=6)
        det_card.pack(fill="x", padx=4, pady=4)
        det_frame, self.c4_details_tree = make_striped_tree(
            det_card,
            [
                ("address", "Адрес", 80),
                ("exhibitor", "Экспонент", 220),
                ("needs_power", "Нужно питание", 110),
                ("has_power", "Есть питание", 110),
                ("decision", "Решение C", 110),
            ],
            height=5,
        )
        det_frame.pack(fill="x", expand=True)

        self.c4_summary_text = tk.Text(f, height=5)
        style_text(self.c4_summary_text)
        self.c4_summary_text.pack(fill="x", padx=4, pady=4)

    def on_c4_zone_select(self, _event=None):
        sel = self.c4_tree.selection()
        if not sel:
            return
        zcode = self.c4_tree.item(sel[0], "values")[0]
        zdata = self._c4_summary_by_zone.get(zcode)
        self.c4_details_tree.delete(*self.c4_details_tree.get_children())
        if not zdata:
            return
        for idx, d in enumerate(zdata.get("decision_details", [])):
            self.c4_details_tree.insert(
                "",
                "end",
                tags=("even" if idx % 2 == 0 else "odd",),
                values=(
                    d["address"],
                    f"{d.get('exhibitor_code') or ''} {d.get('exhibitor_name') or ''}".strip(),
                    "да" if d["needs_power"] else "нет",
                    "есть" if d["has_power"] else "нет",
                    d.get("decision") or "pending",
                ),
            )

    def c4_save_filter(self):
        code = self.c4_filter_code_var.get().strip()
        if len(code) < 2:
            messagebox.showwarning("C4", "Укажите код отбора")
            return
        try:
            res = api.save_filter(
                code,
                "C:installer",
                {
                    "only_decision": self.c4_only_decision_var.get(),
                    "zone_code": self.c4_zone_filter_var.get().strip() or None,
                },
            )
            messagebox.showinfo("C4", f"Отбор сохранён под кодом {res['code']}. Его можно указать в B6 для report.csv.")
        except api.ApiError as e:
            messagebox.showerror("C4", str(e))

    def load_c4(self):
        try:
            handed = api.get_handed_zones()["zones"]
            summary_resp = api.get_summary_filtered(
                self.c4_only_decision_var.get(), self.c4_zone_filter_var.get().strip()
            )
            summary = summary_resp["summary"]
            self._c4_snapshot_id = summary_resp.get("snapshot_id", "")
            self._c4_summary_by_zone = {s["zone_code"]: s for s in summary}
            self.c4_tree.delete(*self.c4_tree.get_children())
            for idx, z in enumerate(handed):
                if self.c4_zone_filter_var.get().strip() and z["zone_code"] != self.c4_zone_filter_var.get().strip():
                    continue
                if self.c4_only_decision_var.get() and not z["blocking_addresses"]:
                    continue
                self.c4_tree.insert(
                    "",
                    "end",
                    tags=("even" if idx % 2 == 0 else "odd",),
                    values=(
                        z["zone_code"],
                        z["order_id"],
                        z["order_status"],
                        z["occupied_count"],
                        z["confirmed_count"],
                        z["no_power_count"],
                        ", ".join(z["blocking_addresses"]) or "нет",
                        "да" if z["accepted"] else "нет",
                    ),
                )
            self.c4_summary_var.set(f"Снимок {self._c4_snapshot_id} | строк в сводке: {len(summary)}")
            self.c4_summary_text.delete("1.0", "end")
            lines = []
            for s in summary:
                lines.append(
                    f"Зона {s['zone_code']}: старая вместимость {s['old_capacity']} / новая {s['new_capacity']} мест, "
                    f"занято {s['occupied']}, свободно {s['free']}, "
                    f"требуют решения: {', '.join(s['addresses_requiring_decision']) or 'нет'}"
                )
            self.c4_summary_text.insert("1.0", "\n".join(lines))
        except api.ApiError as e:
            messagebox.showerror("C4", str(e))


if __name__ == "__main__":
    AppC().mainloop()