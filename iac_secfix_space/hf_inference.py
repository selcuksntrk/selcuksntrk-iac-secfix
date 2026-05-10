"""Build a RuntimeConfig that routes to the fine-tuned LoRA via HF inference."""
from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

LORA_MODEL_ID = "selcuksntrk/iac-secfix-qwen35-9b-lora"
HF_SERVERLESS_BASE = "https://api-inference.huggingface.co/models"


def has_hf_config() -> bool:
    return bool(
        os.getenv("HF_TOKEN")
        or os.getenv("IAC_SECFIX_HF_TOKEN")
        or os.getenv("IAC_SECFIX_HF_ENDPOINT")
    )


def build_hf_runtime_config():
    """Return RuntimeConfig for HF inference.

    Priority:
    1. IAC_SECFIX_HF_ENDPOINT — a dedicated HF Inference Endpoint (most reliable,
       works even without merging the LoRA into the base model).
    2. HF serverless via the OpenAI-compatible path — works if the model has been
       set up for serverless inference on HF Hub.
    """
    from iac_secfix_agents.config import RuntimeConfig

    token = os.getenv("HF_TOKEN") or os.getenv("IAC_SECFIX_HF_TOKEN", "")
    endpoint = os.getenv("IAC_SECFIX_HF_ENDPOINT", "").rstrip("/")

    if endpoint:
        return RuntimeConfig(
            base_url=endpoint,
            api_key=token,
            model=os.getenv("IAC_SECFIX_HF_MODEL", LORA_MODEL_ID),
            temperature=0.0,
            max_tokens=2048,
        )

    # Fall back to HF serverless (OpenAI-compatible chat completions path)
    return RuntimeConfig(
        base_url=f"{HF_SERVERLESS_BASE}/{LORA_MODEL_ID}/v1",
        api_key=token,
        model=LORA_MODEL_ID,
        temperature=0.0,
        max_tokens=2048,
    )
