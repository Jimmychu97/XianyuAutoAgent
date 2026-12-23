"""Local HTTP management interface for the running Xianyu service."""

import asyncio
import json
import math
import os
import subprocess
import sys
import threading
import time
from collections import deque
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit, parse_qs

from dotenv import dotenv_values, set_key
from loguru import logger

from XianyuAgent import XianyuReplyBot
from XianyuApis import XianyuApis
from utils.xianyu_utils import generate_device_id, trans_cookies


PROJECT_ROOT = Path(__file__).resolve().parent
ROOT = Path(os.getenv("XIANYU_ACCOUNT_DIR", str(PROJECT_ROOT))).resolve()
ENV = ROOT / ".env"
DIST = PROJECT_ROOT / "admin-ui" / "dist-pro"
PROMPTS = {"classify", "price", "tech", "default"}


def product_id(value):
    value = str(value or "").strip()
    if value.isdigit():
        return value
    url = urlsplit(value)
    if url.hostname and (url.hostname == "goofish.com" or url.hostname.endswith(".goofish.com")):
        query = parse_qs(url.query)
        for key in ("id", "itemId"):
            item_id = query.get(key, [""])[0]
            if item_id.isdigit():
                return item_id
    raise ValueError("请输入闲鱼商品数字 ID 或完整商品链接")


def summarize_product_cards(payload):
    cards = payload.get("cardList")
    if not isinstance(cards, list):
        raise ValueError("商品列表响应格式异常")
    top = payload.get("topItem")
    if isinstance(top, dict) and top:
        cards = [top, *cards]
    summaries = {}
    for card in cards:
        if not isinstance(card, dict):
            continue
        item = card.get("cardData", card)
        if not isinstance(item, dict):
            continue
        detail = item.get("detailParams") or {}
        if not isinstance(detail, dict):
            detail = {}
        item_id = str(detail.get("itemId") or item.get("id") or "")
        if not item_id.isdigit():
            continue
        summary = {"title": item.get("title") or detail.get("title") or ""}
        price = detail.get("soldPrice")
        if price is None:
            price_info = item.get("priceInfo") or {}
            price = price_info.get("price") if isinstance(price_info, dict) else None
        if price is not None:
            try:
                numeric_price = float(price)
                if math.isfinite(numeric_price) and numeric_price >= 0:
                    summary["soldPrice"] = numeric_price
            except (ValueError, TypeError):
                pass
        for key in ("itemStatus", "quantity", "desc"):
            value = item.get(key, detail.get(key))
            if value is not None:
                summary[key] = value
        pic_info = item.get("picInfo") or {}
        pic = (pic_info.get("picUrl") if isinstance(pic_info, dict) else None) or detail.get("picUrl")
        if pic:
            summary["picUrl"] = pic
        summaries[item_id] = summary
    return summaries


