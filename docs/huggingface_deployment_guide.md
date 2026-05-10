# Hugging Face Deployment Guide

This guide deploys IaC-SecFix to a Hugging Face Space. It assumes the Space already exists.

The default deployment does not need the AMD 192GB GPU. The Space runs on CPU Basic and uses deterministic demo playback from notebook artifacts. Live Qwen3.5-9B inference is optional and requires a separate GPU endpoint.

## Architecture

```text
Hugging Face Space (Gradio CPU)
  -> Demo playback from persisted notebook artifacts
  -> optional HTTPS call to OpenAI-compatible Qwen/vLLM endpoint
```

Live mode uses:

- `iac_secfix_space/agents.py`: narrow Pydantic AI `PatchAgent` with typed `FixCandidate` output
- `iac_secfix_space/tools.py`: usage-limited live endpoint boundary
- OpenAI-compatible JSON fallback for vLLM deployments that do not support structured output cleanly

## Why This Split

- CPU Spaces are reliable and cheap for judging/demo playback.
- Qwen3.5-9B should not be loaded on CPU.
- The LoRA adapter can be published separately as a reproducible model artifact.
- Live inference can be added later through Hugging Face Inference Endpoints, a paid GPU Space, Colab GPU, or another vLLM server.
- The demo remains honest if no GPU endpoint is available.

## Files To Push

Push the contents of:

```text
outputs/hf_space_iac_secfix/
```

Required files:

```text
app.py
README.md
requirements.txt
demo_examples/
docs/
iac_secfix_space/
```

Do not push the whole repository into the Space.

## Push To Existing Space

If your Space is empty:

```bash
cd outputs/hf_space_iac_secfix
git init
git remote add origin https://huggingface.co/spaces/<ORG_OR_USER>/<SPACE_NAME>
git add .
git commit -m "Add IaC-SecFix Space"
git push -u origin main
```

If your Space already has files:

```bash
git clone https://huggingface.co/spaces/<ORG_OR_USER>/<SPACE_NAME>
rsync -av --delete outputs/hf_space_iac_secfix/ <SPACE_NAME>/
cd <SPACE_NAME>
git add .
git commit -m "Update IaC-SecFix Space"
git push
```

Use a Hugging Face write token as the password.

## Space Settings

Use:

- SDK: Gradio
- Hardware: CPU Basic for default submission demo
- Visibility: public for the hackathon submission

The Space should build and run in `Demo playback` mode without secrets.

## Optional Live Endpoint Secrets

Only add these after you have a public GPU-backed endpoint:

| Name | Type | Example |
|---|---|---|
| `IAC_SECFIX_BASE_URL` | Secret or variable | `https://your-endpoint.example.com/v1` |
| `IAC_SECFIX_API_KEY` | Secret | `abc-123` |
| `IAC_SECFIX_MODEL` | Variable | `iac-secfix-base` |

Do not hard-code real keys in the repository.

## Upload The Fine-Tuned Adapter

Create a separate Hugging Face model repo, for example:

```text
<ORG_OR_USER>/iac-secfix-qwen35-9b-lora
```

Upload the contents of:

```text
adapters/Qwen3.5-9B-lora/
```

Expected core files:

```text
adapter_config.json
adapter_model.safetensors
```

Suggested model card:

```md
# IaC-SecFix Qwen3.5-9B LoRA

Base model: Qwen/Qwen3.5-9B

Task: Terraform and Kubernetes Infrastructure-as-Code security remediation.

This repository contains a PEFT LoRA adapter. Load it on top of Qwen/Qwen3.5-9B. The public Space defaults to deterministic demo playback; live fine-tuned inference requires a GPU endpoint.
```

## Optional Live vLLM Endpoint

Base model path:

```bash
vllm serve Qwen/Qwen3.5-9B \
  --served-model-name iac-secfix-base \
  --api-key abc-123 \
  --host 0.0.0.0 \
  --port 8000 \
  --dtype bfloat16 \
  --max-model-len 32768 \
  --max-num-seqs 1 \
  --gpu-memory-utilization 0.85 \
  --language-model-only \
  --reasoning-parser qwen3 \
  --enable-auto-tool-choice \
  --tool-call-parser qwen3_coder \
  --generation-config vllm \
  --trust-remote-code \
  --enforce-eager
```

LoRA path, only if the adapter is confirmed architecture-compatible with the exact base model:

```bash
vllm serve Qwen/Qwen3.5-9B \
  --served-model-name iac-secfix-base \
  --api-key abc-123 \
  --host 0.0.0.0 \
  --port 8000 \
  --dtype bfloat16 \
  --max-model-len 32768 \
  --max-num-seqs 1 \
  --gpu-memory-utilization 0.85 \
  --language-model-only \
  --enable-lora \
  --max-lora-rank 16 \
  --max-loras 1 \
  --max-cpu-loras 1 \
  --lora-modules iac-secfix=adapters/Qwen3.5-9B-lora \
  --generation-config vllm \
  --trust-remote-code \
  --enforce-eager
```

The previous vLLM LoRA tensor mismatch means the safest live demo default is still B3-style base/RAG prompting unless the adapter is retested.

## Endpoint Smoke Test

From a machine outside the server:

```bash
curl https://your-endpoint.example.com/v1/models \
  -H "Authorization: Bearer abc-123"
```

Then:

```bash
curl https://your-endpoint.example.com/v1/chat/completions \
  -H "Authorization: Bearer abc-123" \
  -H "Content-Type: application/json" \
  -d '{
    "model": "iac-secfix-base",
    "messages": [{"role": "user", "content": "Return JSON: {\"ok\": true}"}],
    "temperature": 0,
    "max_tokens": 64
  }'
```

## Demo Plan For Judges

1. Open the Space in `Demo playback` mode.
2. Run the Kubernetes root/container example or security group example.
3. Show the typed decision, patch, evidence, and trace tabs.
4. Click the unsafe intent test and show refusal.
5. Explain that live Qwen inference is supported through optional secrets when GPU access is available.
6. Link the LoRA adapter repo as a reproducibility artifact.

## Submission Advice

- Use B3 as the complete benchmark claim.
- Present B5 as partial multi-agent evidence and product direction.
- Keep human approval visible.
- Do not claim the CPU Space hosts live Qwen3.5-9B.
- Do not claim production-ready autonomous remediation.
