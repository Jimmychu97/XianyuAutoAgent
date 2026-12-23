"""Tenant, account, role and password-session storage for the local console."""

import hashlib
import hmac
import json
import secrets
import sqlite3
import time
import uuid
from contextlib import contextmanager
from pathlib import Path


PERMISSIONS = {
    "dashboard.read": "查看工作台", "accounts.read": "查看闲鱼账号", "accounts.write": "管理闲鱼账号与连接",
    "chats.read": "查看会话", "chats.write": "切换人工接管", "items.read": "查看商品", "items.write": "管理商品规则",
    "models.read": "查看模型配置", "models.write": "修改与测试模型", "prompts.read": "查看提示词",
    "prompts.write": "修改提示词", "logs.read": "查看运行日志", "tenants.manage": "管理租户",
    "users.manage": "管理用户", "roles.manage": "管理权限组",
}
ACCOUNT_PERMISSIONS = {key for key in PERMISSIONS if not key.endswith(".manage")}
ROUTES = {"/dashboard": "dashboard.read", "/accounts": "accounts.read", "/chats": "chats.read",
          "/items": "items.read", "/models": "models.read", "/prompts": "prompts.read", "/logs": "logs.read",
          "/tenants": "tenants.manage", "/users": "users.manage", "/roles": "roles.manage"}
BUILTIN_ROLES = {
    "admin": ("超级管理员", "global", set(PERMISSIONS)),
    "tenant_admin": ("租户管理员", "tenant", ACCOUNT_PERMISSIONS | {"users.manage"}),
    "operator": ("客服运营", "tenant", {"dashboard.read", "accounts.read", "chats.read", "chats.write", "items.read", "items.write", "logs.read"}),
    "viewer": ("只读人员", "tenant", {key for key in ACCOUNT_PERMISSIONS if key.endswith(".read")}),
}


def password_hash(password, salt=None):
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt), 600000)
    return f"{salt}:{digest.hex()}"


def verify_password(password, stored):
    return hmac.compare_digest(password_hash(password, stored.split(":", 1)[0]), stored)


