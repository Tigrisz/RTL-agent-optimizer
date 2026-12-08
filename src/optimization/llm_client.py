import json
import os
import re
import socket
import subprocess
import tempfile
import urllib.error
import urllib.request
from pathlib import Path


class LLMError(Exception):
    def __init__(self, kind, msg):
        self.kind = kind
        super().__init__(msg)


def load_env(path):
    p = Path(path)
    if not p.is_file():
        return
    for line in p.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip("\"'"))


_AUTO_INTERFACE_CACHE = None
_VIRTUAL_IFACE_PREFIXES = (
    "lo", "tun", "tap", "wg", "ppp", "docker", "br-", "veth", "tailscale", "utun", "virbr",
)


def _parse_default_interface(route_text):
    """Parse non-TUN default IPv4 route interface from `ip -4 route show` output."""
    candidates = []
    for line in (route_text or "").splitlines():
        line = line.strip()
        if not line.startswith("default "):
            continue
        m_dev = re.search(r"\bdev\s+(\S+)", line)
        if not m_dev:
            continue
        dev = m_dev.group(1)
        if dev == "lo" or dev.startswith(_VIRTUAL_IFACE_PREFIXES):
            continue
        m_metric = re.search(r"\bmetric\s+(\d+)", line)
        metric = int(m_metric.group(1)) if m_metric else 0
        candidates.append((metric, dev))
    if not candidates:
        return ""
    candidates.sort(key=lambda item: item[0])
    return candidates[0][1]


def _resolve_interface(iface_value):
    global _AUTO_INTERFACE_CACHE
    val = (iface_value or "").strip()
    if not val:
        return ""
    if val.lower() != "auto":
        return val
    if _AUTO_INTERFACE_CACHE is not None:
        return _AUTO_INTERFACE_CACHE
    try:
        proc = subprocess.run(
            ["ip", "-4", "route", "show"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        if proc.returncode == 0:
            _AUTO_INTERFACE_CACHE = _parse_default_interface(proc.stdout)
            return _AUTO_INTERFACE_CACHE
    except (OSError, subprocess.SubprocessError):
        pass
    _AUTO_INTERFACE_CACHE = ""
    return ""


def _parse_json_object(text):
    """Parse a JSON object cleanly, recovering from trailing text / markdown fences / raw Verilog fallback."""
    raw = (text or "").strip()
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw)
    try:
        obj = json.loads(cleaned)
        if isinstance(obj, dict):
            return obj
    except ValueError:
        pass
    start = cleaned.find("{")
    if start >= 0:
        try:
            decoder = json.JSONDecoder()
            obj, _end = decoder.raw_decode(cleaned, start)
            if isinstance(obj, dict):
                return obj
        except ValueError:
            pass

    # Fallback 1: recover escaped `"rtl": "module ... endmodule..."` from malformed/truncated JSON.
    esc_rtl = re.search(r'"rtl"\s*:\s*"((?:[^"\\]|\\.)*?endmodule(?:[^"\\]|\\.)*?)(?:"|$)', raw, re.S)
    if esc_rtl:
        frag = esc_rtl.group(1)
        try:
            unescaped = json.loads('"' + frag + '"')
        except ValueError:
            unescaped = (
                frag.replace("\\r\\n", "\n")
                .replace("\\n", "\n")
                .replace("\\t", "\t")
                .replace('\\"', '"')
                .replace("\\\\", "\\")
            )
        if re.search(r"\bmodule\b", unescaped) and re.search(r"\bendmodule\b", unescaped):
            return {"rtl": unescaped.strip(), "strategy": "recovered_from_escaped_json", "semantic_risks": []}

    # Fallback 2: recover fenced or unfenced complete Verilog module if JSON formatting broke.
    fence = re.search(r"```(?:systemverilog|verilog|sv|v)?\s*([\s\S]*?\bmodule\b[\s\S]*?\bendmodule\b[\s\S]*?)```", raw, re.I)
    if fence:
        rtl_src = fence.group(1).strip()
        return {"rtl": rtl_src, "strategy": "recovered_from_code_fence", "semantic_risks": []}
    mod_match = re.search(r"(\bmodule\s+[A-Za-z_]\w*[\s\S]*?\bendmodule\b)", raw)
    if mod_match:
        cand_rtl = mod_match.group(1).strip()
        if "\\n" in cand_rtl and "\n" not in cand_rtl:
            cand_rtl = cand_rtl.replace("\\n", "\n").replace("\\t", "\t").replace('\\"', '"')
        return {"rtl": cand_rtl, "strategy": "recovered_from_raw_rtl", "semantic_risks": []}
    raise ValueError("no JSON object found in model response")


def _curl_post_json(url, key, payload_bytes, iface, timeout):
    with tempfile.TemporaryDirectory() as td:
        td_path = Path(td)
        cfg_file = td_path / "curl.cfg"
        body_file = td_path / "body.json"
        body_file.write_bytes(payload_bytes)
        safe_key = key.replace("\\", "\\\\").replace('"', '\\"')
        cfg_file.write_text(
            f'header = "Authorization: Bearer {safe_key}"\n'
            'header = "Content-Type: application/json"\n',
            encoding="utf-8",
        )
        try:
            os.chmod(cfg_file, 0o600)
        except OSError:
            pass
        cmd = [
            "curl",
            "-sS",
            "--interface",
            iface,
            "--max-time",
            str(timeout),
            "-w",
            "\n%{http_code}",
            "-K",
            str(cfg_file),
            "--data-binary",
            f"@{body_file}",
            url,
        ]
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                errors="replace",
                timeout=timeout + 5,
            )
        except subprocess.TimeoutExpired as e:
            raise LLMError("api_timeout", "API request timed out") from e
        except OSError as e:
            raise LLMError("api_error", str(e)[:500]) from e

    if proc.returncode == 28:
        raise LLMError("api_timeout", "API request timed out")
    if proc.returncode != 0:
        raise LLMError("api_error", (proc.stderr or proc.stdout or f"curl exit {proc.returncode}")[:500])

    raw = proc.stdout or ""
    body_text, _, status_str = raw.rpartition("\n")
    try:
        status_code = int(status_str.strip())
    except ValueError as e:
        raise LLMError("api_error", f"invalid curl HTTP status: {status_str!r}") from e
    if status_code >= 400:
        raise LLMError("api_http_error", f"HTTP {status_code}")
    try:
        return json.loads(body_text)
    except ValueError as e:
        raise LLMError("api_error", str(e)[:500]) from e


