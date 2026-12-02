# 최소 프롬프트 런타임: .prompt.md 읽기 -> gateway/config.json 프로바이더(로컬 Ollama 등) 호출 -> runs/에 결정적 로그 남기기
import datetime
import hashlib
import json
import os
import pathlib
import re
import sys
import urllib.error
import urllib.request

try:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = pathlib.Path(__file__).resolve().parent.parent


def load_provider(provider_name=None):
    cfg = json.loads((ROOT / "gateway" / "config.json").read_text(encoding="utf-8"))
    target = provider_name or cfg.get("default_provider")
    for p in cfg.get("providers", []):
        if p.get("name") == target:
            return p
    if cfg.get("providers"):
        return cfg["providers"][0]
    raise ValueError("No provider configured in gateway/config.json")


def parse_temperature(prompt_text, default=0.2):
    m = re.search(r"^\s*temperature:\s*([0-9.]+)\s*$", prompt_text, re.MULTILINE)
    return float(m.group(1)) if m else default


def call_gateway(provider, rendered_prompt, temperature=0.2, timeout=120):
    base_url = provider["base_url"].rstrip("/")
    url = f"{base_url}/chat/completions"
    api_key_env = (provider.get("api_key_env") or "").strip()
    api_key = os.environ.get(api_key_env, "") if api_key_env else "ollama"

    payload = {
        "model": provider["model"],
        "messages": [{"role": "user", "content": rendered_prompt}],
        "temperature": temperature,
        "stream": False,
    }
    headers = {"Content-Type": "application/json; charset=utf-8"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    req = urllib.request.Request(
        url,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    choices = data.get("choices") or []
    content = choices[0]["message"]["content"] if choices else ""
    return content, data.get("usage")


def run(prompt_path, variables, provider_name=None, dry_run=False):
    text = pathlib.Path(prompt_path).read_text(encoding="utf-8")
    for k, v in variables.items():
        text = text.replace("{" + k + "}", str(v))
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]
    provider = load_provider(provider_name)
    temperature = parse_temperature(text, default=0.2)

    out = {
        "prompt": str(prompt_path),
        "digest": digest,
        "provider": provider.get("name"),
        "model": provider.get("model"),
        "variables": variables,
        "rendered": text[:1000],
        "status": "dry-run" if dry_run else "pending",
        "response": "",
        "usage": None,
        "at": datetime.datetime.now().isoformat(),
    }

    if not dry_run:
        try:
            content, usage = call_gateway(provider, text, temperature=temperature)
            out["status"] = "ok"
            out["response"] = content
            out["usage"] = usage
        except Exception as e:
            out["status"] = "error"
            out["error"] = str(e)

    (ROOT / "runs").mkdir(exist_ok=True)
    (ROOT / "runs" / f"{digest}.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return out


if __name__ == "__main__":
    is_dry = "--dry-run" in sys.argv
    result = run(
        ROOT / "prompts" / "news" / "collect-verify.prompt.md",
        {"source_url": "https://example.com/news", "raw_text": "예시 뉴스 본문"},
        dry_run=is_dry,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
