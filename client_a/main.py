import json
import os
import uuid
import tkinter as tk
from tkinter import ttk, messagebox

from client_a import api_client as api

DRAFT_FILE = os.path.join(os.path.dirname(__file__), "draft.json")


def new_cmd() -> str:
    return f"cmd-a-{uuid.uuid4().hex[:12]}"


class AppA(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("A — Кабинет экспонента (Вариант 03, V1)")
        self.geometry("1180x760")
        self.minsize(1024, 680)

        self.plans = []
        self._plans_by_iid = {}
        self.current_plan = None
        self.grid_data = None
        self.anchor_cell = None
        self.selected_addresses = []
        self.cell_buttons = {}
        self.current_case = None
        self._resubmit_cmd_id = None
        self._resubmitting = False

        self.top_var = tk.StringVar(value="Профиль: Представитель компании E4 (ООО Дельта)")
        ttk.Label(self, textvariable=self.top_var, font=("Segoe UI", 10, "bold"), padding=(8, 6)).pack(anchor="w")

        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill="both", expand=True, padx=8, pady=8)

        self.tab_a1 = ttk.Frame(self.notebook)
        self.tab_a2 = ttk.Frame(self.notebook)
        self.tab_a3 = ttk.Frame(self.notebook)
        self.tab_a4 = ttk.Frame(self.notebook)

        self.notebook.add(self.tab_a1, text="A1 Планы зон")
        self.notebook.add(self.tab_a2, text="A2 Габариты и блок")
        self.notebook.add(self.tab_a3, text="A3 Пожелания")
        self.notebook.add(self.tab_a4, text="A4 Статус размещения")

        self._build_a1()
        self._build_a2()
        self._build_a3()
        self._build_a4()

        self.after(200, self.load_a1)
        self.after(300, self.load_a4_cases)

    # ---------- A1. Планы зон ----------
    def _build_a1(self):
        f = self.tab_a1
        ttk.Label(
            f,
            text="Сравнение планов зон в одной ориентации (вместимость, свободные места и ряды):",
            padding=(8, 6),
        ).pack(anchor="w")
        cols = ("zone", "size", "grid", "orientation", "capacity", "free", "free_rows")
        self.a1_tree = ttk.Treeview(f, columns=cols, show="headings", height=14)
        for c, t, w in [
            ("zone", "Зона", 80),
            ("size", "Размер, м", 110),
            ("grid", "Редакция", 80),
            ("orientation", "Ориентация", 100),
            ("capacity", "Вместимость", 100),
            ("free", "Свободно", 90),
            ("free_rows", "Свободные ряды", 260),
        ]:
            self.a1_tree.heading(c, text=t)
            self.a1_tree.column(c, width=w, anchor="w")
        self.a1_tree.pack(fill="both", expand=True, padx=8, pady=4)
        self.a1_tree.bind("<<TreeviewSelect>>", self.on_a1_select)
        ttk.Button(f, text="Обновить планы зон", command=self.load_a1).pack(anchor="w", padx=8, pady=6)

    def load_a1(self):
        try:
            data = api.get_zones_plans()
            self.plans = data["plans"]
            self.a1_tree.delete(*self.a1_tree.get_children())
            self._plans_by_iid = {}
            for p in self.plans:
                iid = str(p["zone_id"])
                self._plans_by_iid[iid] = p
                fr = ", ".join(f"ряд {r['row']} ({r['free_count']} св.)" for r in p["free_rows"]) or "нет"
                self.a1_tree.insert(
                    "",
                    "end",
                    iid=iid,
                    values=(
                        p["zone_code"],
                        f"{p['width_m']}×{p['depth_m']}",
                        p["grid_revision_id"],
                        p["orientation"],
                        p["capacity"],
                        p["free_count"],
                        fr,
                    ),
                )
            if self.plans and not self.a1_tree.selection():
                self.a1_tree.selection_set(str(self.plans[0]["zone_id"]))
                self.on_a1_select()
        except api.ApiError as e:
            messagebox.showerror("A1", str(e))

    def on_a1_select(self, _event=None):
        sel = self.a1_tree.selection()
        if not sel:
            return
        self.current_plan = self._plans_by_iid.get(sel[0])
        if self.current_plan:
            self.top_var.set(
                f"Профиль: E4 | Выбрана зона {self.current_plan['zone_code']} "
                f"(редакция {self.current_plan['grid_revision_id']}, свободно {self.current_plan['free_count']})"
            )

    # ---------- A2. Габариты и интерактивный выбор блока ----------
    def _build_a2(self):
        f = self.tab_a2
        top = ttk.Frame(f, padding=8)
        top.pack(fill="x")

        ttk.Label(top, text="Число мест:").pack(side="left", padx=4)
        self.a2_seats_var = tk.IntVar(value=2)
        ttk.Spinbox(top, from_=1, to=10, textvariable=self.a2_seats_var, width=6).pack(side="left", padx=4)

        self.a2_power_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(top, text="Требуется питание", variable=self.a2_power_var).pack(side="left", padx=8)

        ttk.Button(top, text="Проверить два блока", command=self.a2_check_blocks).pack(side="left", padx=6)
        ttk.Button(top, text="Сбросить выбор первой ячейки (Ф-11)", command=self.a2_cancel_first).pack(side="left", padx=6)

        self.a2_blocks_info = tk.StringVar(value="Нажмите «Проверить два блока»")
        ttk.Label(f, textvariable=self.a2_blocks_info, padding=(8, 4), justify="left").pack(anchor="w")

        self.a2_grid_frame = ttk.Frame(f, padding=8)
        self.a2_grid_frame.pack(fill="both", expand=True, padx=8, pady=4)

        self.a2_status = tk.StringVar(
            value="Выберите первую ячейку мышью или клавишами-стрелками; повторный клик по первой ячейке отменяет её выбор и пересчитывает допустимые соседние места."
        )
        ttk.Label(f, textvariable=self.a2_status, padding=(8, 4), foreground="#224488").pack(anchor="w")

        ttk.Button(f, text="Передать выбор в A3 (Пожелания)", command=self.a2_to_a3).pack(anchor="w", padx=8, pady=6)

    def a2_check_blocks(self):
        if not self.current_plan:
            messagebox.showwarning("A2", "Сначала выберите зону на вкладке A1")
            return
        try:
            data = api.get_zone_blocks(
                self.current_plan["zone_id"], self.a2_seats_var.get(), self.a2_power_var.get()
            )
            self.grid_data = data
            mb = data["main_block"]
            bb = data["backup_block"]
            self.a2_blocks_info.set(
                f"Основной блок: {mb.get('addresses') if mb.get('found') else mb.get('reason')} "
                f"(питание: {'ок' if mb.get('power_available') else 'не хватает: ' + str(mb.get('missing_power_addresses'))}). "
                f"Запасной блок: {bb.get('addresses') if bb.get('found') else bb.get('reason')}. "
                f"Точка питания в каждом ряду: колонка {data['power_point_col']}."
            )
            self.anchor_cell = None
            self.selected_addresses = []
            self.render_grid()
        except api.ApiError as e:
            messagebox.showerror("A2", str(e))

    def render_grid(self):
        for w in self.a2_grid_frame.winfo_children():
            w.destroy()
        if not self.grid_data:
            return
        grid = self.grid_data["grid"]
        rows = grid["rows_count"]
        cols = grid["cols_count"]
        cells_map = {(c["row"], c["col"]): c for c in self.grid_data["cells"]}
        self.cell_buttons = {}
        for r in range(1, rows + 1):
            for c in range(1, cols + 1):
                cell = cells_map.get((r, c), {})
                addr = f"{r}-{c}"
                ex = cell.get("exhibitor_code") or ""
                pwr = "⚡" if cell.get("has_power") else "—"
                text = f"{addr}\n{pwr}" + (f"\n{ex}" if ex else "\nсвободно")
                btn = tk.Button(
                    self.a2_grid_frame,
                    text=text,
                    width=14,
                    height=4,
                    command=lambda rr=r, cc=c: self.on_cell_click(rr, cc),
                )
                btn.grid(row=r, column=c, padx=4, pady=4)
                self.cell_buttons[(r, c)] = btn
        self.a2_grid_frame.focus_set()
        self.a2_grid_frame.bind("<Right>", lambda e: self.on_arrow(0, 1))
        self.a2_grid_frame.bind("<Left>", lambda e: self.on_arrow(0, -1))
        self.a2_grid_frame.bind("<Up>", lambda e: self.on_arrow(-1, 0))
        self.a2_grid_frame.bind("<Down>", lambda e: self.on_arrow(1, 0))
        self.a2_grid_frame.bind("<BackSpace>", lambda e: self.a2_cancel_first())
        self.a2_grid_frame.bind("<Escape>", lambda e: self.a2_cancel_first())
        self.highlight_grid()

    def cell_free(self, r, c):
        if not self.grid_data:
            return False
        for cell in self.grid_data["cells"]:
            if cell["row"] == r and cell["col"] == c:
                return cell["status"] == "free"
        return False

    def allowed_neighbors_text(self, r, c):
        neighbors = []
        for dr, dc in [(-1, 0), (1, 0), (0, -1), (0, 1)]:
            nr, nc = r + dr, c + dc
            if self.cell_free(nr, nc):
                neighbors.append(f"{nr}-{nc}")
        return ", ".join(neighbors) if neighbors else "свободных соседних мест нет"

    def on_cell_click(self, r, c):
        if not self.grid_data:
            return
        if not self.cell_free(r, c):
            messagebox.showwarning("A2", f"Место {r}-{c} занято")
            return
        if self.anchor_cell is None:
            self.anchor_cell = (r, c)
            self.selected_addresses = [f"{r}-{c}"]
            self.a2_status.set(
                f"Первая ячейка {r}-{c} выбрана. Допустимые соседние места: {self.allowed_neighbors_text(r, c)}."
            )
        elif self.anchor_cell == (r, c):
            self.anchor_cell = None
            self.selected_addresses = []
            self.a2_status.set(
                f"Выбор первой ячейки {r}-{c} отменён. Допустимые соседние места пересчитаны: {self.allowed_neighbors_text(r, c)}."
            )
        else:
            ar, ac = self.anchor_cell
            if r == ar:
                cols = list(range(min(ac, c), max(ac, c) + 1))
                if all(self.cell_free(ar, cc) for cc in cols):
                    self.selected_addresses = [f"{ar}-{cc}" for cc in cols]
                    self.a2_status.set(f"Выбран непрерывный блок: {', '.join(self.selected_addresses)}")
                else:
                    self.a2_status.set("Между первой и выбранной ячейкой есть занятое место — блок не непрерывен.")
            elif ac == c:
                rows = list(range(min(ar, r), max(ar, r) + 1))
                if all(self.cell_free(rr, ac) for rr in rows):
                    self.selected_addresses = [f"{rr}-{ac}" for rr in rows]
                    self.a2_status.set(f"Выбран непрерывный блок: {', '.join(self.selected_addresses)}")
                else:
                    self.a2_status.set("Между первой и выбранной ячейкой есть занятое место — блок не непрерывен.")
            else:
                self.a2_status.set("Непрерывный блок должен идти по одному ряду или колонке без занятых ячеек.")
        self.highlight_grid()

    def on_arrow(self, dr, dc):
        if not self.grid_data:
            return
        if self.anchor_cell is None:
            self.anchor_cell = (1, 1)
            self.selected_addresses = ["1-1"] if self.cell_free(1, 1) else []
            self.a2_status.set(f"Первая ячейка 1-1. Допустимые соседние места: {self.allowed_neighbors_text(1, 1)}.")
            self.highlight_grid()
            return
        ar, ac = self.anchor_cell
        if self.selected_addresses:
            last = self.selected_addresses[-1].split("-")
            lr, lc = int(last[0]), int(last[1])
        else:
            lr, lc = ar, ac
        nr, nc = lr + dr, lc + dc
        if 1 <= nr <= self.grid_data["grid"]["rows_count"] and 1 <= nc <= self.grid_data["grid"]["cols_count"]:
            if self.cell_free(nr, nc):
                if nr == ar:
                    cols = list(range(min(ac, nc), max(ac, nc) + 1))
                    self.selected_addresses = [f"{ar}-{cc}" for cc in cols]
                elif nc == ac:
                    rows = list(range(min(ar, nr), max(ar, nr) + 1))
                    self.selected_addresses = [f"{rr}-{ac}" for rr in rows]
                else:
                    self.anchor_cell = (nr, nc)
                    self.selected_addresses = [f"{nr}-{nc}"]
        self.highlight_grid()

    def a2_cancel_first(self):
        if not self.anchor_cell:
            self.a2_status.set("Первая ячейка не выбрана.")
            return
        r, c = self.anchor_cell
        self.anchor_cell = None
        self.selected_addresses = []
        self.a2_status.set(
            f"Первая ячейка {r}-{c} отменена. Допустимые соседние места пересчитаны: {self.allowed_neighbors_text(r, c)}."
        )
        self.highlight_grid()

    def highlight_grid(self):
        if not self.grid_data:
            return
        selected = set(self.selected_addresses)
        for (r, c), btn in self.cell_buttons.items():
            addr = f"{r}-{c}"
            if addr in selected:
                btn.config(bg="#b8e0b8")
            elif self.cell_free(r, c):
                btn.config(bg="#ffffff")
            else:
                btn.config(bg="#dddddd")

    def a2_to_a3(self):
        if not self.selected_addresses:
            messagebox.showwarning("A2", "Выберите блок мест на схеме")
            return
        self.a3_selected_var.set(", ".join(self.selected_addresses))
        self.notebook.select(self.tab_a3)

    # ---------- A3. Пожелания ----------
    def _build_a3(self):
        f = self.tab_a3
        box = ttk.LabelFrame(f, text="Пожелания экспонента (основной и запасной ряд)", padding=12)
        box.pack(fill="x", padx=8, pady=8)

        ttk.Label(box, text="Выбранный блок:").grid(row=0, column=0, sticky="w", padx=4, pady=4)
        self.a3_selected_var = tk.StringVar(value="не выбран")
        ttk.Label(box, textvariable=self.a3_selected_var).grid(row=0, column=1, sticky="w", padx=4)

        ttk.Label(box, text="Основной ряд:").grid(row=1, column=0, sticky="w", padx=4, pady=4)
        self.a3_main_row_var = tk.StringVar(value="2")
        ttk.Entry(box, textvariable=self.a3_main_row_var, width=8).grid(row=1, column=1, sticky="w", padx=4)
        ttk.Label(box, text="Отложить отправку до (необяз., ISO):").grid(row=3, column=0, sticky="w", padx=4)

        ttk.Label(box, text="Запасной ряд:").grid(row=2, column=0, sticky="w", padx=4, pady=4)
        self.a3_backup_row_var = tk.StringVar(value="3")
        ttk.Entry(box, textvariable=self.a3_backup_row_var, width=8).grid(row=2, column=1, sticky="w", padx=4)

        ttk.Button(box, text="Сохранить черновик локально (Ф-13)", command=self.save_local_draft).grid(
            row=3, column=0, columnspan=2, sticky="w", padx=4, pady=8
        )
        ttk.Button(box, text="Отправить заявку в B (Ф-12)", command=self.submit_new_case).grid(
            row=4, column=0, columnspan=2, sticky="w", padx=4, pady=4
        )

        self.a3_msg = tk.StringVar(value="")
        ttk.Label(f, textvariable=self.a3_msg, padding=(8, 6), foreground="#224488").pack(anchor="w")

        self.a3_scheduled_var = tk.StringVar(value="")
        ttk.Entry(box, textvariable=self.a3_scheduled_var, width=24).grid(row=3, column=1, sticky="w", padx=4)

    def save_local_draft(self):
        if not self.current_plan:
            messagebox.showwarning("A3", "Сначала выберите зону в A1")
            return
        draft = {
            "zone_id": self.current_plan["zone_id"],
            "zone_code": self.current_plan["zone_code"],
            "seats_count": self.a2_seats_var.get(),
            "need_power": self.a2_power_var.get(),
            "preferred_row": self.a3_main_row_var.get(),
            "backup_row": self.a3_backup_row_var.get(),
            "addresses": self.selected_addresses,
        }
        with open(DRAFT_FILE, "w", encoding="utf-8") as fp:
            json.dump(draft, fp, ensure_ascii=False, indent=2)
        self.a3_msg.set(f"Черновик сохранён локально: {DRAFT_FILE}")

    def submit_new_case(self):
        if not self.current_plan:
            messagebox.showwarning("A3", "Сначала выберите зону в A1")
            return
        positions = [
            {
                "zone_id": self.current_plan["zone_id"],
                "zone_code": self.current_plan["zone_code"],
                "seats_count": self.a2_seats_var.get(),
                "need_power": self.a2_power_var.get(),
                "preferred_row": int(self.a3_main_row_var.get() or 1),
                "backup_row": int(self.a3_backup_row_var.get() or 1),
                "addresses": self.selected_addresses,
            }
        ]
        payload = {
            "scheduled_for": self.a3_scheduled_var.get().strip() or None
            "command_id": new_cmd(),
            "author": "A:E4",
            "exhibitor_code": "E4",
            "positions": positions,
        }
        try:
            res = api.create_case(payload)
            self.a3_msg.set(
                f"Заявка {res['case_code']} (id={res['caseId']}) отправлена в B, версия {res['version']}, статус {res['state']}."
            )
            self.load_a4_cases()
            self.notebook.select(self.tab_a4)
        except api.ApiError as e:
            messagebox.showerror("A3", str(e))

    # ---------- A4. Статус размещения ----------
    def _build_a4(self):
        f = self.tab_a4
        top = ttk.Frame(f, padding=8)
        top.pack(fill="x")
        ttk.Label(top, text="Мои заявки (E4):").pack(side="left")
        ttk.Button(top, text="Обновить статус", command=self.load_a4_cases).pack(side="right")
        ttk.Button(actions, text="Сравнить ред. 1 и 2", command=self.a4_compare).pack(side="left", padx=4)
        a4_compare
        
        self.a4_tree = ttk.Treeview(
            f, columns=("id", "code", "zone", "seats", "power", "state", "version"), show="headings", height=7
        )
        for c, t, w in [
            ("id", "ID", 45),
            ("code", "Код", 90),
            ("zone", "Зона", 60),
            ("seats", "Мест", 50),
            ("power", "Питание", 70),
            ("state", "Статус", 90),
            ("version", "Версия", 60),
        ]:
            self.a4_tree.heading(c, text=t)
            self.a4_tree.column(c, width=w, anchor="w")
        self.a4_tree.pack(fill="x", padx=8, pady=4)
        self.a4_tree.bind("<<TreeviewSelect>>", self.on_a4_select)

        self.a4_detail = tk.Text(f, height=13, wrap="word")
        self.a4_detail.pack(fill="both", expand=True, padx=8, pady=4)

        actions = ttk.Frame(f, padding=8)
        actions.pack(fill="x")

        ttk.Label(actions, text="Ряд для исправления:").pack(side="left", padx=4)
        self.a4_revision_row = tk.StringVar(value="3")
        ttk.Entry(actions, textvariable=self.a4_revision_row, width=5).pack(side="left", padx=2)

        ttk.Label(actions, text="Колонки через запятую:").pack(side="left", padx=4)
        self.a4_revision_cols = tk.StringVar(value="1,2")
        ttk.Entry(actions, textvariable=self.a4_revision_cols, width=10).pack(side="left", padx=2)

        self.a4_rev_btn = ttk.Button(
            actions, text="Отправить исправление (новая редакция, Ф-13)", command=self.a4_resubmit
        )
        self.a4_rev_btn.pack(side="left", padx=6)
        ttk.Button(actions, text="Принять замену", command=lambda: self.a4_reply_replacement("accept")).pack(
            side="left", padx=4
        )
        ttk.Button(actions, text="Отклонить замену", command=lambda: self.a4_reply_replacement("decline")).pack(
            side="left", padx=4
        )

    def load_a4_cases(self):
        try:
            data = api.list_my_cases("E4")
            self.a4_tree.delete(*self.a4_tree.get_children())
            for c in data["cases"]:
                self.a4_tree.insert(
                    "",
                    "end",
                    iid=str(c["id"]),
                    values=(
                        c["id"],
                        c["case_code"],
                        c["zone_code"],
                        c.get("seats_count") or "",
                        "да" if c.get("need_power") else "нет",
                        c["state"],
                        c["current_version"],
                    ),
                )
        except api.ApiError as e:
            messagebox.showerror("A4", str(e))

    def on_a4_select(self, _event=None):
        sel = self.a4_tree.selection()
        if not sel:
            return
        cid = int(sel[0])
        try:
            d = api.get_case(cid)
            self.current_case = d
            c = d["case_record"]
            lines = [
                f"Дело {c['case_code']} (id={c['id']}), зона {c['zone_code']}, статус «{c['state']}», версия {c['current_version']}.",
                f"Закреплённые адреса: {[a['address'] for a in d['assigned_addresses']] or 'пока нет'}",
                f"Последний возврат из B: {d['last_return']['reason'] if d['last_return'] else 'нет'}",
                f"Изменённые поля при исправлении: {d['changed_fields'] or 'нет'}",
                "",
                "История редакций (прежние отправки сохраняются):",
            ]
            for r in d["revisions"]:
                lines.append(
                    f"  ред. {r['version_no']}: мест={r['seats_count']}, питание={r['need_power']}, "
                    f"осн.ряд={r['preferred_row']}, зап.ряд={r['backup_row']}, created={r['created_at']}"
                )
            self.a4_detail.delete("1.0", "end")
            self.a4_detail.insert("1.0", "\n".join(lines))
        except api.ApiError as e:
            messagebox.showerror("A4", str(e))

    def a4_resubmit(self):
        if not self.current_case:
            messagebox.showwarning("A4", "Выберите заявку")
            return
        if self._resubmitting:
            return
        self._resubmitting = True
        self.a4_rev_btn.config(state="disabled")
        try:
            c = self.current_case["case_record"]
            try:
                row = int(self.a4_revision_row.get())
                cols = [int(x.strip()) for x in self.a4_revision_cols.get().split(",") if x.strip()]
            except ValueError:
                messagebox.showwarning("A4", "Ряд и колонки должны быть целыми числами через запятую")
                return
            addresses = [f"{row}-{col}" for col in cols]
            payload = {
                "command_id": self._resubmit_cmd_id or new_cmd(),
                "author": "A:E4",
                "expected_version": c["current_version"],
                "positions": [
                    {
                        "zone_id": c["zone_id"],
                        "zone_code": c["zone_code"],
                        "seats_count": len(cols),
                        "need_power": True,
                        "preferred_row": row,
                        "backup_row": row,
                        "addresses": addresses,
                    }
                ],
                "changed_fields": ["preferred_row", "addresses", "seats_count"],
            }
            self._resubmit_cmd_id = payload["command_id"]
            res = api.submit_revision(c["id"], payload)
            self.a4_detail.insert(
                "end",
                f"\n\nИсправление отправлено: версия {res['version']}, редакция {res['revision_no']}, статус {res['state']}.",
            )
            self._resubmit_cmd_id = None
            self.load_a4_cases()
        except api.ApiError as e:
            messagebox.showerror("A4", str(e))
        finally:
            self._resubmitting = False
            self.a4_rev_btn.config(state="normal")

    def a4_reply_replacement(self, decision: str):
        if not self.current_case:
            messagebox.showwarning("A4", "Выберите заявку")
            return
        c = self.current_case["case_record"]
        try:
            res = api.replacement_response(
                c["id"],
                {
                    "command_id": new_cmd(),
                    "author": "A:E4",
                    "expected_version": c["current_version"],
                    "decision": decision,
                    "comment": "Ответ из A4",
                },
            )
            self.a4_detail.insert(
                "end",
                f"\n\nОтвет на замену «{decision}» принят: версия {res['version']}, статус {res['state']}.",
            )
            self.load_a4_cases()
        except api.ApiError as e:
            messagebox.showerror("A4", str(e))


if __name__ == "__main__":
    AppA().mainloop()