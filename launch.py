"""本机工作台启动器。支持从新解压的项目创建独立环境。"""

import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import time
import venv
import webbrowser
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import ProxyHandler, build_opener

from settings import CONFIG, ROOT, PROJECT_KEY, BACKEND_VERSION

CLIENT = build_opener(ProxyHandler({}))
SERVER = CONFIG["server"]
URL = f"http://{SERVER['host']}:{SERVER['port']}"
PYTHON = ROOT / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def json_at(url, timeout=3):
    try:
        with CLIENT.open(url, timeout=timeout) as response:
            return json.load(response)
    except (OSError, ValueError):
        return {}


def prepare_python():
    if not PYTHON.exists():
        print("首次启动，正在创建 Python 虚拟环境……", flush=True)
        venv.create(ROOT / ".venv", with_pip=True)
    # 检查固定的直接依赖版本。环境已齐全时，离线启动不会访问软件源。
    probe = (
        "from importlib.metadata import version; from pathlib import Path; "
        "pins=[r.split('==') for r in Path('requirements.txt').read_text().splitlines() if r]; "
        "assert all(version(n)==v for n,v in pins)"
    )
    ready = subprocess.run([str(PYTHON), "-c", probe], cwd=ROOT, capture_output=True)
    if ready.returncode:
        print("正在安装 requirements.txt 中的依赖……", flush=True)
        subprocess.run(
            [str(PYTHON), "-m", "pip", "install", "-r", "requirements.txt"],
            cwd=ROOT,
            check=True,
        )


def prepare_model():
    llm = CONFIG["llm"]
    base = (os.getenv("LLM_BASE_URL") or llm["base_url"]).rstrip("/")
    if llm["provider"] != "ollama" or urlsplit(base).hostname not in {
        "localhost",
        "127.0.0.1",
        "::1",
    }:
        return
    health = json_at(base + "/api/tags", 1)
    if "models" not in health and shutil.which("ollama"):
        print("正在启动本地 Ollama 服务……", flush=True)
        model_env = dict(os.environ, OLLAMA_HOST=urlsplit(base).netloc)
        subprocess.Popen(
            ["ollama", "serve"],
            env=model_env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        for _ in range(25):
            health = json_at(base + "/api/tags", 1)
            if "models" in health:
                break
            time.sleep(0.4)
    model = os.getenv("LLM_MODEL") or llm["model"]
    names = {item["name"] for item in health.get("models", [])}
    if "models" not in health:
        print(
            "模型服务未连接，请安装并启动 Ollama，或在 config.json 配置其他模型。",
            flush=True,
        )
    elif model not in names and model + ":latest" not in names:
        print("本机缺少所配模型，请另开终端执行 ollama pull " + model, flush=True)


def start():
    if SERVER["host"] not in {"127.0.0.1", "localhost"}:
        raise ValueError("启动器仅支持本机 IPv4 回环地址。")
    running = json_at(URL + "/api/meta", 6)
    if running.get("app") == "avsend-workbench":
        if running.get("project") != PROJECT_KEY:
            raise RuntimeError(
                f"{URL} 正由另一个工作台目录使用。请停止原工作台，或修改本目录 config.json 的 server.port。"
            )
        if running.get("backendVersion") != BACKEND_VERSION:
            raise RuntimeError(
                f"{URL} 仍在运行旧版后端。请关闭原启动窗口，或在本目录执行 py -3 launch.py --stop，再双击启动工作台.cmd。"
            )
        prepare_model()
        webbrowser.open(URL)
        print("已打开正在运行的工作台 " + URL)
        return
    with socket.socket() as sock:
        if sock.connect_ex((SERVER["host"], SERVER["port"])) == 0:
            raise RuntimeError(
                "端口已被其他程序使用，请在 config.json 修改 server.port。"
            )
    prepare_python()
    if not shutil.which(CONFIG["reasoner"]["java"]):
        raise RuntimeError(
            "找不到 Java。请安装 JDK 或在 config.json 指定 java 可执行文件的绝对路径。"
        )
    prepare_model()
    service = subprocess.Popen([str(PYTHON), "-X", "utf8", "app.py"], cwd=ROOT)
    try:
        for _ in range(40):
            if service.poll() is not None:
                raise RuntimeError("Web 服务启动失败，请查看本窗口的错误信息。")
            started = json_at(URL + "/api/meta", 6)
            if started.get("project") == PROJECT_KEY and started.get("backendVersion") == BACKEND_VERSION:
                print("工作台已启动 " + URL + "，按 Ctrl+C 停止 Web 服务。", flush=True)
                webbrowser.open(URL)
                service.wait()
                return
            time.sleep(0.4)
        raise RuntimeError("启动超时，请检查终端和配置。")
    except KeyboardInterrupt:
        pass
    finally:
        if service.poll() is None:
            service.terminate()
            service.wait()


if __name__ == "__main__":
    try:
        if sys.argv[1:] == ["--stop"]:
            info = json_at(URL + "/api/meta", 7)
            if (
                info.get("app") != "avsend-workbench"
                or info.get("project") != PROJECT_KEY
            ):
                raise RuntimeError("当前地址没有运行本项目的服务。")
            os.kill(info["pid"], signal.SIGTERM)
            print("已停止本项目的 Web 服务。")
        else:
            start()
    except (OSError, RuntimeError, ValueError, subprocess.CalledProcessError) as exc:
        print("启动失败。", exc, file=sys.stderr)
        sys.exit(1)
