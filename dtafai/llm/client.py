"""llm / client responsibilities for the local DTAFAI workflow."""
from __future__ import annotations

from pathlib import Path
from typing import Dict, List, Optional, Any
from urllib.error import URLError, HTTPError
from urllib.parse import urljoin, urlparse, urlunparse
from urllib.request import Request, urlopen
import ctypes
import json
import os
import platform
import re
import shutil
import socket
import subprocess
import time
from dtafai.config import DETERMINISTIC_COMPLETION_FIELDS, MODEL_SELECTION_TIERS, OLLAMA_RUNTIME_OPTIONS, STRUCTURED_JSON_NUM_CTX
from dtafai.utils.files import write_raw_json_response
from dtafai.llm.providers import ACTIVE_PROVIDER, STRICT_ARTIFACT_SCHEMAS

def _post_json(url: str, payload: Dict[str, Any], timeout: float, retries: int = 3, backoff: float = 2.0) -> Dict[str, Any]:
    data = json.dumps(payload).encode("utf-8")
    last_err: Optional[Exception] = None

    for attempt in range(1, retries + 1):
        req = Request(
            url=url,
            data=data,
            headers={"Content-Type": "application/json", "Authorization": "Bearer ollama"},
            method="POST",
        )

        try:
            with urlopen(req, timeout=timeout) as resp:
                body = resp.read().decode("utf-8", errors="replace")
                return json.loads(body)

        except HTTPError as e:
            err_body = e.read().decode("utf-8", errors="replace") if hasattr(e, "read") else ""
            if 400 <= e.code < 500:
                raise RuntimeError(f"HTTP {e.code} calling {url}\n{err_body}") from e
            last_err = RuntimeError(f"HTTP {e.code} calling {url}\n{err_body}")

        except (TimeoutError, socket.timeout):
            last_err = RuntimeError(
                f"Timeout calling {url} (timeout={timeout}s). "
                "Common on first run while Ollama loads the model, or on slower machines."
            )

        except URLError as e:
            reason = getattr(e, "reason", "")
            reason_str = str(reason) if reason else str(e)
            if "timed out" in reason_str.lower():
                last_err = RuntimeError(
                    f"Timeout calling {url} (timeout={timeout}s). "
                    "Common on first run while Ollama loads the model, or on slower machines."
                )
            else:
                raise RuntimeError(f"Failed to reach {url}: {e}") from e

        except json.JSONDecodeError as e:
            raise RuntimeError(f"Non-JSON response from {url}: {e}") from e

        if attempt < retries:
            sleep_s = backoff ** (attempt - 1)
            print(f"[retry] attempt {attempt}/{retries} failed; sleeping {sleep_s:.1f}s then retrying...")
            time.sleep(sleep_s)

    assert last_err is not None
    raise last_err


def _get_json(url: str, timeout: float) -> Dict[str, Any]:
    req = Request(
        url=url,
        headers={"Authorization": "Bearer ollama"},
        method="GET",
    )
    with urlopen(req, timeout=timeout) as resp:
        body = resp.read().decode("utf-8", errors="replace")
        return json.loads(body)


def _looks_like_unsupported_payload_field_error(err: Exception) -> bool:
    msg = str(err).lower()
    option_words = ("seed", "top_p", "options", "num_thread", "response_format", "unsupported", "unknown", "unrecognized", "invalid parameter")
    return "http 400" in msg and any(word in msg for word in option_words)


