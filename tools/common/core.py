from __future__ import annotations
import contextlib
import difflib
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
import time
import unicodedata
import uuid
from datetime import datetime, timezone


class ToolError(Exception):
    def __init__(self, code, message, *, retryable=False, refs=None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.retryable = retryable
        self.refs = refs or []


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def digest(value):
    raw = value if isinstance(value, bytes) else canonical(value).encode("utf-8")
    return "sha256:" + hashlib.sha256(raw).hexdigest()


def text_hash(text):
    normalized = unicodedata.normalize("NFC", str(text)).replace("\r\n", "\n").replace("\r", "\n")
    return "sha256:" + hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def now():
    return datetime.now(timezone.utc).isoformat()


def load_json(path):
    path = Path(path)
    try:
        with path.open("r", encoding="utf-8-sig") as f:
            return json.load(f)
    except FileNotFoundError:
        raise ToolError("not_found", f"文件不存在: {path}", refs=[str(path)])
    except json.JSONDecodeError as e:
        raise ToolError("invalid_json", f"JSON 解析失败: {path}: {e}", refs=[str(path)])


def load_structured(path):
    """加载 JSON；直接读 YAML 时按需导入 PyYAML（可选依赖，核心工具仍零第三方依赖）。

    没有安装 PyYAML 却传入 .yaml/.yml 时，报 yaml_unavailable 并给出可操作指引，
    而不是静默当成空配置。
    """
    path = Path(path)
    if path.suffix.lower() not in (".yaml", ".yml"):
        return load_json(path)
    try:
        import yaml  # type: ignore
    except ImportError:
        raise ToolError(
            "yaml_unavailable",
            f"直接读取 YAML 需要可选依赖 PyYAML: {path}；可 `pip install pyyaml`，"
            "或把对应配置段（如 runtime.model_preferences）另存为 JSON 传入。"
            "工具核心不依赖 YAML。",
            refs=[str(path)],
        )
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        raise ToolError("not_found", f"文件不存在: {path}", refs=[str(path)])
    except Exception as e:  # yaml.YAMLError 等
        raise ToolError("invalid_yaml", f"YAML 解析失败: {path}: {e}", refs=[str(path)])
    return data if data is not None else {}


LOCAL_MARKERS_FILE = ".local-markers.json"


def local_markers(root_dir):
    """读 `<root>/.local-markers.json` 里的不公开专有名词（该文件不入库）。

    公开仓库里不放具体项目名与角色名；本地留一份，泄漏拦截能力照旧。
    文件缺失或格式不对时返回空列表，不阻断校验。
    """
    path = Path(root_dir) / LOCAL_MARKERS_FILE
    if not path.is_file():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError):
        return []
    raw = data.get("markers") if isinstance(data, dict) else data
    if not isinstance(raw, list):
        return []
    return [str(m).strip() for m in raw if str(m).strip()]


