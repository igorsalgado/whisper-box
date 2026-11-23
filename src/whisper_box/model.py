import hashlib
import json
import os
from pathlib import Path

from .config import MODEL_NAME, MODEL_REPO, BoxError

# preprocessor_config.json traz os 128 filtros mel do large-v3; sem ele o faster-whisper usaria 80.
REQUIRED = ("config.json", "model.bin", "preprocessor_config.json", "tokenizer.json", "vocabulary.json")


def model_dir(models: Path) -> Path:
    return models / MODEL_NAME


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def installed_repo(models: Path):
    """Repositório registrado em manifest.json; None se ausente ou ilegível."""
    try:
        return json.loads((models / "manifest.json").read_text(encoding="utf-8"))["repo"]
    except (OSError, ValueError, KeyError, TypeError):
        return None


def read_manifest(models: Path, verify: bool = False) -> dict:
    try:
        manifest = json.loads((models / "manifest.json").read_text(encoding="utf-8"))
        if manifest["repo"] != MODEL_REPO or not manifest["revision"]:
            raise ValueError("Modelo incompatível")
        for filename in REQUIRED:
            entry = manifest["files"][filename]
            path = model_dir(models) / filename
            if path.stat().st_size != entry["size"]:
                raise ValueError("Tamanho inválido")
            if verify and sha256_file(path) != entry["sha256"]:
                raise ValueError("Hash inválido")
        return manifest
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise BoxError(
            "model_not_ready",
            "Modelo local ausente ou inválido. Execute prepare com internet antes de start.",
        ) from exc


def prepare(models: Path) -> dict:
    # O modelo atual já preparado é reaproveitado (a revisão instalada não muda em silêncio) e um
    # manifesto ilegível exige ação do usuário; o de outro modelo (ex.: o small anterior) é substituído.
    if (models / "manifest.json").exists() and installed_repo(models) in (MODEL_REPO, None):
        manifest = read_manifest(models, verify=True)
        return {"status": "ready", "model": MODEL_NAME, "revision": manifest["revision"], "reused": True}
    from huggingface_hub import HfApi, snapshot_download

    target = model_dir(models)
    target.mkdir(parents=True, exist_ok=True)
    revision = HfApi().model_info(MODEL_REPO).sha
    snapshot_download(repo_id=MODEL_REPO, revision=revision, local_dir=str(target), allow_patterns=list(REQUIRED))
    manifest = {
        "repo": MODEL_REPO,
        "revision": revision,
        "files": {name: {"size": (target / name).stat().st_size, "sha256": sha256_file(target / name)}
                  for name in REQUIRED},
    }
    temporary = models / "manifest.json.tmp"
    temporary.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    os.replace(temporary, models / "manifest.json")
    return {"status": "ready", "model": MODEL_NAME, "revision": revision, "reused": False}