def chat_completions(
    *,
    base_url: str,
    model: str,
    messages: List[Dict[str, str]],
    max_tokens: int,
    temperature: float,
    timeout: float,
    retries: int = 3,
    json_response: bool = False,
) -> str:
    if ACTIVE_PROVIDER.get() is not None:
        return ACTIVE_PROVIDER.get().complete(model=model, messages=messages, max_tokens=max_tokens,
            timeout=timeout, retries=retries, json_response=json_response)
    base = base_url.rstrip("/") + "/"
    endpoint = urljoin(base, "chat/completions")

    payload = {
        "model": model,
        "messages": messages,
        "max_tokens": max_tokens,
        "temperature": temperature,
        "stream": False,
    }

    if temperature <= 0.0:
        payload.update(DETERMINISTIC_COMPLETION_FIELDS)
    if OLLAMA_RUNTIME_OPTIONS.get():
        payload["options"] = dict(OLLAMA_RUNTIME_OPTIONS.get())
    if json_response:
        payload["response_format"] = {"type": "json_object"}

    try:
        resp = _post_json(endpoint, payload, timeout=timeout, retries=retries)
    except RuntimeError as e:
        if _looks_like_unsupported_payload_field_error(e):
            fallback_payload = {
                k: v for k, v in payload.items()
                if k not in DETERMINISTIC_COMPLETION_FIELDS and k not in {"options", "response_format"}
            }
            resp = _post_json(endpoint, fallback_payload, timeout=timeout, retries=retries)
        else:
            raise

    try:
        return (resp["choices"][0]["message"].get("content") or "").strip()
    except Exception as e:
        raise RuntimeError(f"Unexpected response format from Ollama: {resp}") from e


def run_step(
    *,
    base_url: str,
    model: str,
    messages: List[Dict[str, str]],
    user_prompt: str,
    timeout: float,
    max_tokens: int,
    temperature: float,
    retries: int,
) -> str:
    messages.append({"role": "user", "content": user_prompt})
    out = chat_completions(
        base_url=base_url,
        model=model,
        messages=messages,
        max_tokens=max_tokens,
        temperature=temperature,
        timeout=timeout,
        retries=retries,
    )
    messages.append({"role": "assistant", "content": out})
    return out


def warmup_model(*, base_url: str, model: str, timeout: float, retries: int = 3) -> None:
    try:
        _ = chat_completions(
            base_url=base_url,
            model=model,
            messages=[
                {"role": "system", "content": "You are a helpful assistant."},
                {"role": "user", "content": "Say 'ready'."},
            ],
            max_tokens=8,
            temperature=0.0,
            timeout=timeout,
            retries=retries,
        )
    except Exception as e:
        print(f"[warn] warm-up call failed (continuing anyway): {e}")


def _gb_from_bytes(value: int) -> float:
    return round(float(value) / float(1024 ** 3), 1)


def detect_total_ram_gb() -> Optional[float]:
    if platform.system().lower() == "windows":
        class MEMORYSTATUSEX(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_ulong),
                ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong),
                ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]

            def __init__(self) -> None:
                super().__init__()
                self.dwLength = ctypes.sizeof(self)

        status = MEMORYSTATUSEX()
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
            return _gb_from_bytes(status.ullTotalPhys)

    if hasattr(os, "sysconf"):
        try:
            pages = os.sysconf("SC_PHYS_PAGES")
            page_size = os.sysconf("SC_PAGE_SIZE")
            if isinstance(pages, int) and isinstance(page_size, int):
                return _gb_from_bytes(pages * page_size)
        except (OSError, ValueError):
            pass

    sysctl = shutil.which("sysctl")
    if sysctl:
        try:
            result = subprocess.run(
                [sysctl, "-n", "hw.memsize"],
                capture_output=True,
                text=True,
                timeout=3,
                check=False,
            )
            value = result.stdout.strip()
            if value.isdigit():
                return _gb_from_bytes(int(value))
        except Exception:
            pass

    return None