def atomic_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            json.dump(value, f, ensure_ascii=False, indent=2, sort_keys=True)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def atomic_text(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def append_jsonl(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="\n") as f:
        f.write(canonical(value) + "\n")
        f.flush()
        os.fsync(f.fileno())


def read_jsonl(path):
    path = Path(path)
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8-sig") as f:
        return [json.loads(line) for line in f if line.strip()]


@contextlib.contextmanager
def _reap_stale_lock(lock_path, stale_after):
    """锁文件 mtime 超过 stale_after → 持有者已崩溃，强制接管。"""
    try:
        st = lock_path.stat()
    except FileNotFoundError:
        return
    if time.time() - st.st_mtime > stale_after:
        with contextlib.suppress(OSError):
            lock_path.unlink()


def _reap_stale_tickets(qdir, stale_after, keep_name, lock_exists):
    """持锁者已消失时，清掉孤儿排队票，避免队首永久卡死。"""
    if lock_exists:
        return
    now_ts = time.time()
    for p in qdir.glob("*.ticket"):
        if p.name == keep_name:
            continue
        with contextlib.suppress(OSError):
            if now_ts - p.stat().st_mtime > stale_after:
                p.unlink()


@contextlib.contextmanager
def file_lock(path, *, timeout=90.0, retries=3, stale_after=900.0):
    """单文件先进先出（FIFO）排队锁；不依赖常驻进程或服务。

    保护完整的「读取 → 修改 → 写回」事务。

    - 排队：每竞争者写一张票到 `<lock>.queue/`，票名以 20 位纳秒戳开头，
      按名排序即先后次序；只有队首才能去抢锁文件，因此严格先进先出。
    - 互斥：队首用 `O_CREAT|O_EXCL` 原子创建锁文件，创建成功即持锁。
    - 容错：锁文件 mtime 超过 `stale_after` 判定持有者崩溃，强制接管；
      持锁者消失后，孤儿票同规则清理。
    - 重试：单轮等待 `timeout` 秒未果则重新排队，共 `retries` 轮，
      仍失败抛可重试的 `lock_timeout`。

    并发写入必须走这条队列，不要用并发提速绕过它 —— 编号分配一旦撞号，
    后续所有引用都会指向错的资产，且极难反查。
    """
    lock_path = Path(path)
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    qdir = lock_path.parent / (lock_path.name + ".queue")
    qdir.mkdir(parents=True, exist_ok=True)

    ticket = qdir / f"{time.time_ns():020d}-{os.getpid():08d}-{uuid.uuid4().hex[:8]}.ticket"
    acquired = False
    try:
        for _ in range(max(1, retries)):
            ticket.write_text(f"{os.getpid()} {time.time():.3f}\n", encoding="utf-8")
            deadline = time.monotonic() + timeout
            while True:
                lock_exists = lock_path.exists()
                if lock_exists:
                    _reap_stale_lock(lock_path, stale_after)
                _reap_stale_tickets(qdir, stale_after, ticket.name, lock_path.exists())
                names = sorted(p.name for p in qdir.glob("*.ticket"))
                if not names or names[0] == ticket.name:
                    try:
                        fd = os.open(str(lock_path), os.O_CREAT | os.O_EXCL | os.O_RDWR)
                    except FileExistsError:
                        pass
                    else:
                        with os.fdopen(fd, "wb") as f:
                            f.write(f"{os.getpid()} {time.time():.3f}\n".encode("utf-8"))
                        acquired = True
                        break
                if time.monotonic() > deadline:
                    break
                # 队首密集轮询、排队位稀疏轮询，降低无谓 CPU
                time.sleep(0.006 if names and names[0] == ticket.name else 0.02)
            if acquired:
                break
        if not acquired:
            raise ToolError(
                "lock_timeout",
                f"排队 {retries} 轮仍未取得锁（并发过高或锁文件残留）: {lock_path}",
                retryable=True,
                refs=[str(lock_path)],
            )
        yield
    finally:
        if acquired:
            with contextlib.suppress(FileNotFoundError):
                lock_path.unlink()
        with contextlib.suppress(FileNotFoundError):
            ticket.unlink()


def artifact(kind, ident, path, producer, status="done", version="1"):
    path = Path(path)
    value_hash = digest(path.read_bytes()) if path.exists() and path.is_file() else digest({"uri": str(path)})
    return {"kind": kind, "id": ident, "schema_version": "1", "version": version,
            "uri": str(path.resolve()), "hash": value_hash, "producer": producer, "status": status}


def issue(code, owner, message, refs=None, retryable=False, next_action=""):
    return {"code": code, "owner": owner, "message": message, "refs": refs or [],
            "retryable": retryable, "next_action": next_action}


def require(condition, code, message, refs=None):
    if not condition:
        raise ToolError(code, message, refs=refs)


def validate_schema(value, schema, path="$"):
    """Small JSON-Schema subset used by this package: type/required/properties/items/enum."""
    problems = []
    expected = schema.get("type")
    if expected:
        mapping = {"object": dict, "array": list, "string": str, "boolean": bool, "number": (int, float), "integer": int}
        typ = mapping.get(expected)
        if typ and not isinstance(value, typ) or expected == "integer" and isinstance(value, bool) or expected == "number" and isinstance(value, bool):
            return [f"{path}: 应为 {expected}"]
    if "enum" in schema and value not in schema["enum"]:
        problems.append(f"{path}: 不在枚举 {schema['enum']}")
    if isinstance(value, dict):
        for key in schema.get("required", []):
            if key not in value:
                problems.append(f"{path}: 缺字段 {key}")
        for key, child in schema.get("properties", {}).items():
            if key in value:
                problems.extend(validate_schema(value[key], child, f"{path}.{key}"))
    if isinstance(value, list) and "items" in schema:
        for idx, item in enumerate(value):
            problems.extend(validate_schema(item, schema["items"], f"{path}[{idx}]"))
    return problems


def deep_copy(value):
    return json.loads(canonical(value))


def pointer_parts(pointer):
    if pointer in ("", "/"):
        return []
    if not pointer.startswith("/"):
        raise ToolError("invalid_delta_path", f"StateDelta 使用 JSON Pointer: {pointer}")
    return [p.replace("~1", "/").replace("~0", "~") for p in pointer[1:].split("/")]


def apply_delta(document, delta):
    parts = pointer_parts(delta["path"])
    if not parts:
        if delta["op"] != "set":
            raise ToolError("invalid_delta", "根路径只支持 set")
        return deep_copy(delta.get("value"))
    parent = document
    for part in parts[:-1]:
        if isinstance(parent, list):
            parent = parent[int(part)]
        else:
            if part not in parent or not isinstance(parent[part], (dict, list)):
                parent[part] = {}
            parent = parent[part]
    key = parts[-1]
    op = delta["op"]
    if op == "set":
        if isinstance(parent, list):
            if key == "-":
                parent.append(deep_copy(delta.get("value")))
            else:
                parent[int(key)] = deep_copy(delta.get("value"))
        else:
            parent[key] = deep_copy(delta.get("value"))
    elif op in ("add", "append"):
        target = parent[int(key)] if isinstance(parent, list) else parent.get(key)
        if op == "append" or isinstance(target, list):
            if target is None:
                target = []
                parent[key] = target
            target.append(deep_copy(delta.get("value")))
        elif isinstance(parent, list):
            parent.insert(int(key), deep_copy(delta.get("value")))
        else:
            parent[key] = deep_copy(delta.get("value"))
    elif op == "remove":
        if isinstance(parent, list):
            parent.pop(int(key))
        else:
            parent.pop(key, None)
    else:
        raise ToolError("invalid_delta", f"不支持的操作: {op}")
    return document


def minimal_diff(before, after):
    return list(difflib.unified_diff(str(before).splitlines(), str(after).splitlines(),
                                     fromfile="expected", tofile="actual", lineterm=""))


def run_command(handler):
    try:
        result = handler()
        print(canonical({"status": "ok", **result}))
        return 0
    except ToolError as e:
        print(canonical({"status": "error", "error": issue(e.code, "tool", e.message, e.refs, e.retryable)}))
        return 1
