"""启动 Web 服务后运行本例。通过进度接口观察分文件本体、计划和执行结果。"""

import json
from urllib.request import ProxyHandler, Request, build_opener

from settings import CONFIG

server = CONFIG["server"]
base = f"http://{server['host']}:{server['port']}"
client = build_opener(ProxyHandler({}))


def post(path, data):
    req = Request(
        base + path,
        data=json.dumps(data, ensure_ascii=False).encode(),
        headers={"Content-Type": "application/json"},
    )
    return client.open(req, timeout=300)


def main():
    selection = {
        "ontology": "send-core.owl", "modules": ["send-swrl.owl"],
        "template": "templates.json", "rules": "business_rules.json",
    }
    with post("/api/meta", {"selection": selection}) as response:
        meta = json.load(response)
    sample = next(item for item in meta["examples"] if item["name"] == "发送端口缺失")
    payload = {
        "text": sample["text"],
        "context": sample["context"],
        "mode": "agents",
        "selection": meta["knowledge"]["selection"],
        "revision": meta["knowledge"]["revision"],
        "workflowRevision": meta["workflow"]["revision"],
    }
    print(payload["text"], flush=True)
    with post("/api/analyze/stream", payload) as response:
        for line in response:
            event = json.loads(line)
            if event["type"] == "error":
                raise RuntimeError(event["error"])
            if event["type"] != "result":
                print(event, flush=True)
                continue
            result = event["result"]
            print("总体判定", result["overall"], "耗时", result["elapsed"])
            for item in result["rules"]:
                if item["status"] in ("不满足", "待判定"):
                    print(item["id"], item["status"], item["advice"])
            print("推理结果", result["owl"])
            if result.get("exportUrl"):
                print("导出实例", base + result["exportUrl"])
            return
    raise RuntimeError("连接在收到最终结果前已断开")


if __name__ == "__main__":
    main()