def _detect_nvidia_vram_gb() -> Optional[float]:
    exe = shutil.which("nvidia-smi")
    if not exe:
        return None

    try:
        result = subprocess.run(
            [exe, "--query-gpu=memory.total", "--format=csv,noheader,nounits"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except Exception:
        return None

    values: List[float] = []
    for line in result.stdout.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            values.append(float(line.split()[0]) / 1024.0)
        except ValueError:
            continue

    return round(max(values), 1) if values else None


def _detect_windows_adapter_ram_gb() -> Optional[float]:
    if platform.system().lower() != "windows":
        return None

    exe = shutil.which("wmic")
    if not exe:
        return None

    try:
        result = subprocess.run(
            [exe, "path", "win32_VideoController", "get", "AdapterRAM", "/value"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except Exception:
        return None

    values: List[float] = []
    for match in re.findall(r"AdapterRAM=(\d+)", result.stdout):
        try:
            ram_bytes = int(match)
        except ValueError:
            continue
        if ram_bytes > 0:
            values.append(float(ram_bytes) / float(1024 ** 3))

    return round(max(values), 1) if values else None


def detect_gpu_vram_gb() -> Optional[float]:
    nvidia = _detect_nvidia_vram_gb()
    if nvidia is not None:
        return nvidia
    return _detect_windows_adapter_ram_gb()


def detect_hardware_profile() -> Dict[str, Any]:
    return {
        "system": platform.system() or "unknown",
        "machine": platform.machine() or "unknown",
        "cpu_logical": os.cpu_count() or 1,
        "ram_gb": detect_total_ram_gb(),
        "gpu_vram_gb": detect_gpu_vram_gb(),
    }


def is_apple_silicon(hardware: Dict[str, Any]) -> bool:
    system = str(hardware.get("system") or "").lower()
    machine = str(hardware.get("machine") or "").lower()
    return system == "darwin" and machine in {"arm64", "aarch64"}


def max_tier_for_resource_profile(resource_profile: str) -> int:
    profile = (resource_profile or "safe").strip().lower()
    if profile == "performance":
        return 3
    if profile == "balanced":
        return 2
    return 1


def recommended_model_tier_index(hardware: Dict[str, Any], resource_profile: str = "safe") -> int:
    ram = hardware.get("ram_gb")
    cpu = int(hardware.get("cpu_logical") or 1)
    vram = float(hardware.get("gpu_vram_gb") or 0.0)
    max_tier = max_tier_for_resource_profile(resource_profile)

    if ram is None:
        return min(1, max_tier)

    ram = float(ram)

    if is_apple_silicon(hardware):
        if ram >= 24.0 and cpu >= 8:
            return min(1, max_tier)
        if ram >= 12.0:
            return min(1, max_tier)
        return 0

    detected_tier = 0
    if vram >= 20.0 or (ram >= 96.0 and cpu >= 16):
        detected_tier = 3
    elif vram >= 10.0 or (ram >= 32.0 and cpu >= 8):
        detected_tier = 2
    elif vram >= 6.0 or (ram >= 10.0 and cpu >= 4):
        detected_tier = 1
    return min(detected_tier, max_tier)


def build_ollama_runtime_options(
    *,
    hardware: Dict[str, Any],
    resource_profile: str,
    requested_num_thread: int,
) -> Dict[str, Any]:
    if requested_num_thread < 0:
        return {}
    if requested_num_thread > 0:
        return {"num_thread": max(1, requested_num_thread)}

    cpu = int(hardware.get("cpu_logical") or 1)
    profile = (resource_profile or "safe").strip().lower()
    if cpu <= 2:
        threads = 1
    elif profile == "performance":
        threads = min(max(2, cpu - 2), 12)
    elif profile == "balanced":
        threads = min(max(2, cpu // 2), 8)
    else:
        threads = min(max(2, cpu // 3), 6)
    return {"num_thread": threads}


def ollama_native_api_url(base_url: str, endpoint: str) -> str:
    parsed = urlparse(base_url)
    path = parsed.path.rstrip("/")
    if path.endswith("/v1"):
        path = path[:-3]
    if path.endswith("/api"):
        path = path[:-4]
    path = f"{path}/api/{endpoint.lstrip('/')}"
    return urlunparse(parsed._replace(path=path, params="", query="", fragment=""))


def ollama_structured_options(max_tokens: int) -> Dict[str, Any]:
    """Options for native Ollama JSON calls, while preserving safe thread caps."""
    options = dict(OLLAMA_RUNTIME_OPTIONS.get())
    options["temperature"] = 0
    options["num_ctx"] = int(options.get("num_ctx") or STRUCTURED_JSON_NUM_CTX)
    options["num_predict"] = int(max_tokens)
    if "top_p" not in options:
        options["top_p"] = DETERMINISTIC_COMPLETION_FIELDS.get("top_p", 0.1)
    if "seed" not in options:
        options["seed"] = DETERMINISTIC_COMPLETION_FIELDS.get("seed", 42)
    return options


def ollama_native_chat(
    *,
    base_url: str,
    model: str,
    messages: List[Dict[str, str]],
    timeout: float,
    retries: int,
    max_tokens: int,
    format_schema: Optional[Dict[str, Any]] = None,
) -> str:
    if ACTIVE_PROVIDER.get() is not None:
        return ACTIVE_PROVIDER.get().complete(model=model, messages=messages, max_tokens=max_tokens,
            timeout=timeout, retries=retries, schema=format_schema)
    payload: Dict[str, Any] = {
        "model": model,
        "messages": messages,
        "stream": False,
        "options": ollama_structured_options(max_tokens),
    }
    if format_schema is not None:
        payload["format"] = format_schema

    resp = _post_json(ollama_native_api_url(base_url, "chat"), payload, timeout=timeout, retries=retries)
    if isinstance(resp, dict) and resp.get("error"):
        raise RuntimeError(f"Ollama native chat error: {resp.get('error')}")
    try:
        return (resp["message"].get("content") or "").strip()
    except Exception as e:
        raise RuntimeError(f"Unexpected response format from native Ollama chat: {resp}") from e


def structured_json_chat(
    *,
    base_url: str,
    model: str,
    messages: List[Dict[str, str]],
    schema: Dict[str, Any],
    max_tokens: int,
    timeout: float,
    retries: int,
    raw_outdir: Optional[Path],
    stage_name: str,
) -> str:
    """Call native Ollama structured output and persist the raw text before parsing."""
    def validated(text):
        if STRICT_ARTIFACT_SCHEMAS.get():
            from jsonschema import Draft202012Validator
            try:
                value = json.loads(text)
            except ValueError as exc:
                raise ValueError(f"{stage_name}: model response is not valid JSON.") from exc
            errors = list(Draft202012Validator(schema).iter_errors(value))
            if errors:
                raise ValueError(f"{stage_name}: schema validation failed: " + '; '.join(e.message for e in errors[:3]))
        return text
    if ACTIVE_PROVIDER.get() is not None:
        out = ACTIVE_PROVIDER.get().complete(model=model, messages=messages, max_tokens=max_tokens,
            timeout=timeout, retries=retries, schema=schema)
        write_raw_json_response(raw_outdir, stage_name, out)
        return validated(out)
    try:
        out = ollama_native_chat(
            base_url=base_url,
            model=model,
            messages=messages,
            timeout=timeout,
            retries=retries,
            max_tokens=max_tokens,
            format_schema=schema,
        )
    except Exception as native_error:
        write_raw_json_response(raw_outdir, f"{stage_name}_native_error", str(native_error), suffix="error")
        # Compatibility fallback for older local Ollama/OpenAI-compatible setups.
        out = chat_completions(
            base_url=base_url,
            model=model,
            messages=messages,
            max_tokens=max_tokens,
            temperature=0.0,
            timeout=timeout,
            retries=retries,
            json_response=True,
        )

    write_raw_json_response(raw_outdir, stage_name, out)
    return validated(out)


def repair_json_response_with_ollama(
    *,
    base_url: str,
    model: str,
    timeout: float,
    retries: int,
    raw_text: str,
    schema: Dict[str, Any],
    raw_outdir: Optional[Path],
    stage_name: str,
    max_tokens: int,
) -> str:
    messages = [
        {
            "role": "system",
            "content": (
                "The following response is invalid JSON. Repair it. "
                "Return only valid JSON matching the supplied schema. Do not add new content."
            ),
        },
        {
            "role": "user",
            "content": (
                f"JSON schema:\n{json.dumps(schema, indent=2)}\n\n"
                f"Invalid response to repair:\n{str(raw_text or '')[:24000]}"
            ),
        },
    ]
    return structured_json_chat(
        base_url=base_url,
        model=model,
        messages=messages,
        schema=schema,
        max_tokens=max_tokens,
        timeout=timeout,
        retries=retries,
        raw_outdir=raw_outdir,
        stage_name=f"{stage_name}_repair",
    )


def get_installed_ollama_models(base_url: str, timeout: float) -> List[str]:
    tags_url = ollama_native_api_url(base_url, "tags")
    resp = _get_json(tags_url, timeout=min(max(timeout, 1.0), 5.0))
    models = resp.get("models", [])
    if not isinstance(models, list):
        return []

    names: List[str] = []
    for entry in models:
        if not isinstance(entry, dict):
            continue
        name = str(entry.get("name") or entry.get("model") or "").strip()
        if name:
            names.append(name)
    return names


def _find_installed_model(candidates: List[str], installed_models: List[str]) -> Optional[str]:
    installed_by_lower = {name.lower(): name for name in installed_models}
    for candidate in candidates:
        found = installed_by_lower.get(candidate.lower())
        if found:
            return found

    for candidate in candidates:
        candidate_lower = candidate.lower()
        for installed in installed_models:
            if installed.lower().startswith(candidate_lower):
                return installed

    return None


def choose_auto_model(
    *,
    hardware: Dict[str, Any],
    installed_models: List[str],
    resource_profile: str,
) -> Dict[str, Any]:
    tier_index = recommended_model_tier_index(hardware, resource_profile=resource_profile)
    tier = MODEL_SELECTION_TIERS[tier_index]
    warnings: List[str] = []

    selected = _find_installed_model(tier["models"], installed_models)
    selection_source = "installed_recommended_tier"

    if selected is None and installed_models:
        lower_tier_models: List[str] = []
        for idx in range(tier_index, -1, -1):
            lower_tier_models.extend(MODEL_SELECTION_TIERS[idx]["models"])
        selected = _find_installed_model(lower_tier_models, installed_models)
        selection_source = "installed_lower_or_equal_tier"

    if selected is None:
        selected = str(tier["primary"])
        selection_source = "recommended_not_verified_installed"
        if installed_models:
            warnings.append(
                f"No configured model for the detected tier is installed; using recommended model name {selected}."
            )
        else:
            warnings.append(
                f"Could not verify installed Ollama models; using recommended model name {selected}."
            )

    return {
        "auto": True,
        "selected_model": selected,
        "selection_source": selection_source,
        "resource_profile": resource_profile,
        "recommended_tier": tier["label"],
        "recommended_model": tier["primary"],
        "tier_reason": tier["reason"],
        "hardware": hardware,
        "installed_models_seen": installed_models[:25],
        "warnings": warnings,
    }


def resolve_model_for_hardware(
    *,
    requested_model: str,
    base_url: str,
    timeout: float,
    resource_profile: str,
    requested_num_thread: int,
) -> Dict[str, Any]:
    requested_model = (requested_model or "auto").strip()
    if requested_model.lower() != "auto":
        hardware = detect_hardware_profile()
        return {
            "auto": False,
            "selected_model": requested_model,
            "selection_source": "user_override",
            "resource_profile": resource_profile,
            "recommended_tier": "",
            "recommended_model": "",
            "tier_reason": "User supplied --model, so hardware auto-selection was skipped.",
            "hardware": hardware,
            "installed_models_seen": [],
            "runtime_options": build_ollama_runtime_options(
                hardware=hardware,
                resource_profile=resource_profile,
                requested_num_thread=requested_num_thread,
            ),
            "warnings": [],
        }

    hardware = detect_hardware_profile()
    installed_models: List[str] = []
    warnings: List[str] = []
    try:
        installed_models = get_installed_ollama_models(base_url, timeout=timeout)
    except Exception as e:
        warnings.append(f"Could not query installed Ollama models from {ollama_native_api_url(base_url, 'tags')}: {e}")

    selection = choose_auto_model(
        hardware=hardware,
        installed_models=installed_models,
        resource_profile=resource_profile,
    )
    selection["runtime_options"] = build_ollama_runtime_options(
        hardware=hardware,
        resource_profile=resource_profile,
        requested_num_thread=requested_num_thread,
    )
    selection["warnings"] = warnings + selection.get("warnings", [])
    return selection
