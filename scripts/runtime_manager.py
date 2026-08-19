from __future__ import annotations

import argparse
import ctypes
import json
import os
import re
import secrets
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parents[1]
API_PORT = 8000
CONTROL_PORT = 8001
LIBRE_PORT = 5000
API_BASE = f"http://127.0.0.1:{API_PORT}"
CONTROL_BASE = f"http://127.0.0.1:{CONTROL_PORT}"
LIBRE_BASE = f"http://127.0.0.1:{LIBRE_PORT}"
CLIENT_TTL_SECONDS = 90.0
IDLE_GRACE_SECONDS = 5.0
STARTUP_WITHOUT_CLIENT_SECONDS = 120.0
PROCESS_START_TIMEOUTS = {"api": 30.0, "libretranslate": 300.0}
RESTART_DELAYS = (1.0, 3.0, 10.0)
LOG_LIMIT_BYTES = 5 * 1024 * 1024


class LocalActivity:
    def __init__(
        self,
        ttl_seconds: float = CLIENT_TTL_SECONDS,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.ttl_seconds = ttl_seconds
        self.clock = clock
        self.clients: dict[str, float] = {}
        self.ever_connected = False
        self.lock = threading.Lock()

    def heartbeat(self, client_id: str) -> None:
        with self.lock:
            self.clients[client_id] = self.clock()
            self.ever_connected = True

    def release(self, client_id: str) -> None:
        with self.lock:
            self.clients.pop(client_id, None)

    def snapshot(self) -> tuple[int, bool]:
        now = self.clock()
        with self.lock:
            expired = [
                client_id
                for client_id, last_seen in self.clients.items()
                if now - last_seen > self.ttl_seconds
            ]
            for client_id in expired:
                self.clients.pop(client_id, None)
            return len(self.clients), self.ever_connected


class IdleShutdownPolicy:
    def __init__(
        self,
        grace_seconds: float = IDLE_GRACE_SECONDS,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.grace_seconds = grace_seconds
        self.clock = clock
        self.zero_since: float | None = None
        self.seen_client = False

    def update(self, active_clients: int, ever_connected: bool) -> bool:
        now = self.clock()
        self.seen_client = self.seen_client or ever_connected
        if not self.seen_client:
            self.zero_since = None
            return False
        if active_clients > 0:
            self.zero_since = None
            return False
        if self.zero_since is None:
            self.zero_since = now
            return False
        return now - self.zero_since >= self.grace_seconds


def restart_delay(failure_count: int) -> float | None:
    if failure_count <= 0:
        return 0.0
    if failure_count > len(RESTART_DELAYS):
        return None
    return RESTART_DELAYS[failure_count - 1]


def contains_language(text: str, language: str) -> bool:
    pattern = r"[\u3400-\u9fff]" if language == "zh" else r"[A-Za-z]"
    return re.search(pattern, text) is not None


def _json_request(
    url: str,
    *,
    method: str = "GET",
    payload: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    timeout: float = 1.5,
) -> Any:
    request_headers = {"Accept": "application/json", **(headers or {})}
    body = None
    if payload is not None:
        body = json.dumps(payload).encode("utf-8")
        request_headers["Content-Type"] = "application/json"
    request = urllib.request.Request(
        url,
        data=body,
        method=method,
        headers=request_headers,
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def _post_control(path: str, payload: dict[str, Any], timeout: float = 1.0) -> Any:
    return _json_request(
        f"{CONTROL_BASE}{path}",
        method="POST",
        payload=payload,
        timeout=timeout,
    )


def _rotate_log(path: Path) -> None:
    if not path.exists() or path.stat().st_size <= LOG_LIMIT_BYTES:
        return
    previous = path.with_suffix(path.suffix + ".1")
    previous.unlink(missing_ok=True)
    path.replace(previous)


class WindowsJob:
    """Best-effort job object that kills service children when the manager exits."""

    JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x00002000
    JOB_OBJECT_EXTENDED_LIMIT_INFORMATION_CLASS = 9

    def __init__(self) -> None:
        self.handle: int | None = None
        if os.name != "nt":
            return

        from ctypes import wintypes

        class IO_COUNTERS(ctypes.Structure):
            _fields_ = [
                ("ReadOperationCount", ctypes.c_ulonglong),
                ("WriteOperationCount", ctypes.c_ulonglong),
                ("OtherOperationCount", ctypes.c_ulonglong),
                ("ReadTransferCount", ctypes.c_ulonglong),
                ("WriteTransferCount", ctypes.c_ulonglong),
                ("OtherTransferCount", ctypes.c_ulonglong),
            ]

        class BASIC_LIMIT_INFORMATION(ctypes.Structure):
            _fields_ = [
                ("PerProcessUserTimeLimit", ctypes.c_longlong),
                ("PerJobUserTimeLimit", ctypes.c_longlong),
                ("LimitFlags", wintypes.DWORD),
                ("MinimumWorkingSetSize", ctypes.c_size_t),
                ("MaximumWorkingSetSize", ctypes.c_size_t),
                ("ActiveProcessLimit", wintypes.DWORD),
                ("Affinity", ctypes.c_size_t),
                ("PriorityClass", wintypes.DWORD),
                ("SchedulingClass", wintypes.DWORD),
            ]

        class EXTENDED_LIMIT_INFORMATION(ctypes.Structure):
            _fields_ = [
                ("BasicLimitInformation", BASIC_LIMIT_INFORMATION),
                ("IoInfo", IO_COUNTERS),
                ("ProcessMemoryLimit", ctypes.c_size_t),
                ("JobMemoryLimit", ctypes.c_size_t),
                ("PeakProcessMemoryUsed", ctypes.c_size_t),
                ("PeakJobMemoryUsed", ctypes.c_size_t),
            ]

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
        kernel32.CreateJobObjectW.restype = wintypes.HANDLE
        kernel32.SetInformationJobObject.argtypes = [
            wintypes.HANDLE,
            ctypes.c_int,
            ctypes.c_void_p,
            wintypes.DWORD,
        ]
        kernel32.SetInformationJobObject.restype = wintypes.BOOL
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle.restype = wintypes.BOOL
        handle = kernel32.CreateJobObjectW(None, None)
        if not handle:
            return
        information = EXTENDED_LIMIT_INFORMATION()
        information.BasicLimitInformation.LimitFlags = self.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        configured = kernel32.SetInformationJobObject(
            handle,
            self.JOB_OBJECT_EXTENDED_LIMIT_INFORMATION_CLASS,
            ctypes.byref(information),
            ctypes.sizeof(information),
        )
        if not configured:
            kernel32.CloseHandle(handle)
            return
        self.handle = int(handle)

    def assign(self, process: subprocess.Popen[Any]) -> None:
        if not self.handle or os.name != "nt":
            return
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
        kernel32.AssignProcessToJobObject.restype = wintypes.BOOL
        kernel32.AssignProcessToJobObject(
            wintypes.HANDLE(self.handle),
            wintypes.HANDLE(int(process._handle)),  # type: ignore[attr-defined]
        )

    def close(self) -> None:
        if self.handle and os.name == "nt":
            from ctypes import wintypes

            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
            kernel32.CloseHandle(wintypes.HANDLE(self.handle))
            self.handle = None


@dataclass
class ManagedProcess:
    name: str
    command: list[str]
    environment: dict[str, str]
    log_directory: Path
    process: subprocess.Popen[Any] | None = None
    started_at: float = 0.0
    failure_count: int = 0
    next_start_at: float = 0.0
    disabled: bool = False
    generation: int = 0
    ready_once: bool = False
    stdout_handle: Any = field(default=None, repr=False)
    stderr_handle: Any = field(default=None, repr=False)

    def start(self, job: WindowsJob) -> bool:
        if self.disabled or self.process is not None or time.monotonic() < self.next_start_at:
            return False
        self.log_directory.mkdir(parents=True, exist_ok=True)
        stdout_path = self.log_directory / f"{self.name}.stdout.log"
        stderr_path = self.log_directory / f"{self.name}.stderr.log"
        _rotate_log(stdout_path)
        _rotate_log(stderr_path)
        self.stdout_handle = stdout_path.open("a", encoding="utf-8")
        self.stderr_handle = stderr_path.open("a", encoding="utf-8")
        creation_flags = 0
        if os.name == "nt":
            creation_flags = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
        try:
            self.process = subprocess.Popen(
                self.command,
                cwd=PROJECT_ROOT,
                env=self.environment,
                stdin=subprocess.DEVNULL,
                stdout=self.stdout_handle,
                stderr=self.stderr_handle,
                creationflags=creation_flags,
            )
        except OSError:
            self._close_logs()
            self.record_failure()
            return False
        job.assign(self.process)
        self.started_at = time.monotonic()
        self.generation += 1
        self.ready_once = False
        return True

    def observe_exit(self) -> bool:
        if self.process is None or self.process.poll() is None:
            return False
        self.process = None
        self.ready_once = False
        self._close_logs()
        self.record_failure()
        return True

    def record_failure(self) -> None:
        self.failure_count += 1
        delay = restart_delay(self.failure_count)
        if delay is None:
            self.disabled = True
            return
        self.next_start_at = time.monotonic() + delay

    def mark_ready(self) -> None:
        self.failure_count = 0
        self.disabled = False
        self.ready_once = True

    def retry(self) -> None:
        self.failure_count = 0
        self.disabled = False
        self.next_start_at = 0.0

    def terminate(self) -> None:
        process = self.process
        self.process = None
        self.ready_once = False
        if process is None:
            self._close_logs()
            return
        if process.poll() is None:
            try:
                process.terminate()
                process.wait(timeout=5)
            except (OSError, subprocess.TimeoutExpired):
                if os.name == "nt":
                    subprocess.run(
                        ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                        stdin=subprocess.DEVNULL,
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        check=False,
                        creationflags=subprocess.CREATE_NO_WINDOW,
                    )
                else:
                    process.kill()
        self._close_logs()

    def _close_logs(self) -> None:
        for handle_name in ("stdout_handle", "stderr_handle"):
            handle = getattr(self, handle_name)
            if handle is not None:
                try:
                    handle.close()
                finally:
                    setattr(self, handle_name, None)


class ControlServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, address: tuple[str, int], manager: "RuntimeManager") -> None:
        self.manager = manager
        super().__init__(address, ControlHandler)


class ControlHandler(BaseHTTPRequestHandler):
    server: ControlServer

    def log_message(self, _format: str, *_args: Any) -> None:
        return

    def _send_json(self, payload: Any, status: int = 200) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0 or length > 16_384:
            return {}
        try:
            value = json.loads(self.rfile.read(length).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return {}
        return value if isinstance(value, dict) else {}

    def do_GET(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler API
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/ping":
            self._send_json({"ok": True})
            return
        if parsed.path == "/status":
            self._send_json(self.server.manager.status_snapshot())
            return
        if parsed.path in ("/", "/start"):
            mode = urllib.parse.parse_qs(parsed.query).get("mode", ["web"])[0]
            if mode not in ("web", "widget"):
                mode = "web"
            body = self.server.manager.render_start_page(mode).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        self._send_json({"error": "not_found"}, 404)

    def do_POST(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler API
        payload = self._read_json()
        if self.path == "/control/heartbeat":
            client_id = str(payload.get("clientId", ""))
            if not re.fullmatch(r"[A-Za-z0-9_-]{8,128}", client_id):
                self._send_json({"error": "invalid_client"}, 422)
                return
            self.server.manager.control_activity.heartbeat(client_id)
            self._send_json({"ok": True})
            return
        if self.path == "/control/release":
            self.server.manager.control_activity.release(str(payload.get("clientId", "")))
            self._send_json({"ok": True})
            return
        if self.path == "/open":
            mode = str(payload.get("mode", "web"))
            if mode not in ("web", "widget"):
                mode = "web"
            threading.Thread(
                target=self.server.manager.open_window,
                args=(mode,),
                daemon=True,
            ).start()
            self._send_json({"ok": True})
            return
        if self.path == "/retry":
            self.server.manager.retry_services()
            self._send_json({"ok": True})
            return
        if self.path == "/shutdown":
            self.server.manager.stop_event.set()
            self._send_json({"ok": True})
            return
        self._send_json({"error": "not_found"}, 404)


class RuntimeManager:
    def __init__(self) -> None:
        self.control_token = secrets.token_urlsafe(32)
        self.control_activity = LocalActivity()
        self.idle_policy = IdleShutdownPolicy()
        self.stop_event = threading.Event()
        self.status_lock = threading.Lock()
        self.started_at = time.monotonic()
        self.status: dict[str, Any] = {
            "api": {"state": "starting", "message": "正在启动应用服务"},
            "dictionary": {"state": "starting", "message": "正在载入词典"},
            "translationService": {"state": "starting", "message": "正在启动本地翻译服务"},
            "models": {"state": "starting", "message": "正在载入中英模型"},
            "ready": False,
            "error": "",
            "targets": {
                "web": f"{API_BASE}/",
                "widget": f"{API_BASE}/?widget=1",
            },
        }
        self.job = WindowsJob()
        self.server: ControlServer | None = None
        self.api_health: dict[str, Any] | None = None
        self.languages_ready = False
        self.models_ready = False
        self.libre_generation = 0
        self.log_directory = PROJECT_ROOT / "data" / "logs"
        self.services = self._make_services()

    def _make_services(self) -> dict[str, ManagedProcess]:
        api_python = PROJECT_ROOT / ".venv" / "Scripts" / "python.exe"
        libre_executable = (
            PROJECT_ROOT / ".venv-libretranslate" / "Scripts" / "libretranslate.exe"
        )
        api_environment = os.environ.copy()
        api_environment.update(
            {
                "APP_STATIC_DIR": str(PROJECT_ROOT / "web" / "dist"),
                "PYTHONPATH": str(PROJECT_ROOT / "server"),
                "PYTHONUNBUFFERED": "1",
                "RUNTIME_CONTROL_TOKEN": self.control_token,
            }
        )
        libre_root = PROJECT_ROOT / "data" / "libretranslate"
        libre_environment = os.environ.copy()
        libre_environment.update(
            {
                "XDG_DATA_HOME": str(libre_root / "data"),
                "XDG_CONFIG_HOME": str(libre_root / "config"),
                "XDG_CACHE_HOME": str(libre_root / "cache"),
                "PYTHONUNBUFFERED": "1",
            }
        )
        return {
            "api": ManagedProcess(
                "api",
                [
                    str(api_python),
                    "-m",
                    "uvicorn",
                    "app.main:app",
                    "--app-dir",
                    str(PROJECT_ROOT / "server"),
                    "--host",
                    "127.0.0.1",
                    "--port",
                    str(API_PORT),
                ],
                api_environment,
                self.log_directory,
            ),
            "libretranslate": ManagedProcess(
                "libretranslate",
                [
                    str(libre_executable),
                    "--host",
                    "127.0.0.1",
                    "--port",
                    str(LIBRE_PORT),
                    "--load-only",
                    "en,zh",
                    "--disable-files-translation",
                    "--disable-web-ui",
                ],
                libre_environment,
                self.log_directory,
            ),
        }

    def prerequisites(self) -> list[str]:
        required = [
            self.services["api"].command[0],
            self.services["libretranslate"].command[0],
            str(PROJECT_ROOT / "web" / "dist" / "index.html"),
        ]
        return [path for path in required if not Path(path).is_file()]

    def status_snapshot(self) -> dict[str, Any]:
        with self.status_lock:
            return json.loads(json.dumps(self.status, ensure_ascii=False))

    def _set_component(self, name: str, state: str, message: str) -> None:
        with self.status_lock:
            self.status[name] = {"state": state, "message": message}

    def _set_summary(self, ready: bool, error: str = "") -> None:
        with self.status_lock:
            self.status["ready"] = ready
            self.status["error"] = error

    def retry_services(self) -> None:
        for service in self.services.values():
            service.retry()
        self._set_summary(False)

    def open_window(self, mode: str) -> None:
        start_url = f"{CONTROL_BASE}/start?mode={urllib.parse.quote(mode)}"
        if mode == "widget":
            chrome = Path(os.environ.get("LOCALAPPDATA", "")) / "Google" / "Chrome" / "Application" / "chrome.exe"
            if chrome.is_file():
                flags = 0
                if os.name == "nt":
                    flags = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS
                subprocess.Popen(
                    [str(chrome), f"--app={start_url}", "--new-window"],
                    cwd=PROJECT_ROOT,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    creationflags=flags,
                    close_fds=True,
                )
                return
        if os.name == "nt":
            os.startfile(start_url)  # type: ignore[attr-defined]
        else:
            import webbrowser

            webbrowser.open(start_url)

    def render_start_page(self, mode: str) -> str:
        mode_json = json.dumps(mode)
        return f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>辞镜正在启动</title>
  <style>
    :root {{ color-scheme: light; font-family: Inter, "Microsoft YaHei", sans-serif; background: #edf3ef; color: #163f3d; }}
    * {{ box-sizing: border-box; }}
    body {{ margin: 0; min-height: 100vh; display: grid; place-items: center; padding: 24px; }}
    main {{ width: min(520px, 100%); padding: 30px; border: 1px solid #d7e2dc; border-radius: 22px; background: #fffefa; box-shadow: 0 20px 60px rgba(16,63,61,.14); }}
    header {{ display: flex; align-items: center; gap: 14px; margin-bottom: 24px; }}
    .mark {{ display: grid; place-items: center; width: 48px; height: 48px; border-radius: 14px 14px 14px 4px; background: #124c49; color: white; font: 28px Georgia, serif; }}
    h1 {{ margin: 0; font-size: 1.25rem; }}
    header p {{ margin: 5px 0 0; color: #6b7e78; font-size: .86rem; }}
    ul {{ display: grid; gap: 10px; margin: 0; padding: 0; list-style: none; }}
    li {{ display: grid; grid-template-columns: 12px 1fr; align-items: center; gap: 12px; padding: 13px 14px; border-radius: 12px; background: #f4f7f4; }}
    .dot {{ width: 9px; height: 9px; border-radius: 50%; background: #c7b48d; box-shadow: 0 0 0 4px rgba(199,180,141,.15); }}
    li.ready .dot {{ background: #45a46f; box-shadow: 0 0 0 4px rgba(69,164,111,.13); }}
    li.error .dot {{ background: #c35b45; box-shadow: 0 0 0 4px rgba(195,91,69,.13); }}
    strong {{ display: block; font-size: .92rem; }}
    small {{ display: block; margin-top: 3px; color: #74857f; }}
    #summary {{ min-height: 22px; margin: 20px 2px 0; color: #667a74; font-size: .86rem; }}
    #error {{ display: none; margin-top: 14px; padding: 12px; border: 1px solid #efc2b5; border-radius: 10px; background: #fff1eb; color: #9a3f2c; font-size: .84rem; white-space: pre-wrap; }}
    button {{ display: none; margin-top: 12px; border: 0; border-radius: 10px; padding: 10px 15px; color: white; background: #155b56; cursor: pointer; }}
  </style>
</head>
<body>
<main>
  <header><span class="mark">辞</span><div><h1>辞镜正在准备</h1><p>页面已打开，服务将在本机按需加载</p></div></header>
  <ul>
    <li id="api"><span class="dot"></span><div><strong>应用服务</strong><small>正在启动</small></div></li>
    <li id="dictionary"><span class="dot"></span><div><strong>学习词典</strong><small>正在载入</small></div></li>
    <li id="translationService"><span class="dot"></span><div><strong>本地翻译服务</strong><small>正在启动</small></div></li>
    <li id="models"><span class="dot"></span><div><strong>中英双向模型</strong><small>正在载入</small></div></li>
  </ul>
  <p id="summary">首次打开需要载入本地模型，请稍候…</p>
  <div id="error"></div>
  <button id="retry" type="button">重新尝试</button>
</main>
<script>
  const mode = {mode_json};
  const clientId = (crypto.randomUUID ? crypto.randomUUID() : `startup_${{Date.now()}}_${{Math.random().toString(36).slice(2)}}`);
  let released = false;
  const post = (path, body) => fetch(path, {{method: "POST", headers: {{"Content-Type": "application/json"}}, body: JSON.stringify(body), keepalive: true}});
  const heartbeat = () => post("/control/heartbeat", {{clientId}}).catch(() => undefined);
  const release = () => {{ if (released) return; released = true; const data = JSON.stringify({{clientId}}); if (navigator.sendBeacon) navigator.sendBeacon("/control/release", new Blob([data], {{type:"application/json"}})); else post("/control/release", {{clientId}}); }};
  addEventListener("pagehide", release);
  heartbeat();
  setInterval(heartbeat, 5000);
  const labels = {{api:"应用服务", dictionary:"学习词典", translationService:"本地翻译服务", models:"中英双向模型"}};
  async function poll() {{
    try {{
      const status = await fetch("/status", {{cache:"no-store"}}).then(response => response.json());
      for (const key of Object.keys(labels)) {{
        const item = document.getElementById(key);
        const value = status[key];
        item.className = value.state;
        item.querySelector("small").textContent = value.message;
      }}
      const error = document.getElementById("error");
      const retry = document.getElementById("retry");
      error.style.display = status.error ? "block" : "none";
      error.textContent = status.error || "";
      retry.style.display = status.error ? "inline-block" : "none";
      if (status.ready) {{
        document.getElementById("summary").textContent = "准备完成，正在进入辞镜…";
        location.replace(status.targets[mode]);
        return;
      }}
    }} catch {{ document.getElementById("summary").textContent = "正在连接本地运行管理器…"; }}
    setTimeout(poll, 750);
  }}
  document.getElementById("retry").addEventListener("click", () => post("/retry", {{}}).then(() => {{ document.getElementById("retry").style.display="none"; }}));
  poll();
</script>
</body>
</html>"""

    def _probe_api(self) -> dict[str, Any] | None:
        try:
            value = _json_request(f"{API_BASE}/api/v1/health", timeout=4.0)
        except (OSError, ValueError, urllib.error.URLError):
            return None
        return value if isinstance(value, dict) else None

    def _probe_languages(self) -> bool:
        try:
            value = _json_request(f"{LIBRE_BASE}/languages", timeout=1.0)
        except (OSError, ValueError, urllib.error.URLError):
            return False
        if not isinstance(value, list):
            return False
        codes = {item.get("code") for item in value if isinstance(item, dict)}
        return "en" in codes and bool({"zh", "zh-Hans"} & codes)

    def _probe_models(self) -> bool:
        checks = (("hello", "en", "zh"), ("你好", "zh", "en"))
        for text, source, target in checks:
            try:
                value = _json_request(
                    f"{LIBRE_BASE}/translate",
                    method="POST",
                    payload={"q": text, "source": source, "target": target, "format": "text"},
                    timeout=30.0,
                )
            except (OSError, ValueError, urllib.error.URLError):
                return False
            translated = value.get("translatedText") if isinstance(value, dict) else None
            if not isinstance(translated, str) or not contains_language(translated, target):
                return False
        return True

    def _api_activity(self) -> tuple[int, bool]:
        try:
            value = _json_request(
                f"{API_BASE}/api/v1/runtime/activity",
                headers={"X-Runtime-Token": self.control_token},
                timeout=0.75,
            )
        except (OSError, ValueError, urllib.error.URLError):
            return 0, False
        if not isinstance(value, dict):
            return 0, False
        return int(value.get("activeClients", 0)), bool(value.get("everConnected", False))

    def _update_readiness(self) -> None:
        api_service = self.services["api"]
        libre_service = self.services["libretranslate"]
        self.api_health = self._probe_api()
        if self.api_health:
            api_service.mark_ready()
            self._set_component("api", "ready", "应用服务已连接")
            if self.api_health.get("dictionaryReady"):
                self._set_component("dictionary", "ready", "词典数据已就绪")
            else:
                self._set_component("dictionary", "error", "词典数据不可用")
        elif api_service.disabled:
            self._set_component("api", "error", "应用服务连续启动失败")
            self._set_component("dictionary", "error", "无法连接词典")
        else:
            self._set_component("api", "starting", "正在启动应用服务")
            self._set_component("dictionary", "starting", "等待应用服务")

        if libre_service.generation != self.libre_generation:
            self.libre_generation = libre_service.generation
            self.languages_ready = False
            self.models_ready = False
        self.languages_ready = self._probe_languages()
        if self.languages_ready:
            libre_service.mark_ready()
            self._set_component("translationService", "ready", "LibreTranslate 已连接")
            if not self.models_ready:
                self._set_component("models", "starting", "正在验证中英双向模型")
                self.models_ready = self._probe_models()
            if self.models_ready:
                self._set_component("models", "ready", "中英双向翻译已就绪")
        elif libre_service.disabled:
            self._set_component("translationService", "error", "本地翻译服务连续启动失败")
            self._set_component("models", "error", "模型无法载入")
        else:
            self._set_component("translationService", "starting", "正在启动本地翻译服务")
            self._set_component("models", "starting", "等待模型载入")

        ready = bool(
            self.api_health
            and self.api_health.get("dictionaryReady")
            and self.languages_ready
            and self.models_ready
        )
        errors = [service.name for service in self.services.values() if service.disabled]
        error = ""
        if errors:
            error = (
                f"{', '.join(errors)} 连续启动失败。\n"
                f"请查看日志：{self.log_directory}"
            )
        self._set_summary(ready, error)

    def _observe_processes(self) -> None:
        for service in self.services.values():
            service.observe_exit()
            if service.process is not None:
                timeout = PROCESS_START_TIMEOUTS[service.name]
                if not service.ready_once and time.monotonic() - service.started_at > timeout:
                    service.terminate()
                    service.record_failure()
            service.start(self.job)

    def run(self, initial_mode: str) -> int:
        missing = self.prerequisites()
        if missing:
            print("缺少按需运行所需文件：", file=sys.stderr)
            for path in missing:
                print(f"  {path}", file=sys.stderr)
            return 2
        try:
            self.server = ControlServer(("127.0.0.1", CONTROL_PORT), self)
        except OSError:
            try:
                _post_control("/open", {"mode": initial_mode})
                return 0
            except (OSError, ValueError, urllib.error.URLError):
                print(f"控制端口 {CONTROL_PORT} 已被其他程序占用。", file=sys.stderr)
                return 3

        server_thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        server_thread.start()
        self.open_window(initial_mode)
        try:
            while not self.stop_event.wait(0.75):
                self._observe_processes()
                self._update_readiness()
                control_count, control_ever = self.control_activity.snapshot()
                api_count, api_ever = self._api_activity()
                if self.idle_policy.update(control_count + api_count, control_ever or api_ever):
                    break
                if (
                    not self.idle_policy.seen_client
                    and time.monotonic() - self.started_at > STARTUP_WITHOUT_CLIENT_SECONDS
                ):
                    break
        finally:
            self.stop_event.set()
            for service in self.services.values():
                service.terminate()
            self.job.close()
            if self.server is not None:
                self.server.shutdown()
                self.server.server_close()
            server_thread.join(timeout=2)
        return 0


def notify_existing(mode: str) -> bool:
    try:
        _json_request(f"{CONTROL_BASE}/ping", timeout=0.5)
        _post_control("/open", {"mode": mode})
    except (OSError, ValueError, urllib.error.URLError):
        return False
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description="辞镜按需运行管理器")
    parser.add_argument("--mode", choices=("web", "widget"), default="web")
    parser.add_argument("--shutdown", action="store_true")
    parser.add_argument("--status", action="store_true")
    args = parser.parse_args()
    if args.shutdown:
        try:
            _post_control("/shutdown", {})
            return 0
        except (OSError, ValueError, urllib.error.URLError):
            return 1
    if args.status:
        try:
            status = _json_request(f"{CONTROL_BASE}/status", timeout=1.0)
        except (OSError, ValueError, urllib.error.URLError):
            print(json.dumps({"running": False}, ensure_ascii=False))
            return 1
        print(json.dumps({"running": True, **status}, ensure_ascii=False, indent=2))
        return 0
    if notify_existing(args.mode):
        return 0
    return RuntimeManager().run(args.mode)


if __name__ == "__main__":
    raise SystemExit(main())
