"""Authenticated multi-tenant console; each Xianyu account runs in an isolated worker."""

import getpass
import json
import os
import secrets
import shutil
import socket
import sqlite3
import subprocess
import sys
import threading
import time
from functools import partial
from http.cookies import SimpleCookie
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

import requests
from dotenv import dotenv_values, set_key
from loguru import logger

from context_manager import ChatContextManager
from management_store import ManagementStore, PERMISSIONS
from utils.xianyu_utils import trans_cookies


PROJECT = Path(__file__).resolve().parent
DIST = PROJECT / "admin-ui" / "dist-pro"
DATA = PROJECT / "data"
COOKIE_NAME = "xianyu_session"
PROMPTS = {"classify", "price", "tech", "default"}
ACCOUNT_CONFIG = ("API_KEY", "COOKIES_STR", "MODEL_BASE_URL", "MODEL_NAME", "TOGGLE_KEYWORDS",
                  "SIMULATE_HUMAN_TYPING", "AUTO_REPLY_ENABLED", "XIANYU_PROXY_URL", "LOG_LEVEL",
                  "HEARTBEAT_INTERVAL", "HEARTBEAT_TIMEOUT", "TOKEN_REFRESH_INTERVAL", "TOKEN_RETRY_INTERVAL",
                  "MANUAL_MODE_TIMEOUT", "MESSAGE_EXPIRE_TIME")


def validated_proxy(value):
    value = str(value or "").strip()
    if not value:
        return ""
    parsed = urlsplit(value)
    if parsed.scheme not in {"http", "socks5", "socks5h"} or not parsed.hostname or not parsed.port or parsed.path not in {"", "/"} or parsed.query or parsed.fragment:
        raise ValueError("请输入有效的 HTTP 或 SOCKS5 代理地址，例如 http://host:8080")
    return value.rstrip("/")


def safe_proxy(value):
    if not value:
        return "直连"
    parsed = urlsplit(value)
    return f"{parsed.scheme}://{parsed.hostname}:{parsed.port}"


