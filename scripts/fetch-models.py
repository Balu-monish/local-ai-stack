"""Download the reranker and whisper models into the Open WebUI volume.

Run inside the open-webui container (install.ps1 does this). Open WebUI itself runs in
OFFLINE_MODE and never downloads models, so they must be fetched once here. Only the files
each model needs are downloaded (Open WebUI on its own would fetch every format in the repo).
"""

import os

os.environ["HF_HUB_OFFLINE"] = "0"
from huggingface_hub import snapshot_download  # noqa: E402

RERANKER_DIR = "/app/backend/data/models/bge-reranker-base"
WHISPER_DIR = "/app/backend/data/cache/whisper/models"

if os.path.exists(os.path.join(RERANKER_DIR, "model.safetensors")):
    print("reranker: already present")
else:
    print("reranker: downloading BAAI/bge-reranker-base (~1.1 GB)")
    snapshot_download(
        "BAAI/bge-reranker-base",
        local_dir=RERANKER_DIR,
        allow_patterns=[
            "config.json", "model.safetensors", "tokenizer.json", "tokenizer_config.json",
            "special_tokens_map.json", "sentencepiece.bpe.model",
        ],
    )

if os.path.isdir(os.path.join(WHISPER_DIR, "models--Systran--faster-whisper-small")):
    print("whisper: already present")
else:
    print("whisper: downloading Systran/faster-whisper-small (~480 MB)")
    snapshot_download("Systran/faster-whisper-small", cache_dir=WHISPER_DIR)

print("models ready")
