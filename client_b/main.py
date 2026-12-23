import json
import os
import uuid
import tkinter as tk
from tkinter import ttk, messagebox, filedialog

from client_b import api_client as api

BG = "#ffffff"
HEADER_BG = "#1e293b"
ACCENT = "#2563eb"
TEXT_MUTED = "#475569"


def new_cmd() -> str:
    return f"cmd-b-{uuid.uuid4().hex[:12]}"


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
    style.configure("Danger.TButton", padding=(10, 5), font=("Segoe UI", 9, "bold"), background="#dc2626", foreground="#ffffff")
    style.map("Danger.TButton", background=[("active", "#b91c1c")])
    style.configure("TNotebook", background=BG, borderwidth=0)
    style.configure("TNotebook.Tab", padding=(11, 6), font=("Segoe UI", 9, "bold"), background="#e2e8f0", foreground="#334155")
    style.map("TNotebook.Tab", background=[("selected", BG)], foreground=[("selected", ACCENT)])
    style.configure(
        "Treeview",
        rowheight=27,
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


def make_striped_tree(parent, columns, height=12):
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


class AppB(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("B — Редактор экспозиции (Вариант 03)")
        self.geometry("1260x820")
        self.minsize(1024, 680)
        apply_theme(self)

        self.meta = {}
        self.current_zone_id = None
        self.current_grid_id = None
        self.selected_case_id = None
        self.selected_case_version = None
        self._events_by_id = {}
        self._revs_by_id = {}
        self._plans_by_iid = {}
        self.b3_grids = {}

        header = tk.Frame(self, bg=HEADER_BG, height=54)
        header.pack(fill="x")
        header.pack_propagate(False)
        tk.Label(header, text="Редактор экспозиции (B)", bg=HEADER_BG, fg="#ffffff", font=("Segoe UI", 12, "bold")).pack(
            side="left", padx=14
        )
        self.context_var = tk.StringVar(value="Контекст: загрузка…")
        tk.Label(header, textvariable=self.context_var, bg=HEADER_BG, fg="#cbd5e1", font=("Segoe UI", 9)).pack(
            side="right", padx=14
        )

        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill="both", expand=True, padx=10, pady=10)

        self.tab_b1 = ttk.Frame(self.notebook)
        self.tab_b2 = ttk.Frame(self.notebook)
        self.tab_b3 = ttk.Frame(self.notebook)
        self.tab_b4 = ttk.Frame(self.notebook)
        self.tab_diag = ttk.Frame(self.notebook)
        self.tab_b5 = ttk.Frame(self.notebook)
        self.tab_b6 = ttk.Frame(self.notebook)

        self.notebook.add(self.tab_b1, text="B1 Карта экспозиции")
        self.notebook.add(self.tab_b2, text="B2 Разбор заявки")
        self.notebook.add(self.tab_b3, text="B3 Проверка и проведение")
        self.notebook.add(self.tab_b4, text="B4 История операции")
        self.notebook.add(self.tab_diag, text="Диагностика")
        self.notebook.add(self.tab_b5, text="B5 V2 Операции")
        self.notebook.add(self.tab_b6, text="B6 Импорт и отчёт")

        self._build_b1()
        self._build_b2()
        self._build_b3()
        self._build_b4()
        self._build_diag()
        self._build_b5()
        self._build_b6()

        self.after(200, self.initial_load)

    def set_context(self, text: str):
        self.context_var.set(f"Контекст: {text}")

    def initial_load(self):
        try:
            self.meta = api.get_meta()
            zones = self.meta.get("zones", [])
            if zones and self.current_zone_id is None:
                self.current_zone_id = zones[0]["id"]
            self.load_b1_zones()
            self.load_b1_map()
            self.load_b2_cases()
            self.load_b3_revisions()
            self.load_b4_history()
            self.load_diag()
        except api.ApiError as e:
            messagebox.showerror("Ошибка API", str(e))
            self.set_context(f"ошибка API: {e}")

    # ---------- B1 ----------
    def _build_b1(self):
        f = self.tab_b1
        top = ttk.LabelFrame(f, text="Фильтры карты и сброс отбора", style="Card.TLabelframe", padding=10)
        top.pack(fill="x", padx=4, pady=(4, 8))

        ttk.Label(top, text="Зона:").grid(row=0, column=0, sticky="w", padx=4, pady=4)
        self.b1_zone_combo = ttk.Combobox(top, state="readonly", width=36)
        self.b1_zone_combo.grid(row=0, column=1, sticky="w", padx=4)
        self.b1_zone_combo.bind("<<ComboboxSelected>>", lambda e: self.load_b1_map())

        self.b1_free_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(top, text="Только свободные", variable=self.b1_free_var, command=self.load_b1_map).grid(
            row=0, column=2, sticky="w", padx=10
        )

        ttk.Label(top, text="Поиск:").grid(row=0, column=3, sticky="w", padx=4)
        self.b1_search_var = tk.StringVar()
        ttk.Entry(top, textvariable=self.b1_search_var, width=22).grid(row=0, column=4, padx=4)
        ttk.Button(top, text="Найти", style="Accent.TButton", command=self.load_b1_map).grid(row=0, column=5, padx=4)
        ttk.Button(top, text="Сбросить отбор", command=self.reset_b1_filters).grid(row=0, column=6, padx=4)

        self.b1_count_var = tk.StringVar(value="Совпадений: 0")
        ttk.Label(f, textvariable=self.b1_count_var, style="Muted.TLabel", padding=(6, 2)).pack(anchor="w")

        frame, self.b1_tree = make_striped_tree(
            f,
            [
                ("row", "Ряд", 60),
                ("col", "Колонка", 70),
                ("address", "Адрес", 80),
                ("status", "Статус", 110),
                ("exhibitor", "Экспонент", 260),
                ("assignment_id", "ID назначения", 120),
            ],
            height=16,
        )
        frame.pack(fill="both", expand=True, padx=4, pady=4)
        self.b1_tree.bind("<<TreeviewSelect>>", self.on_b1_select)

        self.b1_empty_label = ttk.Label(
            f,
            text="Нет записей по текущему отбору. Измените фильтр или нажмите «Сбросить отбор».",
            foreground="#b91c1c",
            padding=(6, 4),
        )

    def load_b1_zones(self):
        zones = self.meta.get("zones", [])
        values = [
            f"{z['code']} (id={z['id']}, {z['width_m']}×{z['depth_m']} м, выставка id={z['exhibition_id']})"
            for z in zones
        ]
        self.b1_zone_combo["values"] = values
        if zones and self.current_zone_id is not None:
            for i, z in enumerate(zones):
                if z["id"] == self.current_zone_id:
                    self.b1_zone_combo.current(i)
                    break

    def reset_b1_filters(self):
        self.b1_free_var.set(False)
        self.b1_search_var.set("")
        self.load_b1_map()

    def load_b1_map(self):
        idx = self.b1_zone_combo.current()
        zones = self.meta.get("zones", [])
        if idx < 0 or not zones:
            return
        zone = zones[idx]
        self.current_zone_id = zone["id"]
        try:
            data = api.get_map(zone["id"], self.b1_free_var.get(), self.b1_search_var.get())
            grid = data["grid"]
            self.current_grid_id = grid["id"]
            self.set_context(
                f"выставка {grid.get('exhibition_code')} / зона {grid.get('zone_code')} / "
                f"редакция id={grid['id']} ({grid['orientation']}, {grid['rows_count']}×{grid['cols_count']}, мест {grid['capacity']})"
            )
            self.b1_tree.delete(*self.b1_tree.get_children())
            for idx_row, cell in enumerate(data["cells"]):
                ex = f"{cell['exhibitor_code']} — {cell['exhibitor_name']}" if cell["exhibitor_code"] else ""
                status = "занято" if cell["status"] == "occupied" else "свободно"
                self.b1_tree.insert(
                    "",
                    "end",
                    tags=("even" if idx_row % 2 == 0 else "odd",),
                    values=(cell["row"], cell["col"], cell["address"], status, ex, cell["assignment_id"] or ""),
                )
            self.b1_count_var.set(f"Совпадений: {data['matches_count']} из {data['total_count']}")
            if data["matches_count"] == 0:
                self.b1_empty_label.pack(anchor="w", padx=6, pady=4)
            else:
                self.b1_empty_label.pack_forget()
        except api.ApiError as e:
            messagebox.showerror("B1", str(e))

    def on_b1_select(self, _event=None):
        sel = self.b1_tree.selection()
        if not sel:
            return
        vals = self.b1_tree.item(sel[0], "values")
        self.set_context(
            f"зона {self.current_zone_id} / редакция {self.current_grid_id} / выбрано место ряд {vals[0]}, колонка {vals[1]} ({vals[2]})"
        )

    # ---------- B2 ----------
    def _build_b2(self):
        f = self.tab_b2
        paned = ttk.PanedWindow(f, orient="horizontal")
        paned.pack(fill="both", expand=True, padx=4, pady=4)

        left = ttk.LabelFrame(paned, text="Заявки из A (дела)", style="Card.TLabelframe", padding=8)
        right = ttk.LabelFrame(paned, text="Разбор выбранной заявки и план зоны", style="Card.TLabelframe", padding=8)
        paned.add(left, weight=1)
        paned.add(right, weight=2)

        cols = ("id", "code", "exhibitor", "zone", "seats", "state", "version")
        frame, self.b2_tree = make_striped_tree(
            left,
            [
                ("id", "ID", 40),
                ("code", "Код", 90),
                ("exhibitor", "Экспонент", 150),
                ("zone", "Зона", 55),
                ("seats", "Мест", 50),
                ("state", "Статус", 95),
                ("version", "Вер.", 45),
            ],
            height=16,
        )
        frame.pack(fill="both", expand=True, pady=4)
        self.b2_tree.bind("<<TreeviewSelect>>", self.on_b2_case_select)
        ttk.Button(left, text="Обновить список заявок", command=self.load_b2_cases).pack(anchor="w", pady=4)

        self.b2_header_var = tk.StringVar(value="Выберите заявку слева")
        ttk.Label(right, textvariable=self.b2_header_var, font=("Segoe UI", 10, "bold")).pack(anchor="w", pady=(0, 4))

        self.b2_info_var = tk.StringVar(value="")
        ttk.Label(right, textvariable=self.b2_info_var, style="Muted.TLabel", wraplength=760, justify="left").pack(
            anchor="w", pady=(0, 6)
        )

        pframe, self.b2_plan_tree = make_striped_tree(
            right,
            [
                ("address", "Адрес", 80),
                ("status", "Статус", 100),
                ("exhibitor", "Экспонент", 220),
                ("note", "Примечание", 220),
            ],
            height=10,
        )
        pframe.pack(fill="both", expand=True, pady=4)

        actions = ttk.Frame(right)
        actions.pack(fill="x", pady=6)
        ttk.Label(actions, text="Причина возврата:").pack(side="left", padx=(0, 4))
        self.b2_reason_var = tk.StringVar(value="Нужна замена позиции: два соседних места, питание есть только у одного")
        ttk.Entry(actions, textvariable=self.b2_reason_var, width=52).pack(side="left", padx=4, fill="x", expand=True)
        ttk.Button(actions, text="Вернуть на исправление", style="Danger.TButton", command=self.return_selected_case).pack(
            side="left", padx=4
        )
        ttk.Button(actions, text="Передать в B3", style="Accent.TButton", command=self.send_case_to_b3).pack(side="left", padx=4)

    def load_b2_cases(self):
        try:
            data = api.list_cases()
            self.b2_tree.delete(*self.b2_tree.get_children())
            for idx, c in enumerate(data["cases"]):
                self.b2_tree.insert(
                    "",
                    "end",
                    iid=str(c["id"]),
                    tags=("even" if idx % 2 == 0 else "odd",),
                    values=(
                        c["id"],
                        c["case_code"],
                        f"{c['exhibitor_code']} — {c['exhibitor_name']}",
                        c["zone_code"],
                        c.get("seats_count") or "",
                        c["state"],
                        c["current_version"],
                    ),
                )
            if self.selected_case_id and str(self.selected_case_id) in self.b2_tree.get_children():
                self.b2_tree.selection_set(str(self.selected_case_id))
        except api.ApiError as e:
            messagebox.showerror("B2", str(e))

    def on_b2_case_select(self, _event=None):
        sel = self.b2_tree.selection()
        if not sel:
            return
        case_id = int(sel[0])
        self.selected_case_id = case_id
        self.load_b2_case_details(case_id)

    def load_b2_case_details(self, case_id: int):
        try:
            d = api.get_case(case_id)
            c = d["case_record"]
            rev = d.get("latest_revision") or {}
            plan = d["plan"]
            self.selected_case_version = c["current_version"]
            self.b2_header_var.set(
                f"Дело {c['case_code']} (id={c['id']}) — {c['exhibitor_code']} {c['exhibitor_name']}, "
                f"зона {c['zone_code']}, статус «{c['state']}», версия {c['current_version']}"
            )
            self.b2_info_var.set(
                f"Последняя редакция: №{rev.get('version_no')}, мест={rev.get('seats_count')}, "
                f"питание={'требуется' if rev.get('need_power') else 'не требуется'}, "
                f"основной ряд={rev.get('preferred_row')}, запасной={rev.get('backup_row')}. "
                f"Предложенный блок: {plan.get('proposed_addresses') or 'нет'}. "
                f"Потерянные/конфликтные адреса: {plan.get('lost_addresses') or 'нет'}."
            )
            self.b2_plan_tree.delete(*self.b2_plan_tree.get_children())
            lost = set(plan.get("lost_addresses") or [])
            proposed = set(plan.get("proposed_addresses") or [])
            for idx, cell in enumerate(plan.get("cells", [])):
                note = ""
                if cell["address"] in lost:
                    note = "ПОТЕРЯНО / конфликт"
                elif cell["address"] in proposed:
                    note = "предложено"
                ex = f"{cell['exhibitor_code']} — {cell['exhibitor_name']}" if cell["exhibitor_code"] else ""
                self.b2_plan_tree.insert(
                    "",
                    "end",
                    tags=("even" if idx % 2 == 0 else "odd",),
                    values=(cell["address"], cell["status"], ex, note),
                )
        except api.ApiError as e:
            messagebox.showerror("B2", str(e))

    def return_selected_case(self):
        if not self.selected_case_id:
            messagebox.showwarning("B2", "Выберите заявку")
            return
        reason = self.b2_reason_var.get().strip()
        if len(reason) < 2:
            messagebox.showwarning("B2", "Укажите причину возврата")
            return
        try:
            res = api.return_case(
                self.selected_case_id,
                {
                    "command_id": new_cmd(),
                    "actor": "B:coordinator",
                    "expected_version": self.selected_case_version,
                    "reason": reason,
                },
            )
            messagebox.showinfo("B2", f"Заявка возвращена на исправление. Новая версия: {res['current_version']}")
            self.load_b2_cases()
            self.load_b2_case_details(self.selected_case_id)
            self.load_b4_history()
        except api.ApiError as e:
            if e.payload.get("error") == "version_conflict":
                messagebox.showwarning(
                    "Расхождение версий",
                    f"{e}\nТекущая версия: {e.payload.get('current_version')}. Нажмите «Обновить список заявок».",
                )
                self.load_b2_cases()
            else:
                messagebox.showerror("B2", str(e))

    def send_case_to_b3(self):
        if not self.selected_case_id:
            messagebox.showwarning("B2", "Выберите заявку")
            return
        self.b3_case_id_var.set(str(self.selected_case_id))
        self.b3_case_version_var.set(str(self.selected_case_version or ""))
        self.notebook.select(self.tab_b3)

    # ---------- B3 ----------
    def _build_b3(self):
        f = self.tab_b3
        top = ttk.LabelFrame(f, text="Проверка и проведение заявки (подтверждение с повторным чтением)", style="Card.TLabelframe", padding=10)
        top.pack(fill="x", padx=4, pady=(4, 6))

        ttk.Label(top, text="ID дела:").grid(row=0, column=0, sticky="w", padx=4, pady=4)
        self.b3_case_id_var = tk.StringVar()
        ttk.Entry(top, textvariable=self.b3_case_id_var, width=8).grid(row=0, column=1, padx=4)
        ttk.Label(top, text="Версия:").grid(row=0, column=2, sticky="w", padx=4)
        self.b3_case_version_var = tk.StringVar()
        ttk.Entry(top, textvariable=self.b3_case_version_var, width=8).grid(row=0, column=3, padx=4)
        ttk.Button(top, text="Загрузить заявку", command=self.b3_load_case).grid(row=0, column=4, padx=6)
        ttk.Button(top, text="Подтвердить и назначить", style="Accent.TButton", command=self.b3_approve_case).grid(
            row=0, column=5, padx=6
        )

        self.b3_case_info = tk.StringVar(value="Заявка не загружена")
        ttk.Label(top, textvariable=self.b3_case_info, style="Muted.TLabel", wraplength=1100).grid(
            row=1, column=0, columnspan=6, sticky="w", padx=4, pady=4
        )

        manual = ttk.LabelFrame(f, text="Ручное назначение / снятие места", style="Card.TLabelframe", padding=10)
        manual.pack(fill="x", padx=4, pady=4)

        ttk.Label(manual, text="Редакция сетки:").grid(row=0, column=0, sticky="w", padx=4)
        self.b3_grid_combo = ttk.Combobox(manual, state="readonly", width=62)
        self.b3_grid_combo.grid(row=0, column=1, columnspan=3, sticky="w", padx=4, pady=4)

        ttk.Label(manual, text="Ряд:").grid(row=1, column=0, sticky="w", padx=4)
        self.b3_row_var = tk.StringVar()
        ttk.Entry(manual, textvariable=self.b3_row_var, width=8).grid(row=1, column=1, sticky="w", padx=4)
        ttk.Label(manual, text="Колонка:").grid(row=1, column=2, sticky="w", padx=4)
        self.b3_col_var = tk.StringVar()
        ttk.Entry(manual, textvariable=self.b3_col_var, width=8).grid(row=1, column=3, sticky="w", padx=4)

        ttk.Label(manual, text="Экспонент:").grid(row=2, column=0, sticky="w", padx=4)
        self.b3_exhibitor_combo = ttk.Combobox(manual, state="readonly", width=34)
        self.b3_exhibitor_combo.grid(row=2, column=1, columnspan=2, sticky="w", padx=4, pady=4)

        ttk.Button(manual, text="Проверить блок (предпросмотр)", command=self.b3_preview_block).grid(
            row=2, column=3, padx=4, sticky="w"
        )
        bar = ttk.Frame(manual)
        bar.grid(row=3, column=1, columnspan=3, sticky="w", padx=4, pady=6)
        ttk.Button(bar, text="Назначить", style="Accent.TButton", command=self.b3_manual_assign).pack(side="left", padx=(0, 6))
        ttk.Button(bar, text="Снять назначение по адресу", command=self.b3_manual_release).pack(side="left")

        repl = ttk.LabelFrame(f, text="Публикация замены после возврата из C (закрывает старый наряд C)", style="Card.TLabelframe", padding=10)
        repl.pack(fill="x", padx=4, pady=4)

        ttk.Label(repl, text="ID наряда C:").grid(row=0, column=0, sticky="w", padx=4)
        self.b3_order_id_var = tk.StringVar(value="1")
        ttk.Entry(repl, textvariable=self.b3_order_id_var, width=8).grid(row=0, column=1, sticky="w", padx=4)
        ttk.Label(repl, text="Проблемный ряд:").grid(row=0, column=2, sticky="w", padx=4)
        self.b3_prob_row_var = tk.StringVar(value="2")
        ttk.Entry(repl, textvariable=self.b3_prob_row_var, width=5).grid(row=0, column=3, sticky="w", padx=4)
        ttk.Label(repl, text="Проблемная колонка:").grid(row=0, column=4, sticky="w", padx=4)
        self.b3_prob_col_var = tk.StringVar(value="2")
        ttk.Entry(repl, textvariable=self.b3_prob_col_var, width=5).grid(row=0, column=5, sticky="w", padx=4)

        ttk.Label(repl, text="Новый ряд:").grid(row=1, column=0, sticky="w", padx=4)
        self.b3_new_row_var = tk.StringVar(value="3")
        ttk.Entry(repl, textvariable=self.b3_new_row_var, width=5).grid(row=1, column=1, sticky="w", padx=4)
        ttk.Label(repl, text="Новая колонка:").grid(row=1, column=2, sticky="w", padx=4)
        self.b3_new_col_var = tk.StringVar(value="1")
        ttk.Entry(repl, textvariable=self.b3_new_col_var, width=5).grid(row=1, column=3, sticky="w", padx=4)
        ttk.Label(repl, text="ID дела:").grid(row=1, column=4, sticky="w", padx=4)
        self.b3_case_id_opt_var = tk.StringVar(value="1")
        ttk.Entry(repl, textvariable=self.b3_case_id_opt_var, width=6).grid(row=1, column=5, sticky="w", padx=4)

        ttk.Button(repl, text="Опубликовать замену и закрыть старый наряд C", style="Accent.TButton", command=self.b3_publish_replacement).grid(
            row=2, column=0, columnspan=6, sticky="w", padx=4, pady=6
        )

        out_card = ttk.LabelFrame(f, text="Результат операции", style="Card.TLabelframe", padding=6)
        out_card.pack(fill="both", expand=True, padx=4, pady=4)
        self.b3_result_text = tk.Text(out_card, height=9)
        style_text(self.b3_result_text)
        self.b3_result_text.pack(fill="both", expand=True)

    def load_b3_revisions(self):
        try:
            data = api.list_revisions()
            self.b3_grids = {}
            vals = []
            for r in data["revisions"]:
                key = (
                    f"id={r['id']} | {r['zone_code']} | {r['orientation']} | "
                    f"{r['rows_count']}×{r['cols_count']} | мест {r['capacity']} | {r['status']} | ред. {r['revision_no']}"
                )
                self.b3_grids[key] = r
                vals.append(key)
            self.b3_grid_combo["values"] = vals
            if vals:
                self.b3_grid_combo.current(0)
            exhibitors = self.meta.get("exhibitors", [])
            self.b3_exhibitor_combo["values"] = [f"{e['code']} — {e['name']} (id={e['id']})" for e in exhibitors]
            if exhibitors:
                self.b3_exhibitor_combo.current(0)
        except api.ApiError as e:
            messagebox.showerror("B3", str(e))

    def b3_selected_grid(self):
        return self.b3_grids.get(self.b3_grid_combo.get())

    def b3_load_case(self):
        try:
            cid = int(self.b3_case_id_var.get())
            d = api.get_case(cid)
            c = d["case_record"]
            rev = d.get("latest_revision") or {}
            plan = d["plan"]
            self.b3_case_version_var.set(str(c["current_version"]))
            self.b3_case_info.set(
                f"Дело {c['case_code']}: {c['exhibitor_code']} {c['exhibitor_name']}, зона {c['zone_code']}, "
                f"статус «{c['state']}», версия {c['current_version']}. Мест: {rev.get('seats_count')}, "
                f"питание: {'да' if rev.get('need_power') else 'нет'}. "
                f"Предложение: {plan.get('proposed_addresses') or 'нет'}; потерянные: {plan.get('lost_addresses') or 'нет'}"
            )
        except Exception as e:
            messagebox.showerror("B3", str(e))

    def b3_preview_block(self):
        g = self.b3_selected_grid()
        if not g:
            messagebox.showwarning("B3", "Выберите редакцию сетки")
            return
        try:
            seats = 1
            if self.b3_case_id_var.get().strip():
                d = api.get_case(int(self.b3_case_id_var.get()))
                rev = d.get("latest_revision") or {}
                seats = rev.get("seats_count") or 1
            res = api.block_preview({"grid_revision_id": g["id"], "seats_count": seats})
            self.b3_result_text.delete("1.0", "end")
            self.b3_result_text.insert("1.0", f"Предпросмотр блока (БД не изменена):\n{json.dumps(res, ensure_ascii=False, indent=2)}\n")
        except Exception as e:
            messagebox.showerror("B3", str(e))

    def b3_manual_assign(self):
        g = self.b3_selected_grid()
        if not g:
            messagebox.showwarning("B3", "Выберите редакцию сетки")
            return
        try:
            row = int(self.b3_row_var.get())
            col = int(self.b3_col_var.get())
            exhibitors = self.meta.get("exhibitors", [])
            idx = self.b3_exhibitor_combo.current()
            ex_id = exhibitors[idx]["id"]
            res = api.assign_seat(
                {
                    "command_id": new_cmd(),
                    "actor": "B:coordinator",
                    "grid_revision_id": g["id"],
                    "row_no": row,
                    "col_no": col,
                    "exhibitor_id": ex_id,
                }
            )
            self.b3_result_text.delete("1.0", "end")
            self.b3_result_text.insert("1.0", f"Назначение выполнено:\n{json.dumps(res, ensure_ascii=False, indent=2)}\n")
            self.load_b1_map()
            self.load_b4_history()
            self.load_diag()
        except ValueError:
            messagebox.showwarning("B3", "Ряд и колонка должны быть целыми числами")
        except api.ApiError as e:
            self.b3_result_text.delete("1.0", "end")
            self.b3_result_text.insert("1.0", f"Отказ: {e}\nДетали: {json.dumps(e.payload, ensure_ascii=False, indent=2)}\n")
            self.load_diag()

    def b3_manual_release(self):
        g = self.b3_selected_grid()
        if not g:
            messagebox.showwarning("B3", "Выберите редакцию сетки")
            return
        try:
            row = int(self.b3_row_var.get())
            col = int(self.b3_col_var.get())
            res = api.release_seat(
                {
                    "command_id": new_cmd(),
                    "actor": "B:coordinator",
                    "grid_revision_id": g["id"],
                    "row_no": row,
                    "col_no": col,
                }
            )
            self.b3_result_text.delete("1.0", "end")
            self.b3_result_text.insert("1.0", f"Назначение снято:\n{json.dumps(res, ensure_ascii=False, indent=2)}\n")
            self.load_b1_map()
            self.load_b4_history()
        except ValueError:
            messagebox.showwarning("B3", "Ряд и колонка должны быть целыми числами")
        except api.ApiError as e:
            messagebox.showerror("B3", str(e))

    def b3_approve_case(self):
        try:
            cid = int(self.b3_case_id_var.get())
            ver = int(self.b3_case_version_var.get())
            res = api.approve_case(
                cid,
                {
                    "command_id": new_cmd(),
                    "actor": "B:coordinator",
                    "expected_version": ver,
                },
            )
            self.b3_result_text.delete("1.0", "end")
            self.b3_result_text.insert("1.0", f"Заявка проведена:\n{json.dumps(res, ensure_ascii=False, indent=2)}\n")
            self.load_b2_cases()
            self.load_b1_map()
            self.load_b4_history()
            self.load_diag()
        except ValueError:
            messagebox.showwarning("B3", "ID дела и версия должны быть числами")
        except api.ApiError as e:
            messagebox.showwarning(
                "B3: конфликт или отказ",
                f"{e}\nДетали: {e.payload}\nПовторите чтение заявки (кнопка «Загрузить заявку»).",
            )
            self.load_diag()

    def b3_publish_replacement(self):
        try:
            order_id = int(self.b3_order_id_var.get())
            prob_row = int(self.b3_prob_row_var.get())
            prob_col = int(self.b3_prob_col_var.get())
            new_row = int(self.b3_new_row_var.get())
            new_col = int(self.b3_new_col_var.get())
            case_id_raw = self.b3_case_id_opt_var.get().strip()
            case_id = int(case_id_raw) if case_id_raw else None
            res = api.publish_replacement(
                order_id,
                {
                    "command_id": new_cmd(),
                    "actor": "B:curator",
                    "problem_row": prob_row,
                    "problem_col": prob_col,
                    "new_row": new_row,
                    "new_col": new_col,
                    "case_id": case_id,
                    "comment": "Публикация замены после возврата без питания из C",
                },
            )
            self.b3_result_text.delete("1.0", "end")
            self.b3_result_text.insert("1.0", f"Замена опубликована, старый наряд C закрыт:\n{json.dumps(res, ensure_ascii=False, indent=2)}\n")
            self.load_b1_map()
            self.load_b2_cases()
            self.load_b4_history()
            self.load_diag()
        except ValueError:
            messagebox.showwarning("B3", "ID наряда, ряды, колонки и ID дела должны быть целыми числами")
        except api.ApiError as e:
            messagebox.showwarning("B3: замена", f"{e}\nДетали: {e.payload}")
            self.load_diag()

    # ---------- B4 ----------
    def _build_b4(self):
        f = self.tab_b4
        top = ttk.LabelFrame(f, text="Фильтр, сортировка и постраничный вывод истории (20 строк)", style="Card.TLabelframe", padding=10)
        top.pack(fill="x", padx=4, pady=(4, 6))

        row1 = ttk.Frame(top)
        row1.pack(fill="x", pady=2)
        ttk.Label(row1, text="Тип объекта:").pack(side="left", padx=4)
        self.b4_type_var = tk.StringVar(value="")
        ttk.Combobox(
            row1,
            textvariable=self.b4_type_var,
            values=["", "assignment", "case_record", "mount_result", "grid_revision", "import_log"],
            width=16,
        ).pack(side="left", padx=4)
        ttk.Label(row1, text="Ключ / ID:").pack(side="left", padx=4)
        self.b4_entity_var = tk.StringVar()
        ttk.Entry(row1, textvariable=self.b4_entity_var, width=14).pack(side="left", padx=4)
        ttk.Label(row1, text="Поиск:").pack(side="left", padx=4)
        self.b4_search_var = tk.StringVar()
        ttk.Entry(row1, textvariable=self.b4_search_var, width=18).pack(side="left", padx=4)
        ttk.Button(row1, text="Загрузить историю", style="Accent.TButton", command=lambda: self.load_b4_history(page=1)).pack(
            side="left", padx=6
        )

        row2 = ttk.Frame(top)
        row2.pack(fill="x", pady=2)
        ttk.Label(row2, text="Сортировка:").pack(side="left", padx=4)
        self.b4_sort_by_var = tk.StringVar(value="event_id")
        ttk.Combobox(
            row2, textvariable=self.b4_sort_by_var, values=["event_id", "occurred_at"], width=14, state="readonly"
        ).pack(side="left", padx=4)
        self.b4_sort_dir_var = tk.StringVar(value="asc")
        ttk.Combobox(
            row2, textvariable=self.b4_sort_dir_var, values=["asc", "desc"], width=8, state="readonly"
        ).pack(side="left", padx=4)

        ttk.Label(row2, text="Строк на странице:").pack(side="left", padx=(10, 4))
        self.b4_page_size_var = tk.StringVar(value="20")
        ttk.Entry(row2, textvariable=self.b4_page_size_var, width=5).pack(side="left", padx=2)

        ttk.Button(row2, text="Назад", command=lambda: self.load_b4_history(step=-1)).pack(side="left", padx=(12, 4))
        self.b4_page_label = tk.StringVar(value="Стр. 1 / 1")
        ttk.Label(row2, textvariable=self.b4_page_label, font=("Segoe UI", 9, "bold")).pack(side="left", padx=4)
        ttk.Button(row2, text="Вперёд", command=lambda: self.load_b4_history(step=1)).pack(side="left", padx=4)

        self.b4_page = 1
        self.b4_total_pages = 1

        self.b4_load_info = tk.StringVar(value="")
        ttk.Label(f, textvariable=self.b4_load_info, style="Muted.TLabel", padding=(6, 2)).pack(anchor="w")

        frame, self.b4_tree = make_striped_tree(
            f,
            [
                ("event_id", "№", 50),
                ("time", "Время", 180),
                ("actor", "Профиль", 110),
                ("entity", "Объект", 150),
                ("action", "Действие", 160),
                ("reason", "Причина", 240),
                ("cmd", "Команда", 130),
            ],
            height=10,
        )
        frame.pack(fill="both", expand=True, padx=4, pady=4)
        self.b4_tree.bind("<<TreeviewSelect>>", self.on_b4_event_select)

        det_card = ttk.LabelFrame(f, text="Основание / снимок состояния выбранного события", style="Card.TLabelframe", padding=6)
        det_card.pack(fill="x", padx=4, pady=4)
        self.b4_detail = tk.Text(det_card, height=7)
        style_text(self.b4_detail)
        self.b4_detail.pack(fill="both", expand=True)

        rev_card = ttk.LabelFrame(f, text="Архивные и текущие редакции (просмотр без перезаписи)", style="Card.TLabelframe", padding=6)
        rev_card.pack(fill="x", padx=4, pady=4)
        rframe, self.b4_rev_tree = make_striped_tree(
            rev_card,
            [
                ("id", "ID", 45),
                ("zone", "Зона", 60),
                ("orient", "Ориентация", 95),
                ("rows", "Рядов", 60),
                ("cols", "Колонок", 70),
                ("cap", "Мест", 60),
                ("rev_no", "Редакция", 80),
                ("status", "Статус", 95),
            ],
            height=4,
        )
        rframe.pack(fill="x", expand=True)
        ttk.Button(rev_card, text="Показать план выбранной редакции в B1", command=self.show_selected_revision).pack(
            anchor="w", pady=4
        )

    def load_b4_history(self, page=None, step=0):
        import time as _time

        try:
            if page is not None:
                self.b4_page = max(1, int(page))
            elif step:
                self.b4_page = max(1, self.b4_page + int(step))
            else:
                self.b4_page = max(1, self.b4_page)
            try:
                page_size = max(1, min(int(self.b4_page_size_var.get()), 200))
            except ValueError:
                page_size = 20
                self.b4_page_size_var.set("20")

            t0 = _time.perf_counter()
            data = api.get_history(
                entity_type=self.b4_type_var.get() or None,
                entity_id=self.b4_entity_var.get().strip() or None,
                search=self.b4_search_var.get().strip() or None,
                page=self.b4_page,
                page_size=page_size,
                sort_by=self.b4_sort_by_var.get(),
                sort_dir=self.b4_sort_dir_var.get(),
            )
            elapsed_ms = (_time.perf_counter() - t0) * 1000.0

            self.b4_page = data.get("page", 1)
            self.b4_total_pages = data.get("total_pages", 1)
            self.b4_page_label.set(f"Стр. {self.b4_page} / {self.b4_total_pages}")
            self.b4_load_info.set(
                f"Загружено строк: {data.get('count', 0)} из {data.get('total_count', 0)} | "
                f"страница {self.b4_page}/{self.b4_total_pages} (размер {data.get('page_size', page_size)}) | "
                f"сортировка: {data.get('sort_by')} {data.get('sort_dir')} | время открытия: {elapsed_ms:.1f} мс"
            )

            self.b4_tree.delete(*self.b4_tree.get_children())
            self._events_by_id = {}
            for idx, ev in enumerate(data["events"]):
                eid = str(ev["event_id"])
                self._events_by_id[eid] = ev
                self.b4_tree.insert(
                    "",
                    "end",
                    iid=eid,
                    tags=("even" if idx % 2 == 0 else "odd",),
                    values=(
                        ev["event_id"],
                        ev["occurred_at"],
                        ev["actor_profile"],
                        f"{ev['entity_type']}:{ev['entity_id']}",
                        ev["action"],
                        ev.get("reason") or "",
                        ev.get("command_id") or "",
                    ),
                )
            revs = api.list_revisions()["revisions"]
            self.b4_rev_tree.delete(*self.b4_rev_tree.get_children())
            self._revs_by_id = {}
            for idx, r in enumerate(revs):
                rid = str(r["id"])
                self._revs_by_id[rid] = r
                self.b4_rev_tree.insert(
                    "",
                    "end",
                    iid=rid,
                    tags=("even" if idx % 2 == 0 else "odd",),
                    values=(
                        r["id"],
                        r["zone_code"],
                        r["orientation"],
                        r["rows_count"],
                        r["cols_count"],
                        r["capacity"],
                        r["revision_no"],
                        r["status"],
                    ),
                )
        except api.ApiError as e:
            messagebox.showerror("B4", str(e))

    def on_b4_event_select(self, _event=None):
        sel = self.b4_tree.selection()
        if not sel:
            return
        ev = self._events_by_id.get(sel[0])
        if not ev:
            return
        lines = [
            f"Событие №{ev['event_id']} — {ev['action']} ({ev['entity_type']}:{ev['entity_id']})",
            f"Время: {ev['occurred_at']} | Профиль: {ev['actor_profile']} | Команда: {ev.get('command_id') or '—'}",
            f"Старое состояние: {ev.get('old_state_json')}",
            f"Новое состояние: {ev.get('new_state_json')}",
            f"Причина: {ev.get('reason') or '—'}",
            f"Команда (payload): {ev.get('command_payload_json')}",
            f"Команда (ответ): {ev.get('command_response_json')}",
        ]
        self.b4_detail.delete("1.0", "end")
        self.b4_detail.insert("1.0", "\n".join(lines))

    def show_selected_revision(self):
        sel = self.b4_rev_tree.selection()
        if not sel:
            messagebox.showwarning("B4", "Выберите редакцию")
            return
        r = self._revs_by_id.get(sel[0])
        if not r:
            return
        try:
            data = api.get_map(zone_id=r["zone_id"], revision_id=r["id"])
            self.b1_tree.delete(*self.b1_tree.get_children())
            for idx, cell in enumerate(data["cells"]):
                ex = f"{cell['exhibitor_code']} — {cell['exhibitor_name']}" if cell["exhibitor_code"] else ""
                status = "занято" if cell["status"] == "occupied" else "свободно"
                self.b1_tree.insert(
                    "",
                    "end",
                    tags=("even" if idx % 2 == 0 else "odd",),
                    values=(cell["row"], cell["col"], cell["address"], status, ex, cell["assignment_id"] or ""),
                )
            self.b1_count_var.set(f"Просмотр редакции id={r['id']} ({r['status']}, ред. {r['revision_no']}): мест {len(data['cells'])}")
            self.notebook.select(self.tab_b1)
            self.set_context(f"просмотр редакции id={r['id']} (зона {r['zone_code']}, статус {r['status']}) — только чтение")
        except api.ApiError as e:
            messagebox.showerror("B4", str(e))

    # ---------- Diagnostics ----------
    def _build_diag(self):
        f = self.tab_diag
        card = ttk.LabelFrame(f, text="Диагностика локального API и версии схемы", style="Card.TLabelframe", padding=14)
        card.pack(fill="x", padx=4, pady=8)
        self.diag_vars = {}
        labels = [
            ("service", "Доступность сервиса"),
            ("schema", "Версия схемы"),
            ("db", "Доступность БД"),
            ("last_cmd", "Номер последней команды"),
            ("last_err", "Причина последнего отказа"),
            ("time", "Проверено"),
        ]
        for i, (key, title) in enumerate(labels):
            ttk.Label(card, text=title + ":", font=("Segoe UI", 9, "bold")).grid(row=i, column=0, sticky="w", pady=5, padx=(0, 12))
            var = tk.StringVar(value="…")
            self.diag_vars[key] = var
            ttk.Label(card, textvariable=var).grid(row=i, column=1, sticky="w", pady=5)
        ttk.Button(card, text="Обновить диагностику", style="Accent.TButton", command=self.load_diag).grid(
            row=len(labels), column=0, sticky="w", pady=10
        )

    def load_diag(self):
        try:
            h = api.get_health()
            d = api.get_diagnostics()
            self.diag_vars["service"].set(f"{h.get('status')} (версия API {h.get('version')})")
            self.diag_vars["schema"].set(str(d.get("schema_version")))
            self.diag_vars["db"].set("да" if d.get("db_available") else "нет")
            self.diag_vars["last_cmd"].set(str(d.get("last_command_id") or "—"))
            self.diag_vars["last_err"].set(str(d.get("last_refusal_reason") or "—"))
            self.diag_vars["time"].set(str(d.get("checked_at")))
        except api.ApiError as e:
            self.diag_vars["service"].set(f"недоступен: {e}")

    # ---------- B5 V2 ----------
    def _build_b5(self):
        f = self.tab_b5
        frame = ttk.LabelFrame(f, text="V2: предварительная схема (Ф-06), публикация плана и блокировка ячеек (Ф-07)", style="Card.TLabelframe", padding=10)
        frame.pack(fill="x", padx=4, pady=(4, 6))

        ttk.Label(frame, text="Зона ID:").grid(row=0, column=0, sticky="w", padx=4, pady=4)
        self.v2_zone_id_var = tk.StringVar(value="1")
        ttk.Entry(frame, textvariable=self.v2_zone_id_var, width=8).grid(row=0, column=1, sticky="w", padx=4)
        ttk.Label(frame, text="Режим (auto / normal / rotated):").grid(row=0, column=2, sticky="w", padx=4)
        self.v2_mode_var = tk.StringVar(value="auto")
        ttk.Entry(frame, textvariable=self.v2_mode_var, width=10).grid(row=0, column=3, sticky="w", padx=4)

        ttk.Button(frame, text="Предварительная схема V2 (Ф-06)", style="Accent.TButton", command=self.v2_run_preliminary).grid(
            row=1, column=0, columnspan=2, sticky="w", padx=4, pady=6
        )
        ttk.Button(frame, text="Опубликовать план V2", style="Accent.TButton", command=self.v2_publish).grid(
            row=1, column=2, columnspan=2, sticky="w", padx=4, pady=6
        )

        ttk.Label(frame, text="Ряд для блокировки:").grid(row=2, column=0, sticky="w", padx=4)
        self.v2_block_row = tk.StringVar(value="1")
        ttk.Entry(frame, textvariable=self.v2_block_row, width=6).grid(row=2, column=1, sticky="w", padx=4)
        ttk.Label(frame, text="Колонка:").grid(row=2, column=2, sticky="w", padx=4)
        self.v2_block_col = tk.StringVar(value="2")
        ttk.Entry(frame, textvariable=self.v2_block_col, width=6).grid(row=2, column=3, sticky="w", padx=4)
        ttk.Label(frame, text="Причина:").grid(row=3, column=0, sticky="w", padx=4, pady=4)
        self.v2_block_reason = tk.StringVar(value="Проход")
        ttk.Entry(frame, textvariable=self.v2_block_reason, width=32).grid(row=3, column=1, columnspan=3, sticky="w", padx=4)
        ttk.Button(frame, text="Заблокировать ячейку (Ф-07)", command=self.v2_block).grid(
            row=4, column=0, columnspan=3, sticky="w", padx=4, pady=6
        )

        out_card = ttk.LabelFrame(f, text="Результат операции V2", style="Card.TLabelframe", padding=6)
        out_card.pack(fill="both", expand=True, padx=4, pady=4)
        self.v2_out = tk.Text(out_card, height=16)
        style_text(self.v2_out)
        self.v2_out.pack(fill="both", expand=True)

    def v2_run_preliminary(self):
        try:
            zid = int(self.v2_zone_id_var.get())
            res = api.preliminary_v2({"zone_id": zid, "force_mode": self.v2_mode_var.get()})
            self.v2_out.delete("1.0", "end")
            self.v2_out.insert("1.0", json.dumps(res, ensure_ascii=False, indent=2))
        except Exception as e:
            messagebox.showerror("V2", str(e))

    def v2_publish(self):
        try:
            zid = int(self.v2_zone_id_var.get())
            res = api.publish_v2({
                "command_id": new_cmd(),
                "actor": "B:curator",
                "zone_id": zid,
                "force_mode": self.v2_mode_var.get(),
                "comment": "Публикация плана V2",
            })
            self.v2_out.delete("1.0", "end")
            self.v2_out.insert("1.0", json.dumps(res, ensure_ascii=False, indent=2))
            self.load_b1_map()
            self.load_b4_history()
        except api.ApiError as e:
            self.v2_out.delete("1.0", "end")
            self.v2_out.insert("1.0", f"Отказ публикации: {e}\n{json.dumps(e.payload, ensure_ascii=False, indent=2)}")
        except Exception as e:
            messagebox.showerror("V2", str(e))

    def v2_block(self):
        try:
            zid = int(self.v2_zone_id_var.get())
            m = api.get_map(zone_id=zid)
            gid = m["grid"]["id"]
            res = api.block_cell_v2({
                "command_id": new_cmd(),
                "actor": "B:curator",
                "grid_revision_id": gid,
                "row_no": int(self.v2_block_row.get()),
                "col_no": int(self.v2_block_col.get()),
                "reason": self.v2_block_reason.get() or "Проход",
            })
            self.v2_out.delete("1.0", "end")
            self.v2_out.insert("1.0", json.dumps(res, ensure_ascii=False, indent=2))
        except api.ApiError as e:
            messagebox.showwarning("V2 блокировка", f"{e}\n{e.payload}")
        except Exception as e:
            messagebox.showerror("V2", str(e))

    # ---------- B6 Import/Report ----------
    def _build_b6(self):
        f = self.tab_b6
        top = ttk.LabelFrame(f, text="Ф-08: Импорт набора «Зоны экспозиции» (куратор площадки)", style="Card.TLabelframe", padding=10)
        top.pack(fill="x", padx=4, pady=(4, 6))

        ttk.Label(top, text="Выставка ID:").grid(row=0, column=0, sticky="w", padx=4)
        self.b6_ex_id_var = tk.StringVar(value="1")
        ttk.Entry(top, textvariable=self.b6_ex_id_var, width=6).grid(row=0, column=1, sticky="w", padx=4)

        ttk.Label(top, text="Файл CSV:").grid(row=0, column=2, sticky="w", padx=4)
        self.b6_file_var = tk.StringVar(value="")
        ttk.Entry(top, textvariable=self.b6_file_var, width=46).grid(row=0, column=3, sticky="w", padx=4)
        ttk.Button(top, text="Выбрать файл", command=self.b6_select_file).grid(row=0, column=4, padx=4)

        bar = ttk.Frame(top)
        bar.grid(row=1, column=0, columnspan=5, sticky="w", padx=4, pady=6)
        ttk.Button(bar, text="Предварительный просмотр", command=self.b6_preview).pack(side="left", padx=(0, 6))
        ttk.Button(bar, text="Подтвердить импорт (Куратор площадки)", style="Accent.TButton", command=self.b6_confirm).pack(
            side="left", padx=6
        )
        ttk.Button(bar, text="Обновить журнал импорта", command=self.b6_load_log).pack(side="left", padx=6)

        out_card = ttk.LabelFrame(f, text="Результат импорта и журнал запусков", style="Card.TLabelframe", padding=6)
        out_card.pack(fill="both", expand=True, padx=4, pady=4)
        self.b6_out = tk.Text(out_card, height=12)
        style_text(self.b6_out)
        self.b6_out.pack(fill="both", expand=True)

        rep = ttk.LabelFrame(f, text="Ф-09: Выгрузка report.csv по коду сохранённого отбора из C", style="Card.TLabelframe", padding=10)
        rep.pack(fill="x", padx=4, pady=(4, 6))

        ttk.Label(rep, text="Код сохранённого отбора:").grid(row=0, column=0, sticky="w", padx=4)
        self.b6_filter_code_var = tk.StringVar(value="FILTER-H1")
        ttk.Entry(rep, textvariable=self.b6_filter_code_var, width=18).grid(row=0, column=1, sticky="w", padx=4)
        ttk.Button(rep, text="Выгрузить report.csv", style="Accent.TButton", command=self.b6_export_report).grid(
            row=0, column=2, padx=8
        )

    def b6_select_file(self):
        path = filedialog.askopenfilename(title="Выберите CSV файл", filetypes=[("CSV files", "*.csv"), ("All files", "*.*")])
        if path:
            self.b6_file_var.set(path)

    def b6_read_file_content(self):
        path = self.b6_file_var.get().strip()
        if not path:
            messagebox.showwarning("B6", "Выберите файл CSV")
            return None, None
        try:
            with open(path, "r", encoding="utf-8") as fp:
                content = fp.read()
            return path, content
        except Exception as e:
            messagebox.showerror("B6", f"Не удалось прочитать файл: {e}")
            return None, None

    def b6_preview(self):
        path, content = self.b6_read_file_content()
        if path is None:
            return
        try:
            res = api.import_preview({
                "filename": os.path.basename(path),
                "content": content,
                "exhibition_id": int(self.b6_ex_id_var.get()),
            })
            self.b6_out.delete("1.0", "end")
            self.b6_out.insert("1.0", json.dumps(res, ensure_ascii=False, indent=2))
        except Exception as e:
            messagebox.showerror("B6", str(e))

    def b6_confirm(self):
        path, content = self.b6_read_file_content()
        if path is None:
            return
        try:
            res = api.import_confirm({
                "command_id": new_cmd(),
                "actor": "B:curator",
                "exhibition_id": int(self.b6_ex_id_var.get()),
                "filename": os.path.basename(path),
                "content": content,
            })
            self.b6_out.delete("1.0", "end")
            self.b6_out.insert("1.0", json.dumps(res, ensure_ascii=False, indent=2))
            self.load_b1_zones()
            self.load_b1_map()
            self.load_b4_history()
        except api.ApiError as e:
            self.b6_out.delete("1.0", "end")
            self.b6_out.insert("1.0", f"Импорт отклонён: {e}\nДетали: {json.dumps(e.payload, ensure_ascii=False, indent=2)}")
            self.load_b4_history()

    def b6_load_log(self):
        try:
            res = api.import_log(50)
            self.b6_out.delete("1.0", "end")
            self.b6_out.insert("1.0", json.dumps(res, ensure_ascii=False, indent=2))
        except Exception as e:
            messagebox.showerror("B6", str(e))

    def b6_export_report(self):
        code = self.b6_filter_code_var.get().strip()
        save_path = filedialog.asksaveasfilename(
            title="Сохранить report.csv",
            defaultextension=".csv",
            initialfile="report.csv",
            filetypes=[("CSV files", "*.csv")],
        )
        if not save_path:
            return
        try:
            res = api.download_report_csv(code, save_path)
            messagebox.showinfo("B6", f"Отчёт сохранён: {res['path']} ({res['bytes']} байт)")
        except api.ApiError as e:
            messagebox.showerror("B6", str(e))


if __name__ == "__main__":
    AppB().mainloop()