class Console:
    def __init__(self, store, data=DATA):
        self.store = store
        self.data = Path(data)
        self.lock = threading.RLock()
        self.workers = {}
        self.logins = {}
        self.failures = {}

    def account_dir(self, account_id):
        return self.data / "accounts" / account_id

    def config_path(self, account_id):
        return self.account_dir(account_id) / ".env"

    def ensure_account(self, account_id, legacy=False):
        directory = self.account_dir(account_id)
        (directory / "prompts").mkdir(parents=True, exist_ok=True)
        for name in PROMPTS:
            for suffix in ("_prompt_example.txt", "_prompt.txt") if legacy else ("_prompt_example.txt",):
                source = PROJECT / "prompts" / (name + suffix)
                target = directory / "prompts" / source.name
                if source.exists() and not target.exists():
                    shutil.copy2(source, target)
        config = self.config_path(account_id)
        if not config.exists():
            config.touch()
            values = {"MODEL_NAME": "deepseek-flash", "MODEL_BASE_URL": "https://api.deepseek.com", "AUTO_REPLY_ENABLED": "True"}
            if legacy and (PROJECT / ".env").exists():
                values.update({k: v for k, v in dotenv_values(PROJECT / ".env").items() if k in ACCOUNT_CONFIG and v is not None})
            for key, value in values.items():
                set_key(str(config), key, value)
        db_path = directory / "data" / "chat_history.db"
        if legacy and not db_path.exists() and (PROJECT / "data" / "chat_history.db").exists():
            db_path.parent.mkdir(parents=True, exist_ok=True)
            with sqlite3.connect(PROJECT / "data" / "chat_history.db") as source, sqlite3.connect(db_path) as target:
                source.backup(target)
        return directory

    def bootstrap(self):
        accounts = self.store.accounts()
        if not accounts:
            actor = {"global": True, "tenant_id": None}
            account_id = self.store.save_account(actor, {"name": "默认闲鱼账号", "tenant_id": "default", "enabled": True})
            self.ensure_account(account_id, legacy=True)
            accounts = self.store.accounts()
        for account in accounts:
            self.ensure_account(account["id"])
            if account["enabled"]:
                self.start_worker(account)

    def config(self, account_id):
        return dotenv_values(self.config_path(account_id))

    def save_values(self, account_id, values):
        with self.lock:
            for key, value in values.items():
                set_key(str(self.config_path(account_id)), key, str(value))

    def db(self, account_id):
        return ChatContextManager(db_path=str(self.account_dir(account_id) / "data" / "chat_history.db"))

    def process_env(self, account_id):
        env = {k: v for k, v in os.environ.items() if k not in ACCOUNT_CONFIG and k not in {"ADMIN_PORT", "XIANYU_INTERNAL_TOKEN", "XIANYU_ACCOUNT_DIR", "XIANYU_WORKER", "XIANYU_ADMIN_INITIAL_PASSWORD"}}
        env.update({k: v for k, v in self.config(account_id).items() if k in ACCOUNT_CONFIG and v is not None})
        env["PYTHONIOENCODING"] = "utf-8"
        return env

    def start_worker(self, account):
        account_id = account["id"]
        with self.lock:
            values = self.config(account_id)
            if not account["enabled"] or not values.get("API_KEY") or not values.get("COOKIES_STR"):
                return
            old = self.workers.get(account_id)
            if old and old["process"].poll() is None:
                return
            with socket.socket() as listener:
                listener.bind(("127.0.0.1", 0))
                port = listener.getsockname()[1]
            env = self.process_env(account_id)
            token = secrets.token_urlsafe(32)
            env.update({"XIANYU_WORKER": "1", "ADMIN_PORT": str(port), "XIANYU_INTERNAL_TOKEN": token,
                        "XIANYU_ACCOUNT_DIR": str(self.account_dir(account_id))})
            with open(self.account_dir(account_id) / "worker.log", "ab") as output:
                process = subprocess.Popen([sys.executable, "-u", str(PROJECT / "main.py")], cwd=self.account_dir(account_id), env=env,
                                           stdout=output, stderr=subprocess.STDOUT, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            self.workers[account_id] = {"process": process, "port": port, "token": token}
            logger.info(f"已启动闲鱼账号服务：{account['name']}")

    def stop_worker(self, account_id):
        with self.lock:
            worker = self.workers.pop(account_id, None)
            if worker and worker["process"].poll() is None:
                process = worker["process"]
                try:
                    with requests.Session() as session:
                        session.trust_env = False
                        session.post(f"http://127.0.0.1:{worker['port']}/api/worker/shutdown", json={},
                                     headers={"X-Worker-Token": worker["token"], "X-Xianyu-Admin": "1"}, timeout=3).raise_for_status()
                    process.wait(timeout=12)
                    return
                except (requests.RequestException, subprocess.TimeoutExpired):
                    pass
                if os.name == "nt" and process.poll() is None:
                    subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], stdout=subprocess.DEVNULL,
                                   stderr=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                elif process.poll() is None:
                    process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)

    def restart_worker(self, account):
        self.stop_worker(account["id"])
        self.start_worker(account)

    def worker_request(self, account_id, path, data=None):
        worker = self.workers.get(account_id)
        if not worker or worker["process"].poll() is not None:
            return None
        try:
            headers = {"X-Worker-Token": worker["token"], "X-Xianyu-Admin": "1"}
            url = f"http://127.0.0.1:{worker['port']}{path}"
            with requests.Session() as session:
                session.trust_env = False
                if data is None:
                    response = session.get(url, headers=headers, timeout=35)
                else:
                    response = session.post(url, headers=headers, json=data, timeout=35)
            result = response.json()
            if not response.ok:
                raise ValueError(result.get("error", "账号操作失败"))
            return result
        except requests.RequestException:
            return None

    def account_list(self, actor):
        accounts = self.store.accounts(actor)
        for account in accounts:
            values = self.config(account["id"])
            worker = self.workers.get(account["id"])
            account.update({"enabled": bool(account["enabled"]), "configured": bool(values.get("COOKIES_STR") and values.get("API_KEY")),
                            "running": bool(worker and worker["process"].poll() is None), "proxy": safe_proxy(values.get("XIANYU_PROXY_URL")),
                            "proxy_configured": bool(values.get("XIANYU_PROXY_URL"))})
        return accounts

    def save_account(self, actor, data):
        proxy = validated_proxy(data.get("proxy_url")) if "proxy_url" in data else None
        account_id = self.store.save_account(actor, data)
        self.ensure_account(account_id)
        if proxy is not None:
            self.save_values(account_id, {"XIANYU_PROXY_URL": proxy})
        account = next(a for a in self.store.accounts(actor) if a["id"] == account_id)
        self.restart_worker(account)
        return self.account_list(actor)

    def status(self, account):
        if not account:
            return {"connected": False, "auto_reply": False, "account": "—", "model": "—", "heartbeat_at": None, "uptime": 0, "login_state": "idle"}
        account_id = account["id"]
        values = self.config(account_id)
        cookies = trans_cookies(values.get("COOKIES_STR") or "")
        status = {"connected": False, "auto_reply": values.get("AUTO_REPLY_ENABLED", "True").lower() == "true",
                  "account": f"***{cookies['unb'][-4:]}" if cookies.get("unb") else "未登录",
                  "model": values.get("MODEL_NAME", "deepseek-flash"), "heartbeat_at": None, "uptime": 0}
        status.update(self.worker_request(account_id, "/api/status") or {})
        status["login_state"] = self.logins.get(account_id, {}).get("state", "idle")
        return status

    def model_config(self, account_id):
        values = self.config(account_id)
        return {"model": values.get("MODEL_NAME", "deepseek-flash"), "base_url": values.get("MODEL_BASE_URL", "https://api.deepseek.com"),
                "api_key_configured": bool(values.get("API_KEY")), "simulate_typing": values.get("SIMULATE_HUMAN_TYPING", "False").lower() == "true"}

    def save_model(self, account, data):
        account_id = account["id"]
        base_url = str(data.get("base_url", "")).strip()
        parsed = urlsplit(base_url)
        model = str(data.get("model", "")).strip()
        api_key = str(data.get("api_key", "")).strip()
        if not model or parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username:
            raise ValueError("请输入有效模型地址与名称")
        if urlsplit(self.model_config(account_id)["base_url"]).hostname != parsed.hostname and not api_key:
            raise ValueError("切换模型平台时请填写对应的 API Key")
        api_key = api_key or self.config(account_id).get("API_KEY")
        if not api_key:
            raise ValueError("请选择模型并填写 API Key")
        self.save_values(account_id, {"API_KEY": api_key, "MODEL_NAME": model, "MODEL_BASE_URL": base_url,
                                      "SIMULATE_HUMAN_TYPING": str(bool(data.get("simulate_typing")))})
        self.restart_worker(account)
        return self.model_config(account_id)

    def start_login(self, account):
        account_id = account["id"]
        with self.lock:
            if self.logins.get(account_id, {}).get("state") == "waiting":
                return {"state": "waiting"}
            previous_cookie = self.config(account_id).get("COOKIES_STR") or ""
            self.stop_worker(account_id)
            try:
                process = subprocess.Popen([sys.executable, str(PROJECT / "browser_login.py")], cwd=self.account_dir(account_id),
                                           env=self.process_env(account_id), creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            except Exception:
                self.start_worker(account)
                raise
            self.logins[account_id] = {"state": "waiting", "process": process}

        def finish():
            try:
                if process.wait() != 0:
                    raise ValueError("扫码登录未完成")
                with self.lock:
                    identity = trans_cookies(self.config(account_id).get("COOKIES_STR") or "").get("unb")
                    old_identity = trans_cookies(previous_cookie).get("unb")
                    duplicate = any(trans_cookies(self.config(a["id"]).get("COOKIES_STR") or "").get("unb") == identity for a in self.store.accounts() if a["id"] != account_id)
                    if not identity or duplicate or (old_identity and old_identity != identity):
                        self.save_values(account_id, {"COOKIES_STR": previous_cookie})
                        raise ValueError("请使用该账号原有闲鱼身份；其他身份需新建账号")
                    self.restart_worker(account)
                    self.logins[account_id]["state"] = "success"
            except Exception as error:
                self.logins[account_id]["state"] = "failed"
                self.start_worker(account)
                logger.warning(f"扫码操作未完成：{error}")

        threading.Thread(target=finish, daemon=True).start()
        return {"state": "waiting"}

    def prompts(self, account_id):
        directory = self.account_dir(account_id) / "prompts"
        result = {}
        for name in sorted(PROMPTS):
            path = directory / f"{name}_prompt.txt"
            result[name] = (path if path.exists() else directory / f"{name}_prompt_example.txt").read_text(encoding="utf-8")
        return result

    def close(self):
        for account_id in list(self.workers):
            self.stop_worker(account_id)
        for login in self.logins.values():
            process = login["process"]
            if process.poll() is None:
                process.terminate()


GET_PERMISSIONS = {"/api/status": "dashboard.read", "/api/dashboard": "dashboard.read", "/api/chats": "chats.read",
                   "/api/items": "items.read", "/api/items/sync-status": "items.read", "/api/config": "models.read", "/api/prompts": "prompts.read", "/api/logs": "logs.read"}
POST_PERMISSIONS = {"/api/control": "accounts.write", "/api/login": "accounts.write", "/api/chat-mode": "chats.write",
                    "/api/config": "models.write", "/api/config/test": "models.write", "/api/prompts": "prompts.write",
                    "/api/items/refresh": "items.write", "/api/items/sync-all": "items.write", "/api/items/settings": "items.write",
                    "/api/items/bulk": "items.write"}


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, console, **kwargs):
        self.console = console
        super().__init__(*args, directory=str(DIST), **kwargs)

    def log_message(self, *_args):
        pass

    def send_json(self, result, status=200, cookie=None):
        payload = json.dumps(result, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(payload)))
        if cookie is not None:
            self.send_header("Set-Cookie", f"{COOKIE_NAME}={cookie}; Path=/; HttpOnly; SameSite=Strict; Max-Age={86400 if cookie else 0}")
        self.end_headers()
        self.wfile.write(payload)

    def local(self):
        return self.headers.get("Host", "").split(":")[0] in {"127.0.0.1", "localhost"}

    def session_token(self):
        cookie = SimpleCookie(self.headers.get("Cookie", ""))
        return cookie[COOKIE_NAME].value if COOKIE_NAME in cookie else ""

    @staticmethod
    def require(actor, permission):
        if permission not in actor["permissions"]:
            raise PermissionError("当前权限组无权执行此操作")

    def selected_account(self, actor):
        accounts = self.console.store.accounts(actor)
        account_id = self.headers.get("X-Xianyu-Account")
        if not account_id:
            return accounts[0] if accounts else None
        account = next((a for a in accounts if a["id"] == account_id), None)
        if not account:
            raise PermissionError("无权访问此闲鱼账号")
        return account

    def do_GET(self):
        if not self.local():
            return self.send_json({"error": "仅支持本地访问"}, 403)
        path = urlsplit(self.path).path
        if not path.startswith("/api/"):
            return super().do_GET()
        actor = self.console.store.session_user(self.session_token())
        if not actor:
            return self.send_json({"error": "请先登录"}, 401)
        try:
            self.send_json(self.get_api(path, actor))
        except PermissionError as error:
            self.send_json({"error": str(error)}, 403)
        except KeyError:
            self.send_json({"error": "接口不存在"}, 404)
        except ValueError as error:
            self.send_json({"error": str(error)}, 400)
        except Exception as error:
            logger.warning(f"管理请求失败：{type(error).__name__}")
            self.send_json({"error": "读取失败，请稍后重试"}, 500)

    def get_api(self, path, actor):
        console = self.console
        if path == "/api/auth/me":
            return {**actor, "accounts": console.account_list(actor)}
        if path == "/api/admin/tenants":
            return console.store.tenants(actor)
        if path == "/api/admin/roles":
            self.require(actor, "users.manage" if not actor["global"] else "roles.manage")
            return {"roles": console.store.roles(actor), "permissions": PERMISSIONS}
        if path == "/api/admin/users":
            self.require(actor, "users.manage")
            return console.store.users(actor)
        if path == "/api/admin/accounts":
            self.require(actor, "accounts.read")
            return console.account_list(actor)
        permission = GET_PERMISSIONS.get(path)
        if path.startswith("/api/chats/"):
            permission = "chats.read"
        if not permission:
            raise KeyError(path)
        self.require(actor, permission)
        account = self.selected_account(actor)
        if path == "/api/status":
            return console.status(account)
        if path == "/api/dashboard":
            if not account:
                return {"status": console.status(None), "stats": {"chats": 0, "messages": 0, "replies": 0, "today": 0, "items": 0, "daily": []}, "recent": []}
            db = console.db(account["id"])
            return {"status": console.status(account), "stats": db.get_statistics(), "recent": db.list_chats()[:5] if "chats.read" in actor["permissions"] else []}
        if not account:
            if path == "/api/items/sync-status":
                return {"state": "idle", "count": 0, "pages": 0, "message": "", "finished_at": None}
            return [] if path in {"/api/chats", "/api/items", "/api/logs"} else {}
        account_id = account["id"]
        if path == "/api/config":
            return console.model_config(account_id)
        result = console.worker_request(account_id, path)
        if result is not None:
            return result
        db = console.db(account_id)
        if path == "/api/chats":
            return [{**chat, "manual": False} for chat in db.list_chats()]
        if path.startswith("/api/chats/"):
            return db.list_messages(unquote(path[len("/api/chats/"):]))
        if path == "/api/items":
            return db.list_items()
        if path == "/api/items/sync-status":
            return {"state": "idle", "count": 0, "pages": 0, "message": "账号服务未运行", "finished_at": None}
        if path == "/api/prompts":
            return console.prompts(account_id)
        if path == "/api/logs":
            return []
        raise KeyError(path)

    def do_POST(self):
        if not self.local() or self.headers.get("X-Xianyu-Admin") != "1":
            return self.send_json({"error": "无效的本地管理请求"}, 403)
        path = urlsplit(self.path).path
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 <= length <= 1024 * 1024:
                raise ValueError("请求数据过大")
            data = json.loads(self.rfile.read(length)) if length else {}
            if not isinstance(data, dict):
                raise ValueError("无效请求")
            if path == "/api/auth/login":
                return self.login(data)
            actor = self.console.store.session_user(self.session_token())
            if not actor:
                return self.send_json({"error": "请先登录"}, 401)
            if path == "/api/auth/logout":
                self.console.store.logout(self.session_token())
                return self.send_json({"ok": True}, cookie="")
            if path == "/api/auth/password":
                self.console.store.change_password(actor, str(data.get("old_password", "")), str(data.get("new_password", "")))
                return self.send_json({"ok": True}, cookie="")
            self.send_json(self.post_api(path, actor, data))
        except PermissionError as error:
            self.send_json({"error": str(error)}, 403)
        except ValueError as error:
            self.send_json({"error": str(error)}, 400)
        except KeyError:
            self.send_json({"error": "接口不存在"}, 404)
        except Exception as error:
            logger.warning(f"管理操作失败：{type(error).__name__}")
            self.send_json({"error": "操作失败，请稍后重试"}, 500)

    def login(self, data):
        username, password = str(data.get("username", "")).strip(), str(data.get("password", ""))
        now = time.monotonic()
        with self.console.lock:
            recent = [attempt for attempt in self.console.failures.get(username, []) if now-attempt < 60]
            if len(recent) >= 5:
                return self.send_json({"error": "登录失败次数过多，请稍后重试"}, 429)
            result = self.console.store.authenticate(username, password)
            if not result:
                self.console.failures[username] = recent + [now]
                return self.send_json({"error": "用户名或密码错误"}, 401)
            self.console.failures.pop(username, None)
        token, actor = result
        self.send_json({**actor, "accounts": self.console.account_list(actor)}, cookie=token)

    def post_api(self, path, actor, data):
        console = self.console
        if path == "/api/admin/tenants":
            self.require(actor, "tenants.manage")
            console.store.create_tenant(data.get("name", ""))
            return console.store.tenants(actor)
        if path == "/api/admin/roles":
            self.require(actor, "roles.manage")
            console.store.save_role(data)
            return console.store.roles(actor)
        if path == "/api/admin/users":
            self.require(actor, "users.manage")
            console.store.save_user(actor, data)
            return console.store.users(actor)
        if path == "/api/admin/accounts":
            self.require(actor, "accounts.write")
            return console.save_account(actor, data)
        if path not in POST_PERMISSIONS:
            raise KeyError(path)
        self.require(actor, POST_PERMISSIONS[path])
        account = self.selected_account(actor)
        if not account:
            raise ValueError("请先在账号管理中新建闲鱼账号")
        account_id = account["id"]
        if path == "/api/login":
            return console.start_login(account)
        if path == "/api/config":
            return console.save_model(account, data)
        if path == "/api/items/bulk":
            return console.db(account_id).bulk_item_action(data.get("item_ids"), data.get("action"))
        result = console.worker_request(account_id, path, data)
        if result is not None:
            return result
        if path == "/api/control":
            if not isinstance(data.get("enabled"), bool):
                raise ValueError("自动回复状态无效")
            console.save_values(account_id, {"AUTO_REPLY_ENABLED": str(data["enabled"])})
            return console.status(account)
        if path == "/api/prompts":
            name, content = data.get("name"), data.get("content")
            if name not in PROMPTS or not isinstance(content, str) or not content.strip():
                raise ValueError("提示词无效")
            (console.account_dir(account_id) / "prompts" / f"{name}_prompt.txt").write_text(content, encoding="utf-8")
            return console.prompts(account_id)
        raise ValueError("闲鱼账号未运行，请配置模型并扫码登录后启用账号")


def serve():
    path = DATA / "management.db"
    try:
        store = ManagementStore(path, os.getenv("XIANYU_ADMIN_INITIAL_PASSWORD"))
    except ValueError:
        store = ManagementStore(path, getpass.getpass("首次启动，请设置 admin 密码："))
    console = Console(store)
    server = ThreadingHTTPServer(("127.0.0.1", int(os.getenv("ADMIN_PORT", "8765"))), partial(Handler, console=console))
    try:
        console.bootstrap()
        logger.info("多租户管理后台：http://127.0.0.1:8765")
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        console.close()