def generate(prompt, max_tokens=4096, temperature=0.5, timeout=180, model=None):
    key = os.environ.get("DEEPSEEK_API_KEY") or os.environ.get("LLM_API_KEY")
    base = os.environ.get("DEEPSEEK_BASE_URL") or os.environ.get("LLM_BASE_URL") or "https://api.deepseek.com"
    active_model = model or os.environ.get("DEEPSEEK_MODEL") or os.environ.get("LLM_MODEL")
    if not key or not active_model:
        raise LLMError("missing_api_config", "Set DEEPSEEK_API_KEY and DEEPSEEK_MODEL (course model).")
    url = base.rstrip("/")
    url = url if url.endswith("/chat/completions") else url + "/chat/completions"

    is_reasoner = "reasoner" in active_model.lower()
    if is_reasoner:
        reasoner_cap = int(os.environ.get("LLM_REASONER_MAX_TOKENS", "16384"))
        effective_max_tokens = min(max(int(max_tokens), 8192), max(8192, reasoner_cap))
    else:
        effective_max_tokens = int(max_tokens)
    body = {
        "model": active_model,
        "messages": [
            {
                "role": "system",
                "content": "You are an expert RTL synthesis optimization engineer. Return a complete RTL implementation as JSON.",
            },
            {"role": "user", "content": prompt},
        ],
        "max_tokens": effective_max_tokens,
    }
    if not is_reasoner:
        body["response_format"] = {"type": "json_object"}
        body["temperature"] = temperature

    payload_bytes = json.dumps(body).encode("utf-8")
    iface = _resolve_interface(os.environ.get("LLM_INTERFACE"))
    if iface:
        data = _curl_post_json(url, key, payload_bytes, iface, timeout)
    else:
        req = urllib.request.Request(
            url,
            data=payload_bytes,
            headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = json.load(resp)
        except urllib.error.HTTPError as e:
            raise LLMError("api_http_error", f"HTTP {e.code}") from e
        except (TimeoutError, socket.timeout) as e:
            raise LLMError("api_timeout", "API request timed out") from e
        except (urllib.error.URLError, OSError, ValueError) as e:
            raise LLMError("api_error", str(e)[:500]) from e

    usage = data.get("usage") or {}
    try:
        choice = data["choices"][0]
        text = choice["message"]["content"]
        obj = _parse_json_object(text)
        if choice.get("finish_reason") == "length" or not isinstance(obj.get("rtl"), str) or not obj["rtl"].strip():
            raise ValueError("empty/truncated RTL")
        return obj, usage
    except (KeyError, IndexError, TypeError, ValueError) as e:
        err = LLMError("output_format", str(e))
        err.usage = usage
        raise err from e