class AdminState:
    def __init__(self, live, loop):
        self.live = live
        self.loop = loop
        self.logs = deque(maxlen=500)
        self.lock = threading.Lock()
        self.started = time.time()
        self.login_state = "idle"
        self.login_process = None
        self.stop_event = asyncio.Event()
        self.item_sync = {"state": "idle", "count": 0, "pages": 0, "message": "", "finished_at": None}
        self.item_sync_task = None

    def add_log(self, message):
        record = message.record
        with self.lock:
            self.logs.append({"time": record["time"].strftime("%Y-%m-%d %H:%M:%S"),
                              "level": record["level"].name, "message": record["message"]})

    def on_loop(self, function, *args):
        async def run():
            result = function(*args)
            if asyncio.iscoroutine(result):
                return await result
            return result

        return asyncio.run_coroutine_threadsafe(run(), self.loop).result(timeout=30)

    def status(self):
        live = self.live
        connected = live.ws is not None and not live.ws.closed and bool(live.current_token)
        return {"connected": connected, "auto_reply": live.automation_enabled,
                "account": f"***{live.myid[-4:]}", "model": os.getenv("MODEL_NAME", "qwen-max"),
                "heartbeat_at": live.last_heartbeat_response or None,
                "uptime": int(time.time() - self.started), "login_state": self.login_state}

    def list_chats(self):
        chats = self.live.context_manager.list_chats()
        for chat in chats:
            chat["manual"] = self.live.is_manual_mode(chat["chat_id"])
        return chats

    def config(self):
        return {"model": os.getenv("MODEL_NAME", "qwen-max"),
                "base_url": os.getenv("MODEL_BASE_URL", "https://dashscope.aliyuncs.com/compatible-mode/v1"),
                "api_key_configured": bool(os.getenv("API_KEY")),
                "simulate_typing": self.live.simulate_human_typing}

    def save_config(self, data):
        model = str(data.get("model", "")).strip()
        base_url = str(data.get("base_url", "")).strip()
        parsed = urlsplit(base_url)
        if not model or parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username:
            raise ValueError("请输入有效的模型名称和 API 地址")
        api_key = str(data.get("api_key", "")).strip()
        current_host = urlsplit(self.config()["base_url"]).hostname
        if parsed.hostname != current_host and not api_key:
            raise ValueError("切换模型平台时请填写该平台的 API Key")
        api_key = api_key or os.getenv("API_KEY", "")
        if not api_key:
            raise ValueError("请填写 API Key")
        values = {"MODEL_NAME": model, "MODEL_BASE_URL": base_url, "API_KEY": api_key,
                  "SIMULATE_HUMAN_TYPING": str(bool(data.get("simulate_typing")))}
        previous = {key: os.environ.get(key) for key in values}
        os.environ.update(values)
        try:
            bot = XianyuReplyBot()
            for key, value in values.items():
                set_key(str(ENV), key, value)
        except Exception:
            for key, value in previous.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value
            raise
        self.live.bot = bot
        self.live.simulate_human_typing = values["SIMULATE_HUMAN_TYPING"] == "True"
        logger.info(f"模型配置已更新：{model}")
        return self.config()

    def prompts(self):
        result = {}
        for name in sorted(PROMPTS):
            path = ROOT / "prompts" / f"{name}_prompt.txt"
            if not path.exists():
                path = ROOT / "prompts" / f"{name}_prompt_example.txt"
            result[name] = path.read_text(encoding="utf-8")
        return result

    def save_prompt(self, name, content):
        if name not in PROMPTS or not isinstance(content, str) or not content.strip():
            raise ValueError("提示词名称或内容无效")
        path = ROOT / "prompts" / f"{name}_prompt.txt"
        path.write_text(content, encoding="utf-8")
        self.live.bot = XianyuReplyBot()
        logger.info(f"已保存并应用提示词：{name}")
        return self.prompts()

    def set_chat_mode(self, chat_id, manual):
        if manual:
            self.live.enter_manual_mode(chat_id)
        else:
            self.live.exit_manual_mode(chat_id)
        logger.info(f"会话 {chat_id} 已{'切换人工接管' if manual else '恢复自动回复'}")
        return {"manual": manual}

    def set_auto_reply(self, enabled):
        set_key(str(ENV), "AUTO_REPLY_ENABLED", str(enabled))
        os.environ["AUTO_REPLY_ENABLED"] = str(enabled)
        self.live.automation_enabled = enabled
        logger.info(f"自动回复已{'启用' if enabled else '暂停'}")
        return self.status()

    def refresh_item(self, item_id):
        if self.item_sync["state"] == "running":
            raise ValueError("正在同步全部商品，请稍后再查询单个商品")
        result = self.live.xianyu.get_item_info(item_id)
        item = result.get("data", {}).get("itemDO")
        if not item:
            raise ValueError(result.get("error", "获取商品失败，请检查商品 ID 和账号登录状态"))
        if not self.live.context_manager.save_item_info(item_id, item):
            raise ValueError("商品详情已获取，但保存失败")
        return self.live.context_manager.list_items()

    def start_item_sync(self):
        if self.item_sync["state"] == "running":
            return dict(self.item_sync)
        self.item_sync = {"state": "running", "count": 0, "pages": 0, "message": "正在读取账号商品列表", "finished_at": None}
        self.item_sync_task = asyncio.create_task(self.sync_all_items())
        return dict(self.item_sync)

    async def sync_all_items(self):
        api = XianyuApis()
        api.interactive_login = False
        api.session.cookies.update(self.live.xianyu.session.cookies.copy())
        api.item_lookup_blocked_until = self.live.xianyu.item_lookup_blocked_until
        seen = set()
        group = None
        cursor = None
        page = 1
        try:
            while True:
                api.item_lookup_blocked_until = max(api.item_lookup_blocked_until, self.live.xianyu.item_lookup_blocked_until)
                payload = await self.loop.run_in_executor(None, api.get_user_items_page, self.live.myid, page, group, cursor)
                if payload.get("error"):
                    if payload.get("needs_verification"):
                        self.live.xianyu.item_lookup_blocked_until = max(self.live.xianyu.item_lookup_blocked_until, api.item_lookup_blocked_until)
                    raise ValueError(payload["error"])
                summaries = summarize_product_cards(payload)
                if payload.get("cardList") and not summaries:
                    raise ValueError("闲鱼商品列表格式发生变化，未识别到有效商品")
                self.live.context_manager.save_item_summaries(summaries)
                new_ids = set(summaries) - seen
                seen.update(summaries)
                self.item_sync.update({"count": len(seen), "pages": page, "message": f"已同步 {len(seen)} 个商品"})
                has_next = payload.get("nextPage") in (True, 1, "true", "1")
                if not has_next:
                    break
                if not new_ids:
                    raise ValueError("分页未返回新商品，已停止同步以避免重复请求")
                if page == 1:
                    groups = payload.get("itemGroupList") or []
                    group = next((entry for entry in groups if isinstance(entry, dict) and entry.get("groupName") == "综合"), None)
                cursor = {key: payload[key] for key in ("nextPageNum", "nextPageModel") if payload.get(key) is not None}
                page += 1
                await asyncio.sleep(1)
            self.live.context_manager.finish_item_sync(seen)
            self.item_sync.update({"state": "success", "message": f"同步完成，共 {len(seen)} 个商品", "finished_at": time.time()})
            logger.info(self.item_sync["message"])
        except Exception as error:
            self.item_sync.update({"state": "failed", "message": str(error), "finished_at": time.time()})
            logger.warning(f"商品同步未完成：{error}")
        finally:
            api.session.close()

    async def apply_login(self, cookie):
        live = self.live
        cookies = trans_cookies(cookie)
        if not cookies.get("unb"):
            raise ValueError("登录凭证无效")
        live.cookies_str = cookie
        live.cookies = cookies
        live.xianyu.session.cookies.clear()
        live.xianyu.session.cookies.update(cookies)
        live.xianyu.item_lookup_blocked_until = 0
        live.myid = cookies["unb"]
        live.device_id = generate_device_id(live.myid)
        live.current_token = None
        live.last_token_refresh_time = 0
        live.connection_restart_flag = True
        if live.ws:
            await live.ws.close()

    def start_login(self):
        with self.lock:
            if self.login_process and self.login_process.poll() is None:
                return {"state": "waiting"}
            self.login_process = subprocess.Popen([sys.executable, str(PROJECT_ROOT / "browser_login.py")], cwd=ROOT)
            self.login_state = "waiting"
            process = self.login_process

        def finish():
            try:
                if process.wait() != 0:
                    raise RuntimeError("未完成扫码登录")
                cookie = dotenv_values(ENV).get("COOKIES_STR")
                self.on_loop(self.apply_login, cookie)
                self.login_state = "success"
                logger.info("扫码登录凭证已更新，正在重新连接")
            except Exception as error:
                self.login_state = "failed"
                logger.warning(f"扫码登录未完成：{error}")

        threading.Thread(target=finish, daemon=True).start()
        logger.info("已打开闲鱼扫码登录窗口")
        return {"state": "waiting"}


class AdminHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, state, **kwargs):
        self.state = state
        super().__init__(*args, directory=str(DIST), **kwargs)

    def log_message(self, *_args):
        pass

    def send_json(self, data, status=200):
        payload = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def local_request(self):
        host = self.headers.get("Host", "").split(":")[0]
        token = os.getenv("XIANYU_INTERNAL_TOKEN")
        return host in {"127.0.0.1", "localhost"} and (not token or self.headers.get("X-Worker-Token") == token)

    def do_GET(self):
        if not self.local_request():
            self.send_json({"error": "仅支持本地访问"}, 403)
            return
        path = urlsplit(self.path).path
        if not path.startswith("/api/"):
            return super().do_GET()
        try:
            self.send_json(self.get_api(path))
        except KeyError:
            self.send_json({"error": "接口不存在"}, 404)
        except Exception as error:
            logger.warning(f"管理接口读取失败：{type(error).__name__}")
            self.send_json({"error": "读取失败，请稍后重试"}, 500)

    def get_api(self, path):
        state = self.state
        db = state.live.context_manager
        if path == "/api/status":
            return state.status()
        if path == "/api/dashboard":
            return {"status": state.status(), "stats": db.get_statistics(),
                    "recent": db.list_chats()[:5]}
        if path == "/api/chats":
            return state.on_loop(state.list_chats)
        if path.startswith("/api/chats/"):
            return db.list_messages(unquote(path[len("/api/chats/"):]))
        if path == "/api/items":
            return db.list_items()
        if path == "/api/items/sync-status":
            return dict(state.item_sync)
        if path == "/api/config":
            return state.config()
        if path == "/api/prompts":
            return state.prompts()
        if path == "/api/logs":
            with state.lock:
                return list(state.logs)
        raise KeyError(path)

    def do_POST(self):
        if not self.local_request() or self.headers.get("X-Xianyu-Admin") != "1":
            self.send_json({"error": "无效的本地管理请求"}, 403)
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length > 1024 * 1024 or length < 0:
                raise ValueError("请求数据过大")
            data = json.loads(self.rfile.read(length)) if length else {}
            if not isinstance(data, dict):
                raise ValueError("无效的请求")
            self.send_json(self.post_api(urlsplit(self.path).path, data))
        except ValueError as error:
            self.send_json({"error": str(error)}, 400)
        except KeyError:
            self.send_json({"error": "接口不存在"}, 404)
        except Exception as error:
            logger.warning(f"管理操作失败：{type(error).__name__}")
            self.send_json({"error": "操作失败，请检查运行日志"}, 500)

    def post_api(self, path, data):
        state = self.state
        if path == "/api/worker/shutdown" and os.getenv("XIANYU_INTERNAL_TOKEN"):
            state.loop.call_soon_threadsafe(state.stop_event.set)
            return {"ok": True}
        if path == "/api/control":
            if not isinstance(data.get("enabled"), bool):
                raise ValueError("自动回复状态无效")
            return state.on_loop(state.set_auto_reply, data["enabled"])
        if path == "/api/login":
            return state.start_login()
        if path == "/api/chat-mode":
            if not data.get("chat_id") or not isinstance(data.get("manual"), bool):
                raise ValueError("会话设置无效")
            return state.on_loop(state.set_chat_mode, str(data["chat_id"]), data["manual"])
        if path == "/api/config":
            return state.on_loop(state.save_config, data)
        if path == "/api/config/test":
            bot = state.live.bot
            reply = bot.agents["default"].generate("你好", "测试商品：杯子", "")
            return {"reply": reply}
        if path == "/api/prompts":
            return state.on_loop(state.save_prompt, data.get("name"), data.get("content"))
        if path == "/api/items/refresh":
            item_id = product_id(data.get("item_id"))
            return state.on_loop(state.refresh_item, item_id)
        if path == "/api/items/sync-all":
            return state.on_loop(state.start_item_sync)
        if path == "/api/items/settings":
            item_id = str(data.get("item_id", "")).strip()
            min_price = data.get("min_price")
            if not item_id.isdigit() or not isinstance(data.get("auto_reply"), bool):
                raise ValueError("商品设置无效")
            if min_price is not None:
                min_price = float(min_price)
                if not math.isfinite(min_price) or min_price < 0:
                    raise ValueError("最低价格必须为非负数")
            state.live.context_manager.save_item_settings(item_id, data["auto_reply"], min_price)
            return state.live.context_manager.list_items()
        raise KeyError(path)


async def run_with_admin(live):
    state = AdminState(live, asyncio.get_running_loop())
    sink = logger.add(state.add_log, level="INFO")
    port = int(os.getenv("ADMIN_PORT", "8765"))
    server = None
    worker_task = None
    stop_task = None
    try:
        server = ThreadingHTTPServer(("127.0.0.1", port), partial(AdminHandler, state=state))
        live.xianyu.interactive_login = False
        threading.Thread(target=server.serve_forever, daemon=True).start()
        logger.info(f"管理后台：http://127.0.0.1:{port}")
        worker_task = asyncio.create_task(live.main())
        stop_task = asyncio.create_task(state.stop_event.wait())
        await asyncio.wait({worker_task, stop_task}, return_when=asyncio.FIRST_COMPLETED)
    finally:
        tasks = [task for task in (worker_task, stop_task) if task is not None]
        for task in tasks:
            if not task.done():
                task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        if server:
            server.shutdown()
            server.server_close()
        logger.remove(sink)
