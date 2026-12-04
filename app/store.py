"""任务历史（SQLite）与本地配置。"""
import json
import os
import sqlite3
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(ROOT, "data")
CONFIG_PATH = os.path.join(DATA_DIR, "config.json")
DB_PATH = os.path.join(DATA_DIR, "history.db")

DEFAULT_CONFIG = {
    "output_dir": os.path.join(ROOT, "output"),
    "cookies_browser": "",
    "cookies_file": "",
    "browser_bridge": True,
    "browser_exe": "",
    "concurrency": 2,
    "keep_source": False,
}

_lock = threading.Lock()


def ensure_dirs():
    for d in (DATA_DIR, DEFAULT_CONFIG["output_dir"], os.path.join(ROOT, "cache")):
        os.makedirs(d, exist_ok=True)


def load_config() -> dict:
    ensure_dirs()
    cfg = dict(DEFAULT_CONFIG)
    if os.path.exists(CONFIG_PATH):
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                cfg.update(json.load(f) or {})
        except Exception:
            pass
    if not cfg.get("output_dir"):
        cfg["output_dir"] = DEFAULT_CONFIG["output_dir"]
    os.makedirs(cfg["output_dir"], exist_ok=True)
    return cfg


def save_config(patch: dict) -> dict:
    cfg = load_config()
    for key in DEFAULT_CONFIG:
        if key in patch and patch[key] is not None:
            cfg[key] = patch[key]
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    if cfg.get("output_dir"):
        os.makedirs(cfg["output_dir"], exist_ok=True)
    return cfg


def _conn():
    ensure_dirs()
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with _lock, _conn() as conn:
        conn.execute("""
        CREATE TABLE IF NOT EXISTS history (
            id TEXT PRIMARY KEY,
            title TEXT, url TEXT, format TEXT, output_path TEXT,
            filename TEXT, size INTEGER, duration INTEGER,
            source_codec TEXT, plan_mode TEXT, lossless INTEGER,
            status TEXT, error TEXT, created_at TEXT
        )""")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_history_time ON history(created_at DESC)")


def add_history(task: dict):
    with _lock, _conn() as conn:
        conn.execute("""INSERT OR REPLACE INTO history
            (id,title,url,format,output_path,filename,size,duration,source_codec,plan_mode,lossless,status,error,created_at)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", (
            task.get("id"), task.get("title"), task.get("url"), task.get("format"),
            task.get("output_path"), task.get("filename"), task.get("size") or 0,
            task.get("duration") or 0, task.get("source_codec"), task.get("plan_mode"),
            1 if task.get("lossless") else 0, task.get("status"), task.get("error") or "",
            task.get("created_at") or time.strftime("%Y-%m-%d %H:%M:%S"),
        ))


def list_history(limit: int = 30) -> list:
    with _conn() as conn:
        rows = conn.execute("SELECT * FROM history ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()
    result = []
    for r in rows:
        d = dict(r)
        d["exists"] = bool(d.get("output_path") and os.path.exists(d["output_path"]))
        result.append(d)
    return result


def clear_history():
    with _lock, _conn() as conn:
        conn.execute("DELETE FROM history")
