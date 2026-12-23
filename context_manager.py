import sqlite3
import os
import json
from contextlib import closing
from datetime import datetime
from loguru import logger


class ChatContextManager:
    """
    聊天上下文管理器
    
    负责存储和检索用户与商品之间的对话历史，使用SQLite数据库进行持久化存储。
    支持按会话ID检索对话历史，以及议价次数统计。
    """
    
    def __init__(self, max_history=100, db_path="data/chat_history.db"):
        """
        初始化聊天上下文管理器
        
        Args:
            max_history: 每个对话保留的最大消息数
            db_path: SQLite数据库文件路径
        """
        self.max_history = max_history
        self.db_path = db_path
        self._init_db()
        
    def _init_db(self):
        """初始化数据库表结构"""
        # 确保数据库目录存在
        db_dir = os.path.dirname(self.db_path)
        if db_dir and not os.path.exists(db_dir):
            os.makedirs(db_dir)
            
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        
        # 创建消息表
        cursor.execute('''
        CREATE TABLE IF NOT EXISTS messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT NOT NULL,
            item_id TEXT NOT NULL,
            role TEXT NOT NULL,
            content TEXT NOT NULL,
            timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
            chat_id TEXT
        )
        ''')
        
        # 检查是否需要添加chat_id字段（兼容旧数据库）
        cursor.execute("PRAGMA table_info(messages)")
        columns = [column[1] for column in cursor.fetchall()]
        if 'chat_id' not in columns:
            cursor.execute('ALTER TABLE messages ADD COLUMN chat_id TEXT')
            logger.info("已为messages表添加chat_id字段")
        
        # 创建索引以加速查询
        cursor.execute('''
        CREATE INDEX IF NOT EXISTS idx_user_item ON messages (user_id, item_id)
        ''')
        
        cursor.execute('''
        CREATE INDEX IF NOT EXISTS idx_chat_id ON messages (chat_id)
        ''')
        
        cursor.execute('''
        CREATE INDEX IF NOT EXISTS idx_timestamp ON messages (timestamp)
        ''')
        
        # 创建基于会话ID的议价次数表
        cursor.execute('''
        CREATE TABLE IF NOT EXISTS chat_bargain_counts (
            chat_id TEXT PRIMARY KEY,
            count INTEGER DEFAULT 0,
            last_updated DATETIME DEFAULT CURRENT_TIMESTAMP
        )
        ''')
        
        # 创建商品信息表
        cursor.execute('''
        CREATE TABLE IF NOT EXISTS items (
            item_id TEXT PRIMARY KEY,
            data TEXT NOT NULL,
            price REAL,
            description TEXT,
            last_updated DATETIME DEFAULT CURRENT_TIMESTAMP
        )
        ''')

        cursor.execute('''
        CREATE TABLE IF NOT EXISTS item_settings (
            item_id TEXT PRIMARY KEY,
            auto_reply INTEGER NOT NULL DEFAULT 1,
            min_price REAL
        )
        ''')
        
        conn.commit()
        conn.close()
        logger.info(f"聊天历史数据库初始化完成: {self.db_path}")

    def get_item_settings(self, item_id):
        with closing(sqlite3.connect(self.db_path)) as conn:
            row = conn.execute(
                "SELECT auto_reply, min_price FROM item_settings WHERE item_id = ?", (item_id,)
            ).fetchone()
        return {"auto_reply": bool(row[0]), "min_price": row[1]} if row else {"auto_reply": True, "min_price": None}

    def save_item_settings(self, item_id, auto_reply, min_price):
        with closing(sqlite3.connect(self.db_path)) as conn, conn:
            conn.execute(
                """INSERT INTO item_settings (item_id, auto_reply, min_price) VALUES (?, ?, ?)
                ON CONFLICT(item_id) DO UPDATE SET auto_reply=excluded.auto_reply, min_price=excluded.min_price""",
                (item_id, int(auto_reply), min_price),
            )

    def bulk_item_action(self, item_ids, action):
        """Update local reply rules or remove cached items in one transaction."""
        if (not isinstance(item_ids, list) or not 1 <= len(item_ids) <= 500
                or any(not isinstance(i, str) or not i.isascii() or not i.isdigit() for i in item_ids)
                or not isinstance(action, str) or action not in {"enable", "pause", "delete"}):
            raise ValueError("批量操作参数无效，每次最多选择 500 个商品")
        ids = list(dict.fromkeys(item_ids))
        placeholders = ",".join("?" for _ in ids)
        with closing(sqlite3.connect(self.db_path)) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            found = {row[0] for row in conn.execute(
                f"SELECT item_id FROM items WHERE item_id IN ({placeholders})", ids)}
            if len(found) != len(ids):
                raise ValueError("部分商品已不存在，请刷新列表后重试")
            if action == "delete":
                conn.execute(f"DELETE FROM items WHERE item_id IN ({placeholders})", ids)
            else:
                enabled = int(action == "enable")
                conn.executemany("""INSERT INTO item_settings (item_id, auto_reply) VALUES (?, ?)
                    ON CONFLICT(item_id) DO UPDATE SET auto_reply=excluded.auto_reply""",
                    [(item_id, enabled) for item_id in ids])
        return {"count": len(ids)}

    def list_items(self):
        with closing(sqlite3.connect(self.db_path)) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute("""SELECT i.*, COALESCE(s.auto_reply, 1) AS auto_reply, s.min_price
                FROM items i LEFT JOIN item_settings s ON s.item_id=i.item_id ORDER BY i.last_updated DESC""").fetchall()
        items = []
        for row in rows:
            data = json.loads(row["data"])
            items.append({"item_id": row["item_id"], "title": data.get("title", ""),
                          "price": row["price"], "stock": data.get("quantity"),
                          "description": row["description"], "last_updated": row["last_updated"],
                          "auto_reply": bool(row["auto_reply"]), "min_price": row["min_price"],
                          "listed": bool(data.get("_listed")), "detail_complete": data.get("_detail_complete", True),
                          "item_status": data.get("itemStatus")})
        return items

    def list_chats(self):
        with closing(sqlite3.connect(self.db_path)) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute("""SELECT m.chat_id, m.item_id, m.content AS last_message, m.role,
                m.timestamp AS updated_at, g.message_count, COALESCE(b.count, 0) AS bargain_count,
                i.data AS item_data FROM (SELECT chat_id, MAX(id) AS last_id, COUNT(*) AS message_count
                    FROM messages WHERE chat_id IS NOT NULL GROUP BY chat_id) g
                JOIN messages m ON m.id=g.last_id LEFT JOIN items i ON m.item_id=i.item_id
                LEFT JOIN chat_bargain_counts b ON b.chat_id=m.chat_id ORDER BY m.id DESC""").fetchall()
        chats = []
        for row in rows:
            chat = dict(row)
            item = json.loads(chat.pop("item_data") or "{}")
            chat["item_title"] = item.get("title", "")
            chats.append(chat)
        return chats

    def list_messages(self, chat_id):
        with closing(sqlite3.connect(self.db_path)) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute("SELECT id, role, content, timestamp FROM messages WHERE chat_id=? ORDER BY id", (chat_id,)).fetchall()
        return [dict(row) for row in rows]

    def get_statistics(self):
        with closing(sqlite3.connect(self.db_path)) as conn:
            counts = conn.execute("""SELECT COUNT(DISTINCT chat_id), COUNT(*),
                COALESCE(SUM(role='assistant'), 0),
                COALESCE(SUM(date(timestamp)=date('now','localtime')), 0) FROM messages""").fetchone()
            items = conn.execute("SELECT COUNT(*) FROM items").fetchone()[0]
            daily = conn.execute("""SELECT date(timestamp), COUNT(*), COALESCE(SUM(role='assistant'), 0)
                FROM messages WHERE date(timestamp)>=date('now','localtime','-6 days') GROUP BY date(timestamp)""").fetchall()
        return {"chats": counts[0], "messages": counts[1], "replies": counts[2],
                "today": counts[3], "items": items,
                "daily": [{"date": row[0], "messages": row[1], "replies": row[2]} for row in daily]}
        

            
    @staticmethod
    def _write_item(conn, item_id, item_data):
        try:
            price = float(item_data.get("soldPrice"))
        except (ValueError, TypeError):
            price = None
        conn.execute("""INSERT INTO items (item_id, data, price, description, last_updated) VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(item_id) DO UPDATE SET data=excluded.data, price=excluded.price,
            description=excluded.description, last_updated=excluded.last_updated""",
            (item_id, json.dumps(item_data, ensure_ascii=False), price, item_data.get("desc", ""), datetime.now().isoformat()))

    def save_item_info(self, item_id, item_data):
        """Save full details while preserving published-list metadata."""
        try:
            with closing(sqlite3.connect(self.db_path)) as conn, conn:
                row = conn.execute("SELECT data FROM items WHERE item_id=?", (item_id,)).fetchone()
                existing = json.loads(row[0]) if row else {}
                updated = {**existing, **item_data, "_detail_complete": True}
                self._write_item(conn, item_id, updated)
            logger.debug(f"商品信息已保存: {item_id}")
            return True
        except Exception as error:
            logger.error(f"保存商品信息时出错: {error}")
            return False

    def save_item_summaries(self, summaries):
        """Merge list fields without erasing existing product details or rules."""
        with closing(sqlite3.connect(self.db_path)) as conn, conn:
            for item_id, summary in summaries.items():
                row = conn.execute("SELECT data FROM items WHERE item_id=?", (item_id,)).fetchone()
                existing = json.loads(row[0]) if row else {}
                updated = {**existing, **summary, "_listed": True,
                           "_detail_complete": existing.get("_detail_complete", bool(existing))}
                self._write_item(conn, item_id, updated)

    def finish_item_sync(self, published_ids):
        """Retain historical chat cache entries after a complete published-list sync."""
        with closing(sqlite3.connect(self.db_path)) as conn, conn:
            rows = conn.execute("SELECT item_id, data FROM items").fetchall()
            for item_id, item_data in rows:
                if item_id not in published_ids:
                    data = json.loads(item_data)
                    if data.get("_listed"):
                        data["_listed"] = False
                        conn.execute("UPDATE items SET data=? WHERE item_id=?", (json.dumps(data, ensure_ascii=False), item_id))
    
    def get_item_info(self, item_id):
        """
        从数据库获取商品信息
        
        Args:
            item_id: 商品ID
            
        Returns:
            dict: 商品信息字典，如果不存在返回None
        """
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        
        try:
            cursor.execute(
                "SELECT data FROM items WHERE item_id = ?",
                (item_id,)
            )
            
            result = cursor.fetchone()
            if result:
                return json.loads(result[0])
            return None
        except Exception as e:
            logger.error(f"获取商品信息时出错: {e}")
            return None
        finally:
            conn.close()

    def add_message_by_chat(self, chat_id, user_id, item_id, role, content):
        """
        基于会话ID添加新消息到对话历史
        
        Args:
            chat_id: 会话ID
            user_id: 用户ID (用户消息存真实user_id，助手消息存卖家ID)
            item_id: 商品ID
            role: 消息角色 (user/assistant)
            content: 消息内容
        """
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        
        try:
            # 插入新消息，使用chat_id作为额外标识
            cursor.execute(
                "INSERT INTO messages (user_id, item_id, role, content, timestamp, chat_id) VALUES (?, ?, ?, ?, ?, ?)",
                (user_id, item_id, role, content, datetime.now().isoformat(), chat_id)
            )
            
            # 检查是否需要清理旧消息（基于chat_id）
            cursor.execute(
                """
                SELECT id FROM messages 
                WHERE chat_id = ? 
                ORDER BY timestamp DESC 
                LIMIT ?, 1
                """, 
                (chat_id, self.max_history)
            )
            
            oldest_to_keep = cursor.fetchone()
            if oldest_to_keep:
                cursor.execute(
                    "DELETE FROM messages WHERE chat_id = ? AND id < ?",
                    (chat_id, oldest_to_keep[0])
                )
            
            conn.commit()
        except Exception as e:
            logger.error(f"添加消息到数据库时出错: {e}")
            conn.rollback()
        finally:
            conn.close()

    def get_context_by_chat(self, chat_id):
        """
        基于会话ID获取对话历史
        
        Args:
            chat_id: 会话ID
            
        Returns:
            list: 包含对话历史的列表
        """
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        
        try:
            cursor.execute(
                """
                SELECT role, content FROM messages 
                WHERE chat_id = ? 
                ORDER BY timestamp ASC
                LIMIT ?
                """, 
                (chat_id, self.max_history)
            )
            
            messages = [{"role": role, "content": content} for role, content in cursor.fetchall()]
            
            # 获取议价次数并添加到上下文中
            bargain_count = self.get_bargain_count_by_chat(chat_id)
            if bargain_count > 0:
                messages.append({
                    "role": "system", 
                    "content": f"议价次数: {bargain_count}"
                })
            
        except Exception as e:
            logger.error(f"获取对话历史时出错: {e}")
            messages = []
        finally:
            conn.close()
        
        return messages

    def increment_bargain_count_by_chat(self, chat_id):
        """
        基于会话ID增加议价次数
        
        Args:
            chat_id: 会话ID
        """
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        
        try:
            # 使用UPSERT语法直接基于chat_id增加议价次数
            cursor.execute(
                """
                INSERT INTO chat_bargain_counts (chat_id, count, last_updated)
                VALUES (?, 1, ?)
                ON CONFLICT(chat_id) 
                DO UPDATE SET count = count + 1, last_updated = ?
                """,
                (chat_id, datetime.now().isoformat(), datetime.now().isoformat())
            )
            
            conn.commit()
            logger.debug(f"会话 {chat_id} 议价次数已增加")
        except Exception as e:
            logger.error(f"增加议价次数时出错: {e}")
            conn.rollback()
        finally:
            conn.close()

    def get_bargain_count_by_chat(self, chat_id):
        """
        基于会话ID获取议价次数
        
        Args:
            chat_id: 会话ID
            
        Returns:
            int: 议价次数
        """
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        
        try:
            cursor.execute(
                "SELECT count FROM chat_bargain_counts WHERE chat_id = ?",
                (chat_id,)
            )
            
            result = cursor.fetchone()
            return result[0] if result else 0
        except Exception as e:
            logger.error(f"获取议价次数时出错: {e}")
            return 0
        finally:
            conn.close()
