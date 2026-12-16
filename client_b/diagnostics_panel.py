"""
Клиент B (заготовка Дня 2): панель диагностики API.
Полноценные экраны B1-B4 будут реализованы на Дне 3.
"""

import json
import tkinter as tk
from tkinter import ttk
from urllib.request import urlopen, Request
from urllib.error import URLError, HTTPError

API_BASE = "http://127.0.0.1:8000"


def fetch_json(path: str):
    req = Request(API_BASE + path, headers={"Accept": "application/json"})
    with urlopen(req, timeout=5) as resp:
        return json.loads(resp.read().decode("utf-8"))


def refresh(root, labels):
    try:
        health = fetch_json("/health")
        diag = fetch_json("/diagnostics")
        labels["service"].config(text=f"Сервис: {health.get('status')} ({health.get('version')})")
        labels["schema"].config(text=f"Версия схемы: {diag.get('schema_version')}")
        labels["db"].config(text=f"БД доступна: {'да' if diag.get('db_available') else 'нет'}")
        labels["last_cmd"].config(text=f"Последняя команда: {diag.get('last_command_id') or '—'}")
        labels["last_err"].config(text=f"Последний отказ: {diag.get('last_refusal_reason') or '—'}")
        labels["time"].config(text=f"Проверено: {diag.get('checked_at')}")
    except (URLError, HTTPError) as e:
        labels["service"].config(text=f"Сервис недоступен: {e}")
    except Exception as e:
        labels["service"].config(text=f"Ошибка запроса: {e}")


def main():
    root = tk.Tk()
    root.title("B — Панель диагностики (заготовка)")
    root.geometry("640x320")

    frame = ttk.Frame(root, padding=12)
    frame.pack(fill="both", expand=True)

    ttk.Label(frame, text="Диагностика локального API", font=("Segoe UI", 12, "bold")).pack(anchor="w")

    labels = {}
    for key in ("service", "schema", "db", "last_cmd", "last_err", "time"):
        lbl = ttk.Label(frame, text="…")
        lbl.pack(anchor="w", pady=2)
        labels[key] = lbl

    btn = ttk.Button(frame, text="Обновить", command=lambda: refresh(root, labels))
    btn.pack(anchor="w", pady=10)

    refresh(root, labels)
    root.mainloop()


if __name__ == "__main__":
    main()