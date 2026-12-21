import uuid
import tkinter as tk
from tkinter import ttk, messagebox

from client_c import api_client as api


def new_cmd() -> str:
    return f"cmd-c-{uuid.uuid4().hex[:12]}"


class AppC(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("C — Бюро монтажа (Вариант 03, V1)")
        self.geometry("1200x780")
        self.minsize(1024, 680)

        self.orders = []
        self._orders_by_iid = {}
        self.current_order = None
        self.current_plan = None
        self.cell_widgets = {}

        self.top_var = tk.StringVar(value="Профиль: Монтажник (C)")
        ttk.Label(self, textvariable=self.top_var, font=("Segoe UI", 10, "bold"), padding=(8, 6)).pack(anchor="w")

        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill="both", expand=True, padx=8, pady=8)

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

    # ---------- C1. План обхода ----------
    def _build_c1(self):
        f = self.tab_c1
        top = ttk.Frame(f, padding=8)
        top.pack(fill="x")
        ttk.Label(top, text="Наряд:").pack(side="left", padx=4)
        self.c1_order_combo = ttk.Combobox(top, state="readonly", width=64)
        self.c1_order_combo.pack(side="left", padx=4)
        self.c1_order_combo.bind("<<ComboboxSelected>>", lambda e: self.c1_load_plan())
        ttk.Button(top, text="Обновить наряды", command=self.load_orders).pack(side="left", padx=6)
        ttk.Button(top, text="Загрузить план обхода", command=self.c1_load_plan).pack(side="left", padx=6)

        self.c1_context_var = tk.StringVar(value="Выберите наряд")
        ttk.Label(f, textvariable=self.c1_context_var, padding=(8, 4), foreground="#224488").pack(anchor="w")

        self.c1_grid_frame = ttk.LabelFrame(f, text="Схема зала: порядок обхода, точки питания и закрытые позиции", padding=8)
        self.c1_grid_frame.pack(fill="x", padx=8, pady=4)

        self.c1_route_text = tk.Text(f, height=10, wrap="word")
        self.c1_route_text.pack(fill="both", expand=True, padx=8, pady=4)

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
                    f"Наряд id={o['id']} | зона {o['zone_code']} | редакция grid={o['grid_revision_id']} "
                    f"(ред.{o['revision_no']}, {o['orientation']}, {o['rows_count']}×{o['cols_count']}) | "
                    f"статус {o['status']} | занято {o['occupied_count']}, подтв. {o['confirmed_count']}, без питания {o['no_power_count']}"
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
                f"Зона {od['zone_code']} | наряд id={od['id']} | основание grid={plan['basis_version']} | "
                f"статус наряда: {od['status']} ({edit_text})"
            )
            self.top_var.set(
                f"Профиль: Монтажник (C) | Зона {od['zone_code']} | Наряд {od['id']} | {od['status']}"
            )
            self.render_c1_grid(plan)
            self.c1_route_text.delete("1.0", "end")
            self.c1_route_text.insert(
                "1.0",
                f"Текстовое представление маршрута обхода (чередование направления по рядам):\n"
                f"{plan['route_text']}\n\n"
                f"Точка питания в V1: колонка {plan['power_point_col']} в каждом ряду.\n"
                f"Закрытые позиции (нет питания или возврат без питания): "
                f"{[c['address'] for c in plan['cells'] if c['is_closed_position']] or 'нет'}\n"
                f"Статус правок: {'разрешены' if plan['editable'] else 'заблокированы (наряд закрыт)'}"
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
                if cell["status"] == "occupied":
                    route = cell.get("route_index")
                    ex = cell.get("exhibitor_code") or ""
                    pwr = "⚡" if cell.get("has_power") else "нет⚡"
                    status_parts = [f"#{route}", addr, pwr, ex]
                    if cell.get("result_decision"):
                        status_parts.append(cell["result_decision"])
                    if cell.get("is_closed_position"):
                        status_parts.append("ЗАКРЫТО")
                else:
                    status_parts = [addr, "свободно"]
                text = "\n".join(status_parts)
                bg = "#ffffff"
                if cell["status"] != "occupied":
                    bg = "#eeeeee"
                elif cell.get("is_closed_position") or cell.get("result_decision") == "no_power":
                    bg = "#f5c2c2"
                elif cell.get("result_decision") == "confirmed":
                    bg = "#c2e5c2"
                elif cell.get("has_power") and cell.get("needs_power"):
                    bg = "#fff4c2"
                lbl = tk.Label(
                    self.c1_grid_frame,
                    text=text,
                    width=16,
                    height=4,
                    relief="groove",
                    bg=bg,
                    justify="center",
                )
                lbl.grid(row=r, column=c, padx=4, pady=4)
                self.cell_widgets[(r, c)] = lbl

    # ---------- C2. Наряд на сборку ----------
    def _build_c2(self):
        f = self.tab_c2
        top = ttk.LabelFrame(f, text="Подтверждение монтажа по адресу (площадь и питание)", padding=8)
        top.pack(fill="x", padx=8, pady=8)

        ttk.Label(top, text="Занятый адрес:").grid(row=0, column=0, sticky="w", padx=4, pady=4)
        self.c2_address_combo = ttk.Combobox(top, state="readonly", width=36)
        self.c2_address_combo.grid(row=0, column=1, columnspan=2, sticky="w", padx=4)

        ttk.Label(top, text="Комментарий:").grid(row=1, column=0, sticky="w", padx=4)
        self.c2_comment_var = tk.StringVar(value="Площадь и питание проверены")
        ttk.Entry(top, textvariable=self.c2_comment_var, width=46).grid(row=1, column=1, columnspan=2, sticky="w", padx=4)

        ttk.Button(top, text="Подтвердить монтаж", command=self.c2_confirm).grid(row=2, column=0, sticky="w", padx=4, pady=6)
        ttk.Button(top, text="Проверить: вернуть без питания (в C3)", command=self.c2_to_c3).grid(row=2, column=1, sticky="w", padx=4, pady=6)

        self.c2_info_var = tk.StringVar(value="Выберите адрес")
        ttk.Label(f, textvariable=self.c2_info_var, padding=(8, 4), justify="left").pack(anchor="w")

        self.c2_result_text = tk.Text(f, height=12, wrap="word")
        self.c2_result_text.pack(fill="both", expand=True, padx=8, pady=4)

    def refresh_addresses_for_selected_order(self):
        if not self.current_plan:
            return
        occupied = [c for c in self.current_plan["cells"] if c["status"] == "occupied"]
        vals = []
        self._c2_cells_by_key = {}
        for c in occupied:
            key = (
                f"{c['address']} | {c['exhibitor_code']} {c['exhibitor_name']} | "
                f"питание: {'есть' if c['has_power'] else 'нет'} | "
                f"нужно: {'да' if c['needs_power'] else 'нет'} | "
                f"решение: {c['result_decision'] or 'нет'}"
            )
            self._c2_cells_by_key[key] = c
            vals.append(key)
        self.c2_address_combo["values"] = vals
        if vals and self.c2_address_combo.current() < 0:
            self.c2_address_combo.current(0)
        self.c2_info_var.set(
            f"Текущий наряд id={self.current_order['id']}, статус {self.current_order['status']}. "
            f"Правки {'разрешены' if self.current_plan['editable'] else 'ЗАПРЕЩЕНЫ: наряд закрыт'}."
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
            self.refresh_addresses_for_selected_order()
        except api.ApiError as e:
            self.c2_result_text.delete("1.0", "end")
            self.c2_result_text.insert(
                "1.0",
                f"Отказ подтверждения: {e}\nДетали: {e.payload}\n"
                f"Если у адреса нет питания, используйте вкладку C3 «Вернуть место без питания»."
            )

    def c2_to_c3(self):
        key = self.c2_address_combo.get()
        if key:
            self.c3_address_combo.set(key)
        self.notebook.select(self.tab_c3)

    # ---------- C3. Замечания ----------
    def _build_c3(self):
        f = self.tab_c3
        top = ttk.LabelFrame(f, text="Замечания: вернуть место без питания", padding=8)
        top.pack(fill="x", padx=8, pady=8)

        ttk.Label(top, text="Адрес:").grid(row=0, column=0, sticky="w", padx=4)
        self.c3_address_combo = ttk.Combobox(top, state="readonly", width=46)
        self.c3_address_combo.grid(row=0, column=1, columnspan=2, sticky="w", padx=4)

        ttk.Label(top, text="Причина / замечание:").grid(row=1, column=0, sticky="w", padx=4)
        self.c3_comment_var = tk.StringVar(value="Точка питания недоступна")
        ttk.Entry(top, textvariable=self.c3_comment_var, width=50).grid(row=1, column=1, columnspan=2, sticky="w", padx=4)

        ttk.Button(top, text="Вернуть место без питания в B", command=self.c3_return_no_power).grid(
            row=2, column=0, columnspan=2, sticky="w", padx=4, pady=6
        )

        self.c3_overlay_var = tk.StringVar(value="")
        ttk.Label(f, textvariable=self.c3_overlay_var, padding=(8, 4), foreground="#224488").pack(anchor="w")

        self.c3_result_text = tk.Text(f, height=12, wrap="word")
        self.c3_result_text.pack(fill="both", expand=True, padx=8, pady=4)

    def refresh_c3_overlay(self):
        if not self.current_plan:
            self.c3_overlay_var.set("")
            return
        route = self.current_plan["route_order"]
        closed = [c["address"] for c in self.current_plan["cells"] if c["is_closed_position"]]
        self.c3_overlay_var.set(
            f"Короткий путь (маршрут обхода): {route or 'нет'}. "
            f"Фактически закрытые позиции: {closed or 'нет'}. "
            f"Правки: {'разрешены' if self.current_plan['editable'] else 'заблокированы'}."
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
                f"Координаты и решение отправлены в B; ожидайте публикацию замены."
            )
            self.c1_load_plan()
            self.refresh_addresses_for_selected_order()
            self.refresh_c3_overlay()
        except api.ApiError as e:
            messagebox.showerror("C3", str(e))

    # ---------- C4. Сданные зоны ----------
    def _build_c4(self):
        f = self.tab_c4
        top = ttk.Frame(f, padding=8)
        top.pack(fill="x")
        self.c4_only_decision_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(top, text="Только зоны с адресами, требующими решения", variable=self.c4_only_decision_var).pack(side="left", padx=4)
        ttk.Label(top, text="Зона:").pack(side="left", padx=4)
        self.c4_zone_filter_var = tk.StringVar(value="")
        ttk.Entry(top, textvariable=self.c4_zone_filter_var, width=8).pack(side="left", padx=4)
        ttk.Button(top, text="Обновить сводку", command=self.load_c4).pack(side="left", padx=4)

        ttk.Label(top, text="Код отбора:").pack(side="left", padx=8)
        self.c4_filter_code_var = tk.StringVar(value="FILTER-H1")
        ttk.Entry(top, textvariable=self.c4_filter_code_var, width=14).pack(side="left", padx=4)
        ttk.Button(top, text="Сохранить отбор", command=self.c4_save_filter).pack(side="left", padx=4)

        self.c4_summary_var = tk.StringVar(value="Нажмите «Обновить сводку»")
        ttk.Label(f, textvariable=self.c4_summary_var, padding=(8, 4), justify="left").pack(anchor="w")

        cols = ("zone", "order_id", "order_status", "occupied", "confirmed", "no_power", "blocking", "accepted")
        self.c4_tree = ttk.Treeview(f, columns=cols, show="headings", height=8)
        for c, t, w in [
            ("zone", "Зона", 60),
            ("order_id", "Наряд", 60),
            ("order_status", "Статус наряда", 100),
            ("occupied", "Занято", 70),
            ("confirmed", "Подтв.", 70),
            ("no_power", "Без питания", 90),
            ("blocking", "Мешающие адреса", 220),
            ("accepted", "Сдано", 70),
        ]:
            self.c4_tree.heading(c, text=t)
            self.c4_tree.column(c, width=w, anchor="w")
        self.c4_tree.pack(fill="both", expand=True, padx=8, pady=4)
        self.c4_tree.bind("<<TreeviewSelect>>", self.on_c4_zone_select)

        ttk.Label(f, text="Первичные строки выбранной зоны (адреса, требующие решения):").pack(anchor="w", padx=8)
        self.c4_details_tree = ttk.Treeview(
            f, columns=("address", "exhibitor", "needs_power", "has_power", "decision"), show="headings", height=6
        )
        for c, t, w in [
            ("address", "Адрес", 80),
            ("exhibitor", "Экспонент", 200),
            ("needs_power", "Нужно питание", 100),
            ("has_power", "Есть питание", 100),
            ("decision", "Решение C", 100),
        ]:
            self.c4_details_tree.heading(c, text=t)
            self.c4_details_tree.column(c, width=w, anchor="w")
        self.c4_details_tree.pack(fill="x", padx=8, pady=4)

        self.c4_summary_text = tk.Text(f, height=6, wrap="word")
        self.c4_summary_text.pack(fill="x", padx=8, pady=4)
        self._c4_summary_by_zone = {}
        self._c4_snapshot_id = ""

    def on_c4_zone_select(self, _event=None):
        sel = self.c4_tree.selection()
        if not sel:
            return
        zcode = self.c4_tree.item(sel[0], "values")[0]
        zdata = self._c4_summary_by_zone.get(zcode)
        self.c4_details_tree.delete(*self.c4_details_tree.get_children())
        if not zdata:
            return
        for d in zdata.get("decision_details", []):
            self.c4_details_tree.insert(
                "",
                "end",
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
            messagebox.showinfo("C4", f"Отбор сохранён под кодом {res['code']}. Теперь его можно загрузить в B для report.csv.")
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
            for z in handed:
                if self.c4_zone_filter_var.get().strip() and z["zone_code"] != self.c4_zone_filter_var.get().strip():
                    continue
                if self.c4_only_decision_var.get() and not z["blocking_addresses"]:
                    continue
                self.c4_tree.insert(
                    "",
                    "end",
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
            self.c4_summary_var.set(
                f"Снимок {self._c4_snapshot_id} | строк в сводке: {len(summary)}"
            )
            self.c4_summary_text.delete("1.0", "end")
            lines = []
            for s in summary:
                lines.append(
                    f"Зона {s['zone_code']}: старая {s['old_capacity']} / новая {s['new_capacity']} мест, "
                    f"занято {s['occupied']}, свободно {s['free']}, "
                    f"требуют решения: {s['addresses_requiring_decision'] or 'нет'}"
                )
            self.c4_summary_text.insert("1.0", "\n".join(lines))
        except api.ApiError as e:
            messagebox.showerror("C4", str(e))


if __name__ == "__main__":
    AppC().mainloop()