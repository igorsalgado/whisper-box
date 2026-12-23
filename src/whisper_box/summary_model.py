"""Modelo pequeno de identificação. Independente do modelo/fingerprint do Whisper."""
import os
import urllib.request
from pathlib import Path

from .config import BoxError
from .model import sha256_file

MODEL = "Qwen3-0.6B-Q4_0.gguf"
REPO = "ggml-org/Qwen3-0.6B-GGUF"
REVISION = "afe8ad3577aa22500b3cd1c880f153b3b0e1cae8"
SHA256 = "da2572f16c06133561ce56accaa822216f2391ef4d37fba427801cd6736417d4"
SIZE = 428970080
RUNTIME = "llama.cpp-b6500-a7a98e0"


def enabled():
    return os.getenv("WHISPER_BOX_SUMMARY", "1") != "0"


def model_path(models: Path) -> Path:
    return models / "resumo" / MODEL


def ready(models: Path, verify=False) -> bool:
    path = model_path(models)
    try:
        return (not path.is_symlink() and path.stat().st_size == SIZE
                and (not verify or sha256_file(path) == SHA256))
    except OSError:
        return False


def require_model(models: Path, verify=False):
    if not enabled() or not ready(models, verify):
        raise BoxError("summary_model_not_ready",
                       "Modelo de resumo indisponível. Execute prepare-summary com internet.")
    return model_path(models)


def prepare(models: Path) -> dict:
    if ready(models, verify=True):
        return {"status": "ready", "model": MODEL, "revision": REVISION, "reused": True}
    target = model_path(models)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(".download")
    try:
        request = urllib.request.Request(
            f"https://huggingface.co/{REPO}/resolve/{REVISION}/{MODEL}",
            headers={"User-Agent": "whisper-box-local-summary"})
        with urllib.request.urlopen(request, timeout=60) as response, temporary.open("wb") as output:
            count = 0
            while block := response.read(1024 * 1024):
                count += len(block)
                if count > SIZE:
                    raise ValueError("download excedeu o tamanho esperado")
                output.write(block)
        if temporary.stat().st_size != SIZE or sha256_file(temporary) != SHA256:
            raise ValueError("download inválido")
        os.replace(temporary, target)
    except Exception as exc:
        raise BoxError("summary_download_failed", "Falha ao baixar/verificar o modelo de resumo.") from exc
    finally:
        temporary.unlink(missing_ok=True)
    return {"status": "ready", "model": MODEL, "revision": REVISION, "reused": False}