class ManagementStore:
    def __init__(self, path, initial_password=None):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connection() as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS tenants (id TEXT PRIMARY KEY, name TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS roles (id TEXT PRIMARY KEY, name TEXT NOT NULL, scope TEXT NOT NULL, permissions TEXT NOT NULL, builtin INTEGER NOT NULL DEFAULT 0);
                CREATE TABLE IF NOT EXISTS users (id TEXT PRIMARY KEY, username TEXT UNIQUE NOT NULL, password TEXT NOT NULL, role_id TEXT NOT NULL REFERENCES roles(id), tenant_id TEXT REFERENCES tenants(id), enabled INTEGER NOT NULL DEFAULT 1);
                CREATE TABLE IF NOT EXISTS accounts (id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL REFERENCES tenants(id), name TEXT NOT NULL, enabled INTEGER NOT NULL DEFAULT 1);
                CREATE TABLE IF NOT EXISTS sessions (token TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id), expires_at REAL NOT NULL);
            """)
            for role_id, (name, scope, permissions) in BUILTIN_ROLES.items():
                conn.execute("INSERT OR IGNORE INTO roles VALUES (?,?,?,?,1)", (role_id, name, scope, json.dumps(sorted(permissions))))
            conn.execute("INSERT OR IGNORE INTO tenants VALUES ('default','默认租户')")
            if not conn.execute("SELECT 1 FROM users WHERE username='admin'").fetchone():
                if not initial_password:
                    raise ValueError("首次启动需要设置管理员密码")
                conn.execute("INSERT INTO users VALUES ('admin','admin',?,'admin',NULL,1)", (password_hash(initial_password),))

    @contextmanager
    def connection(self):
        conn = sqlite3.connect(self.path, timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def _principal(self, row):
        permissions = json.loads(row["permissions"])
        return {"id": row["id"], "username": row["username"], "role_id": row["role_id"], "role": row["role"],
                "tenant_id": row["tenant_id"], "global": row["scope"] == "global", "permissions": permissions,
                "routes": [path for path, permission in ROUTES.items() if permission in permissions]}

    def authenticate(self, username, password):
        with self.connection() as conn:
            row = conn.execute("""SELECT u.*,r.name role,r.scope,r.permissions FROM users u JOIN roles r ON r.id=u.role_id
                WHERE u.username=? AND u.enabled=1""", (username,)).fetchone()
            if not row or not verify_password(password, row["password"]):
                return None
            token = secrets.token_urlsafe(32)
            conn.execute("DELETE FROM sessions WHERE expires_at < ?", (time.time(),))
            conn.execute("INSERT INTO sessions VALUES (?,?,?)", (self.token_digest(token), row["id"], time.time()+86400))
            return token, self._principal(row)

    @staticmethod
    def token_digest(token):
        return hashlib.sha256(token.encode()).hexdigest()

    def session_user(self, token):
        if not token:
            return None
        with self.connection() as conn:
            row = conn.execute("""SELECT u.*,r.name role,r.scope,r.permissions FROM sessions s JOIN users u ON u.id=s.user_id
                JOIN roles r ON r.id=u.role_id WHERE s.token=? AND s.expires_at>? AND u.enabled=1""",
                (self.token_digest(token), time.time())).fetchone()
        return self._principal(row) if row else None

    def logout(self, token):
        with self.connection() as conn:
            conn.execute("DELETE FROM sessions WHERE token=?", (self.token_digest(token),))

    def tenants(self, actor):
        with self.connection() as conn:
            rows = conn.execute("SELECT * FROM tenants ORDER BY name" if actor["global"] else "SELECT * FROM tenants WHERE id=?", () if actor["global"] else (actor["tenant_id"],)).fetchall()
        return [dict(row) for row in rows]

    def create_tenant(self, name):
        if not str(name).strip():
            raise ValueError("请输入租户名称")
        tenant_id = uuid.uuid4().hex
        with self.connection() as conn:
            conn.execute("INSERT INTO tenants VALUES (?,?)", (tenant_id, str(name).strip()))
        return tenant_id

    def roles(self, actor):
        with self.connection() as conn:
            rows = conn.execute("SELECT * FROM roles ORDER BY builtin DESC,name").fetchall()
        result = []
        for row in rows:
            role = dict(row)
            role["permissions"] = json.loads(role["permissions"])
            if actor["global"] or (role["scope"] == "tenant" and set(role["permissions"]).issubset(actor["permissions"])):
                result.append(role)
        return result

    def save_role(self, data):
        name = str(data.get("name", "")).strip()
        permissions = set(data.get("permissions", []))
        if not name or not permissions or not permissions <= (ACCOUNT_PERMISSIONS | {"users.manage"}):
            raise ValueError("权限组名称或权限无效")
        permissions.update({p.replace(".write", ".read") for p in permissions if p.endswith(".write")})
        permissions.add("dashboard.read")
        role_id = str(data.get("id") or uuid.uuid4().hex)
        with self.connection() as conn:
            existing = conn.execute("SELECT builtin FROM roles WHERE id=?", (role_id,)).fetchone()
            if existing and existing["builtin"]:
                raise ValueError("内置权限组不可修改")
            conn.execute("""INSERT INTO roles VALUES (?,?,'tenant',?,0) ON CONFLICT(id) DO UPDATE SET name=excluded.name,permissions=excluded.permissions""",
                         (role_id, name, json.dumps(sorted(permissions))))
        return role_id

    def users(self, actor):
        with self.connection() as conn:
            sql = "SELECT u.id,u.username,u.enabled,u.role_id,u.tenant_id,r.name role,t.name tenant FROM users u JOIN roles r ON r.id=u.role_id LEFT JOIN tenants t ON t.id=u.tenant_id"
            rows = conn.execute(sql + (" ORDER BY u.username" if actor["global"] else " WHERE u.tenant_id=? ORDER BY u.username"), () if actor["global"] else (actor["tenant_id"],)).fetchall()
        return [dict(row) for row in rows]

    def save_user(self, actor, data):
        user_id = str(data.get("id") or uuid.uuid4().hex)
        username, password = str(data.get("username", "")).strip(), str(data.get("password", ""))
        role_id, tenant_id = data.get("role_id"), data.get("tenant_id")
        allowed = {role["id"]: role for role in self.roles(actor)}
        if user_id == "admin":
            raise ValueError("超级管理员不可在租户用户管理中修改")
        if not username or role_id not in allowed or allowed[role_id]["scope"] != "tenant":
            raise ValueError("用户名或权限组无效")
        if not actor["global"]:
            tenant_id = actor["tenant_id"]
        if tenant_id not in {tenant["id"] for tenant in self.tenants(actor)}:
            raise ValueError("请选择有效租户")
        with self.connection() as conn:
            existing = conn.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
            if existing and not actor["global"] and existing["tenant_id"] != actor["tenant_id"]:
                raise PermissionError("无权修改其他租户用户")
            if existing and not actor["global"] and existing["role_id"] not in allowed:
                raise PermissionError("无权修改权限更高的用户")
            if not password and not existing:
                raise ValueError("新用户需要设置密码")
            hashed = password_hash(password) if password else existing["password"]
            try:
                conn.execute("""INSERT INTO users VALUES (?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET username=excluded.username,
                    password=excluded.password,role_id=excluded.role_id,tenant_id=excluded.tenant_id,enabled=excluded.enabled""",
                    (user_id, username, hashed, role_id, tenant_id, int(bool(data.get("enabled", True)))))
            except sqlite3.IntegrityError as error:
                raise ValueError("用户名已存在或数据无效") from error
            if existing:
                conn.execute("DELETE FROM sessions WHERE user_id=?", (user_id,))
        return user_id

    def change_password(self, actor, old_password, new_password):
        if not new_password:
            raise ValueError("新密码不能为空")
        with self.connection() as conn:
            row = conn.execute("SELECT password FROM users WHERE id=?", (actor["id"],)).fetchone()
            if not verify_password(old_password, row["password"]):
                raise ValueError("原密码错误")
            conn.execute("UPDATE users SET password=? WHERE id=?", (password_hash(new_password), actor["id"]))
            conn.execute("DELETE FROM sessions WHERE user_id=?", (actor["id"],))

    def accounts(self, actor=None):
        with self.connection() as conn:
            query = "SELECT a.*, t.name tenant FROM accounts a JOIN tenants t ON t.id=a.tenant_id"
            if actor and not actor["global"]:
                rows = conn.execute(query + " WHERE a.tenant_id=? ORDER BY a.name", (actor["tenant_id"],)).fetchall()
            else:
                rows = conn.execute(query + " ORDER BY a.name").fetchall()
        return [dict(row) for row in rows]

    def save_account(self, actor, data):
        account_id = str(data.get("id") or uuid.uuid4().hex)
        name, tenant_id = str(data.get("name", "")).strip(), data.get("tenant_id")
        if not name:
            raise ValueError("请输入账号名称")
        if not actor["global"]:
            tenant_id = actor["tenant_id"]
        if tenant_id not in {tenant["id"] for tenant in self.tenants(actor)}:
            raise ValueError("请选择有效租户")
        with self.connection() as conn:
            existing = conn.execute("SELECT * FROM accounts WHERE id=?", (account_id,)).fetchone()
            if data.get("id") and not existing:
                raise ValueError("闲鱼账号不存在")
            if existing and existing["tenant_id"] != tenant_id:
                raise PermissionError("现有账号不可跨租户移动")
            conn.execute("""INSERT INTO accounts VALUES (?,?,?,?) ON CONFLICT(id) DO UPDATE SET name=excluded.name,enabled=excluded.enabled""",
                         (account_id, tenant_id, name, int(bool(data.get("enabled", True)))))
        return account_id
