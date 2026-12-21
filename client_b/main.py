import json
import uuid
import os
import tkinter as tk
from tkinter import ttk, messagebox, filedialog

from client_b import api_client as api


def new_cmd() -> str:
    return f"cmd-{uuid.uuid4().hex[:12]}"


class AppB(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("B — Редактор экспозиции (Вариант 03, V1)")
        self.geometry("1200x760")
        self.minsize(1024, 680)

        self.meta = {}
        self.current_zone_id = None
        self.current_grid_id = None
        self.selected_case_id = None
        self.selected_case_version = None

        self._build_top()
        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill="both", expand=True, padx=8, pady=8)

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
        self._build_b5()
        self._build_b6()
        self._build_diag()

        self.after(200, self.initial_load)

    # ---------- Верхняя панель контекста ----------
    def _build_top(self):
        bar = ttk.Frame(self, padding=(8, 6))
        bar.pack(fill="x")
        self.context_var = tk.StringVar(value="Контекст: загрузка…")
        ttk.Label(bar, textvariable=self.context_var, font=("Segoe UI", 10, "bold")).pack(side="left")
        ttk.Button(bar, text="Обновить контекст", command=self.initial_load).pack(side="right")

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

    # ---------- B1. Карта экспозиции ----------
    def _build_b1(self):
        f = self.tab_b1
        top = ttk.Frame(f, padding=8)
        top.pack(fill="x")

        ttk.Label(top, text="Зона:").grid(row=0, column=0, sticky="w", padx=4, pady=4)
        self.b1_zone_combo = ttk.Combobox(top, state="readonly", width=28)
        self.b1_zone_combo.grid(row=0, column=1, sticky="w", padx=4)
        self.b1_zone_combo.bind("<<ComboboxSelected>>", lambda e: self.load_b1_map())

        self.b1_free_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(top, text="Только свободные", variable=self.b1_free_var, command=self.load_b1_map).grid(
            row=0, column=2, sticky="w", padx=8
        )

        ttk.Label(top, text="Поиск (адрес / экспонент / ID):").grid(row=0, column=3, sticky="w", padx=4)
        self.b1_search_var = tk.StringVar()
        ttk.Entry(top, textvariable=self.b1_search_var, width=22).grid(row=0, column=4, padx=4)
        ttk.Button(top, text="Найти", command=self.load_b1_map).grid(row=0, column=5, padx=4)
        ttk.Button(top, text="Сбросить отбор", command=self.reset_b1_filters).grid(row=0, column=6, padx=4)

        self.b1_count_var = tk.StringVar(value="Совпадений: 0")
        ttk.Label(f, textvariable=self.b1_count_var, padding=(8, 4)).pack(anchor="w")

        cols = ("row", "col", "address", "status", "exhibitor", "assignment_id")
        self.b1_tree = ttk.Treeview(f, columns=cols, show="headings", height=18)
        for c, title, w in [
            ("row", "Ряд", 60),
            ("col", "Колонка", 70),
            ("address", "Адрес", 80),
            ("status", "Статус", 100),
            ("exhibitor", "Экспонент", 260),
            ("assignment_id", "ID назначения", 110),
        ]:
            self.b1_tree.heading(c, text=title)
            self.b1_tree.column(c, width=w, anchor="w")
        self.b1_tree.pack(fill="both", expand=True, padx=8, pady=4)
        self.b1_tree.bind("<<TreeviewSelect>>", self.on_b1_select)

        self.b1_empty_label = ttk.Label(
            f,
            text="Нет записей по текущему отбору. Измените фильтр или нажмите «Сбросить отбор».",
            foreground="#a33",
            padding=(8, 4),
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
            for cell in data["cells"]:
                ex = ""
                if cell["exhibitor_code"]:
                    ex = f"{cell['exhibitor_code']} — {cell['exhibitor_name']}"
                status = "занято" if cell["status"] == "occupied" else "свободно"
                self.b1_tree.insert(
                    "",
                    "end",
                    values=(
                        cell["row"],
                        cell["col"],
                        cell["address"],
                        status,
                        ex,
                        cell["assignment_id"] or "",
                    ),
                )
            self.b1_count_var.set(f"Совпадений: {data['matches_count']} из {data['total_count']}")
            if data["matches_count"] == 0:
                self.b1_empty_label.pack(anchor="w", padx=8, pady=4)
            else:
                self.b1_empty_label.pack_forget()
        except api.ApiError as e:
            messagebox.showerror("B1", str(e))

    def on_b1_select(self, _event=None):
        sel = self.b1_tree.selection()
        if not sel:
            return
        vals = self.b1_tree.item(sel[0], "values")
        row, col = vals[0], vals[1]
        self.set_context(
            f"зона {self.current_zone_id} / редакция {self.current_grid_id} / выбрано место ряд {row}, колонка {col} ({vals[2]})"
        )

    # ---------- B2. Разбор заявки ----------
    def _build_b2(self):
        f = self.tab_b2
        paned = ttk.PanedWindow(f, orient="horizontal")
        paned.pack(fill="both", expand=True, padx=8, pady=8)

        left = ttk.Frame(paned)
        right = ttk.Frame(paned)
        paned.add(left, weight=1)
        paned.add(right, weight=2)

        ttk.Label(left, text="Заявки из A (дела):", font=("Segoe UI", 10, "bold")).pack(anchor="w", pady=(0, 4))
        cols = ("id", "code", "exhibitor", "zone", "seats", "state", "version")
        self.b2_tree = ttk.Treeview(left, columns=cols, show="headings", height=16)
        for c, t, w in [
            ("id", "ID", 40),
            ("code", "Код дела", 90),
            ("exhibitor", "Экспонент", 140),
            ("zone", "Зона", 50),
            ("seats", "Мест", 50),
            ("state", "Статус", 90),
            ("version", "Вер.", 40),
        ]:
            self.b2_tree.heading(c, text=t)
            self.b2_tree.column(c, width=w, anchor="w")
        self.b2_tree.pack(fill="both", expand=True)
        self.b2_tree.bind("<<TreeviewSelect>>", self.on_b2_case_select)

        ttk.Button(left, text="Обновить список заявок", command=self.load_b2_cases).pack(anchor="w", pady=6)

        self.b2_header_var = tk.StringVar(value="Выберите заявку слева")
        ttk.Label(right, textvariable=self.b2_header_var, font=("Segoe UI", 10, "bold")).pack(anchor="w", pady=(0, 4))

        self.b2_info_var = tk.StringVar(value="")
        ttk.Label(right, textvariable=self.b2_info_var, justify="left").pack(anchor="w", pady=(0, 6))

        ttk.Label(right, text="План зоны и координаты (потерянные места выделены текстом «ПОТЕРЯНО»):").pack(anchor="w")
        pcols = ("address", "status", "exhibitor", "note")
        self.b2_plan_tree = ttk.Treeview(right, columns=pcols, show="headings", height=10)
        for c, t, w in [("address", "Адрес", 80), ("status", "Статус", 100), ("exhibitor", "Экспонент", 220), ("note", "Примечание", 180)]:
            self.b2_plan_tree.heading(c, text=t)
            self.b2_plan_tree.column(c, width=w, anchor="w")
        self.b2_plan_tree.pack(fill="both", expand=True, pady=4)

        actions = ttk.Frame(right)
        actions.pack(fill="x", pady=6)
        ttk.Label(actions, text="Причина возврата:").pack(side="left", padx=(0, 4))
        self.b2_reason_var = tk.StringVar(value="Нужна замена позиции: два соседних места, питание есть только у одного")
        ttk.Entry(actions, textvariable=self.b2_reason_var, width=46).pack(side="left", padx=4)
        ttk.Button(actions, text="Вернуть на исправление", command=self.return_selected_case).pack(side="left", padx=4)
        ttk.Button(actions, text="Передать в B3 (Проверка)", command=self.send_case_to_b3).pack(side="left", padx=4)

    def load_b2_cases(self):
        try:
            data = api.list_cases()
            self.b2_tree.delete(*self.b2_tree.get_children())
            for c in data["cases"]:
                self.b2_tree.insert(
                    "",
                    "end",
                    iid=str(c["id"]),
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
            for cell in plan.get("cells", []):
                note = ""
                if cell["address"] in lost:
                    note = "ПОТЕРЯНО / конфликт"
                elif cell["address"] in proposed:
                    note = "предложено"
                ex = f"{cell['exhibitor_code']} — {cell['exhibitor_name']}" if cell["exhibitor_code"] else ""
                self.b2_plan_tree.insert(
                    "",
                    "end",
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
            messagebox.showinfo(
                "B2",
                f"Заявка возвращена на исправление. Новая версия: {res['current_version']}",
            )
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

    # ---------- B3. Проверка и проведение ----------
    def _build_b3(self):
        f = self.tab_b3
        top = ttk.LabelFrame(f, text="Проверка и проведение заявки (подтверждение с повторным чтением)", padding=8)
        top.pack(fill="x", padx=8, pady=8)

        ttk.Label(top, text="ID дела:").grid(row=0, column=0, sticky="w", padx=4, pady=4)
        self.b3_case_id_var = tk.StringVar()
        ttk.Entry(top, textvariable=self.b3_case_id_var, width=8).grid(row=0, column=1, padx=4)
        ttk.Label(top, text="Версия:").grid(row=0, column=2, sticky="w", padx=4)
        self.b3_case_version_var = tk.StringVar()
        ttk.Entry(top, textvariable=self.b3_case_version_var, width=8).grid(row=0, column=3, padx=4)
        ttk.Button(top, text="Загрузить заявку", command=self.b3_load_case).grid(row=0, column=4, padx=6)
        ttk.Button(top, text="Подтвердить и назначить (Провести)", command=self.b3_approve_case).grid(
            row=0, column=5, padx=6
        )

        self.b3_case_info = tk.StringVar(value="Заявка не загружена")
        ttk.Label(top, textvariable=self.b3_case_info, padding=(4, 4)).grid(row=1, column=0, columnspan=6, sticky="w")

        manual = ttk.LabelFrame(f, text="Ручное назначение / снятие места (проверка и проведение)", padding=8)
        manual.pack(fill="x", padx=8, pady=4)

        ttk.Label(manual, text="Редакция сетки:").grid(row=0, column=0, sticky="w", padx=4)
        self.b3_grid_combo = ttk.Combobox(manual, state="readonly", width=52)
        self.b3_grid_combo.grid(row=0, column=1, columnspan=3, sticky="w", padx=4, pady=4)

        ttk.Label(manual, text="Ряд:").grid(row=1, column=0, sticky="w", padx=4)
        self.b3_row_var = tk.StringVar()
        ttk.Entry(manual, textvariable=self.b3_row_var, width=8).grid(row=1, column=1, sticky="w", padx=4)
        ttk.Label(manual, text="Колонка:").grid(row=1, column=2, sticky="w", padx=4)
        self.b3_col_var = tk.StringVar()
        ttk.Entry(manual, textvariable=self.b3_col_var, width=8).grid(row=1, column=3, sticky="w", padx=4)

        ttk.Label(manual, text="Экспонент:").grid(row=2, column=0, sticky="w", padx=4)
        self.b3_exhibitor_combo = ttk.Combobox(manual, state="readonly", width=32)
        self.b3_exhibitor_combo.grid(row=2, column=1, columnspan=2, sticky="w", padx=4, pady=4)

        ttk.Button(manual, text="Проверить блок (предпросмотр)", command=self.b3_preview_block).grid(
            row=2, column=3, padx=4, sticky="w"
        )
        ttk.Button(manual, text="Назначить", command=self.b3_manual_assign).grid(row=3, column=1, padx=4, pady=6, sticky="w")
        ttk.Button(manual, text="Снять назначение по адресу", command=self.b3_manual_release).grid(
            row=3, column=2, padx=4, pady=6, sticky="w"
        )

        repl = ttk.LabelFrame(f, text="Публикация замены после возврата из C (закрывает старый наряд C)", padding=8)
        repl.pack(fill="x", padx=8, pady=4)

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

        ttk.Label(repl, text="ID дела (необязательно):").grid(row=1, column=4, sticky="w", padx=4)
        self.b3_case_id_opt_var = tk.StringVar(value="1")
        ttk.Entry(repl, textvariable=self.b3_case_id_opt_var, width=6).grid(row=1, column=5, sticky="w", padx=4)

        ttk.Button(repl, text="Опубликовать замену и закрыть старый наряд C", command=self.b3_publish_replacement).grid(
            row=2, column=0, columnspan=6, sticky="w", padx=4, pady=6
        )

        self.b3_result_text = tk.Text(f, height=10, wrap="word")
        self.b3_result_text.pack(fill="both", expand=True, padx=8, pady=6)

        self.b3_grids = {}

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
            self.b3_result_text.insert("1.0", f"Замена опубликована, старый наряд C закрыт:\n{res}\n")
            self.load_b1_map()
            self.load_b2_cases()
            self.load_b4_history()
            self.load_diag()
        except ValueError:
            messagebox.showwarning("B3", "ID наряда, ряды, колонки и ID дела должны быть целыми числами")
        except api.ApiError as e:
            messagebox.showwarning("B3: замена", f"{e}\nДетали: {e.payload}")
            self.load_diag()

    def load_b3_revisions(self):
        try:
            data = api.list_revisions()
            self.b3_grids = {}
            vals = []
            for r in data["revisions"]:
                key = f"id={r['id']} | {r['zone_code']} | {r['orientation']} | {r['rows_count']}×{r['cols_count']} | мест {r['capacity']} | {r['status']} | ред. {r['revision_no']}"
                self.b3_grids[key] = r
                vals.append(key)
            self.b3_grid_combo["values"] = vals
            if vals:
                self.b3_grid_combo.current(0)
            exhibitors = self.meta.get("exhibitors", [])
            self.b3_exhibitor_combo["values"] = [
                f"{e['code']} — {e['name']} (id={e['id']})" for e in exhibitors
            ]
            if exhibitors:
                self.b3_exhibitor_combo.current(0)
        except api.ApiError as e:
            messagebox.showerror("B3", str(e))

    def b3_selected_grid(self):
        key = self.b3_grid_combo.get()
        return self.b3_grids.get(key)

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
                f"статус «{c['state']}», версия {c['current_version']}. "
                f"Мест: {rev.get('seats_count')}, питание: {'да' if rev.get('need_power') else 'нет'}. "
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
            self.b3_result_text.insert("1.0", f"Предпросмотр (БД не изменена):\n{res}\n")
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
            self.b3_result_text.insert("1.0", f"Назначение выполнено:\n{res}\n")
            self.load_b1_map()
            self.load_b4_history()
            self.load_diag()
        except ValueError:
            messagebox.showwarning("B3", "Ряд и колонка должны быть целыми числами")
        except api.ApiError as e:
            self.b3_result_text.delete("1.0", "end")
            self.b3_result_text.insert("1.0", f"Отказ: {e}\nДетали: {e.payload}\n")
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
            self.b3_result_text.insert("1.0", f"Назначение снято:\n{res}\n")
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
            self.b3_result_text.insert("1.0", f"Заявка проведена:\n{res}\n")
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

    # ---------- B4. История операции ----------
    def _build_b4(self):
        f = self.tab_b4
        top = ttk.Frame(f, padding=8)
        top.pack(fill="x")

        ttk.Label(top, text="Тип объекта:").pack(side="left", padx=4)
        self.b4_type_var = tk.StringVar(value="")
        ttk.Combobox(top, textvariable=self.b4_type_var, values=["", "assignment", "case_record"], width=14).pack(
            side="left", padx=4
        )
        ttk.Label(top, text="Ключ / ID:").pack(side="left", padx=4)
        self.b4_entity_var = tk.StringVar()
        ttk.Entry(top, textvariable=self.b4_entity_var, width=16).pack(side="left", padx=4)
        ttk.Label(top, text="Поиск:").pack(side="left", padx=4)
        self.b4_search_var = tk.StringVar()
        ttk.Entry(top, textvariable=self.b4_search_var, width=18).pack(side="left", padx=4)
        ttk.Button(top, text="Загрузить историю", command=self.load_b4_history).pack(side="left", padx=6)

        cols = ("event_id", "time", "actor", "entity", "action", "reason", "cmd")
        self.b4_tree = ttk.Treeview(f, columns=cols, show="headings", height=12)
        for c, t, w in [
            ("event_id", "№", 50),
            ("time", "Время", 180),
            ("actor", "Профиль", 110),
            ("entity", "Объект", 130),
            ("action", "Действие", 140),
            ("reason", "Причина", 240),
            ("cmd", "Команда", 120),
        ]:
            self.b4_tree.heading(c, text=t)
            self.b4_tree.column(c, width=w, anchor="w")
        self.b4_tree.pack(fill="both", expand=True, padx=8, pady=4)
        self.b4_tree.bind("<<TreeviewSelect>>", self.on_b4_event_select)

        ttk.Label(f, text="Основание / снимок состояния выбранного события:", font=("Segoe UI", 9, "bold")).pack(
            anchor="w", padx=8
        )
        self.b4_detail = tk.Text(f, height=9, wrap="word")
        self.b4_detail.pack(fill="x", padx=8, pady=4)

        rev_frame = ttk.LabelFrame(f, text="Архивные и текущие редакции (только просмотр, без перезаписи)", padding=6)
        rev_frame.pack(fill="x", padx=8, pady=4)
        rcols = ("id", "zone", "orient", "rows", "cols", "cap", "rev_no", "status")
        self.b4_rev_tree = ttk.Treeview(rev_frame, columns=rcols, show="headings", height=4)
        for c, t, w in [
            ("id", "ID", 40),
            ("zone", "Зона", 60),
            ("orient", "Ориентация", 90),
            ("rows", "Рядов", 60),
            ("cols", "Колонок", 70),
            ("cap", "Мест", 60),
            ("rev_no", "Редакция", 80),
            ("status", "Статус", 90),
        ]:
            self.b4_rev_tree.heading(c, text=t)
            self.b4_rev_tree.column(c, width=w, anchor="w")
        self.b4_rev_tree.pack(fill="x")
        ttk.Button(rev_frame, text="Показать план архивной редакции (в B1-представлении)", command=self.show_selected_revision).pack(
            anchor="w", pady=4
        )

    def load_b4_history(self):
        try:
            data = api.get_history(
                entity_type=self.b4_type_var.get() or None,
                entity_id=self.b4_entity_var.get().strip() or None,
                search=self.b4_search_var.get().strip() or None,
            )
            self.b4_tree.delete(*self.b4_tree.get_children())
            self._events_by_id = {}
            for ev in data["events"]:
                eid = str(ev["event_id"])
                self._events_by_id[eid] = ev
                self.b4_tree.insert(
                    "",
                    "end",
                    iid=eid,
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
            for r in revs:
                rid = str(r["id"])
                self._revs_by_id[rid] = r
                self.b4_rev_tree.insert(
                    "",
                    "end",
                    iid=rid,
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
            for cell in data["cells"]:
                ex = f"{cell['exhibitor_code']} — {cell['exhibitor_name']}" if cell["exhibitor_code"] else ""
                status = "занято" if cell["status"] == "occupied" else "свободно"
                self.b1_tree.insert(
                    "",
                    "end",
                    values=(cell["row"], cell["col"], cell["address"], status, ex, cell["assignment_id"] or ""),
                )
            self.b1_count_var.set(
                f"Просмотр редакции id={r['id']} ({r['status']}, ред. {r['revision_no']}): мест {len(data['cells'])}"
            )
            self.notebook.select(self.tab_b1)
            self.set_context(
                f"просмотр архивной/текущей редакции id={r['id']} (зона {r['zone_code']}, статус {r['status']}) — только чтение"
            )
        except api.ApiError as e:
            messagebox.showerror("B4", str(e))


        def _build_b5(self):
        f = self.tab_b5
        frame = ttk.LabelFrame(f, text="V2: предварительная схема (Ф-06), публикация и блокировки (Ф-07)", padding=8)
        frame.pack(fill="x", padx=8, pady=8)

        ttk.Label(frame, text="Зона ID:").grid(row=0, column=0, sticky="w", padx=4)
        self.v2_zone_id_var = tk.StringVar(value="1")
        ttk.Entry(frame, textvariable=self.v2_zone_id_var, width=6).grid(row=0, column=1, sticky="w", padx=4)
        ttk.Label(frame, text="Режим (auto/normal/rotated):").grid(row=0, column=2, sticky="w", padx=4)
        self.v2_mode_var = tk.StringVar(value="auto")
        ttk.Entry(frame, textvariable=self.v2_mode_var, width=10).grid(row=0, column=3, sticky="w", padx=4)

        ttk.Button(frame, text="Предварительная схема V2 (Ф-06)", command=self.v2_run_preliminary).grid(row=1, column=0, columnspan=2, sticky="w", padx=4, pady=6)
        ttk.Button(frame, text="Опубликовать план V2", command=self.v2_publish).grid(row=1, column=2, columnspan=2, sticky="w", padx=4, pady=6)

        ttk.Label(frame, text="Ряд для блокировки:").grid(row=2, column=0, sticky="w", padx=4)
        self.v2_block_row = tk.StringVar(value="1")
        ttk.Entry(frame, textvariable=self.v2_block_row, width=6).grid(row=2, column=1, sticky="w", padx=4)
        ttk.Label(frame, text="Колонка:").grid(row=2, column=2, sticky="w", padx=4)
        self.v2_block_col = tk.StringVar(value="2")
        ttk.Entry(frame, textvariable=self.v2_block_col, width=6).grid(row=2, column=3, sticky="w", padx=4)
        ttk.Label(frame, text="Причина:").grid(row=3, column=0, sticky="w", padx=4)
        self.v2_block_reason = tk.StringVar(value="Проход")
        ttk.Entry(frame, textvariable=self.v2_block_reason, width=30).grid(row=3, column=1, columnspan=3, sticky="w", padx=4)
        ttk.Button(frame, text="Заблокировать ячейку для прохода (Ф-07)", command=self.v2_block).grid(row=4, column=0, columnspan=3, sticky="w", padx=4, pady=6)

        self.v2_out = tk.Text(f, height=18, wrap="word")
        self.v2_out.pack(fill="both", expand=True, padx=8, pady=4)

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
            self.v2_out.insert("1.0", f"Отказ публикации: {e}\n{e.payload}")
        except Exception as e:
            messagebox.showerror("V2", str(e))

    def v2_block(self):
        try:
            zid = int(self.v2_zone_id_var.get())
            # берём текущую опубликованную редакцию зоны через meta/map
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

        def _build_b6(self):
        f = self.tab_b6
        top = ttk.LabelFrame(f, text="Ф-08: Импорт набора «Зоны экспозиции» (куратор площадки)", padding=8)
        top.pack(fill="x", padx=8, pady=8)

        ttk.Label(top, text="Выставка ID:").grid(row=0, column=0, sticky="w", padx=4)
        self.b6_ex_id_var = tk.StringVar(value="1")
        ttk.Entry(top, textvariable=self.b6_ex_id_var, width=6).grid(row=0, column=1, sticky="w", padx=4)

        ttk.Label(top, text="Файл:").grid(row=0, column=2, sticky="w", padx=4)
        self.b6_file_var = tk.StringVar(value="")
        ttk.Entry(top, textvariable=self.b6_file_var, width=42).grid(row=0, column=3, sticky="w", padx=4)
        ttk.Button(top, text="Выбрать файл", command=self.b6_select_file).grid(row=0, column=4, padx=4)

        ttk.Button(top, text="Предварительный просмотр", command=self.b6_preview).grid(row=1, column=0, columnspan=2, sticky="w", padx=4, pady=6)
        ttk.Button(top, text="Подтвердить импорт (Куратор площадки)", command=self.b6_confirm).grid(row=1, column=2, columnspan=2, sticky="w", padx=4, pady=6)
        ttk.Button(top, text="Обновить журнал импорта", command=self.b6_load_log).grid(row=1, column=4, padx=4, pady=6)

        self.b6_out = tk.Text(f, height=14, wrap="word")
        self.b6_out.pack(fill="both", expand=True, padx=8, pady=4)

        rep = ttk.LabelFrame(f, text="Ф-09: Сводка и выгрузка report.csv по коду отбора из C", padding=8)
        rep.pack(fill="x", padx=8, pady=8)

        ttk.Label(rep, text="Код сохранённого отбора:").grid(row=0, column=0, sticky="w", padx=4)
        self.b6_filter_code_var = tk.StringVar(value="FILTER-H1")
        ttk.Entry(rep, textvariable=self.b6_filter_code_var, width=18).grid(row=0, column=1, sticky="w", padx=4)
        ttk.Button(rep, text="Выгрузить report.csv", command=self.b6_export_report).grid(row=0, column=2, padx=6)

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
            
    # ---------- Диагностика ----------
    def _build_diag(self):
        f = self.tab_diag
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
            ttk.Label(f, text=title + ":", padding=(8, 4)).grid(row=i, column=0, sticky="w")
            var = tk.StringVar(value="…")
            self.diag_vars[key] = var
            ttk.Label(f, textvariable=var, padding=(8, 4)).grid(row=i, column=1, sticky="w")
        ttk.Button(f, text="Обновить диагностику", command=self.load_diag).grid(row=len(labels), column=0, padx=8, pady=8, sticky="w")

    def load_diag(self):
        try:
            h = api.get_health()
            d = api.get_diagnostics()
            self.diag_vars["service"].set(f"{h.get('status')} ({h.get('version')})")
            self.diag_vars["schema"].set(str(d.get("schema_version")))
            self.diag_vars["db"].set("да" if d.get("db_available") else "нет")
            self.diag_vars["last_cmd"].set(str(d.get("last_command_id") or "—"))
            self.diag_vars["last_err"].set(str(d.get("last_refusal_reason") or "—"))
            self.diag_vars["time"].set(str(d.get("checked_at")))
        except api.ApiError as e:
            self.diag_vars["service"].set(f"недоступен: {e}")


if __name__ == "__main__":
    AppB().mainloop()