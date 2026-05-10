# IaC-SecFix Space Architecture

## Operating Pattern

The Space implements the submission pattern as a small package instead of one large app file:

1. Graph node = one responsibility.
2. Agent output = typed Pydantic model.
3. Side effects = tool boundary with validation and approval records.
4. Runs = usage-limited, traced, and persisted.

Logging and external tracing are intentionally skipped for the current hackathon demo. Each run still writes a JSON trace artifact under `runs/`.

## Control Plane

`iac_secfix_space/graph.py` is the deterministic workflow kernel:

```text
load_example_node
  -> ingest_node
  -> safety_node
  -> router_node
  -> policy_context_node
  -> demo_generation_tool | live_qwen_tool
  -> validation_node
  -> approval_node
  -> persist_run_node
```

The graph, not the LLM, owns routing, fallback, validation gates, approval state, and persistence.

## Typed Workers

`iac_secfix_space/agents.py` defines the narrow live `PatchAgent` worker using Pydantic AI:

- input: prompt built from original IaC and policy hints
- output: `FixCandidate`
- usage limit: one model request, bounded total tokens
- fallback: OpenAI-compatible JSON call if the vLLM endpoint does not support the Pydantic AI structured-output path

All graph boundaries use models from `schemas.py`.

## Side-Effect Boundaries

`tools.py` contains the external side-effect boundary:

- `demo_generation_tool`: read-only deterministic playback from persisted benchmark artifacts
- `live_qwen_tool`: usage-limited approved call to the configured Qwen/vLLM endpoint

The app never applies patches to cloud resources or local infrastructure. Generated patches are human-review artifacts.

## Persistence

`persistence.py` writes one artifact per run:

```text
runs/<run_id>.json
```

The artifact contains:

- typed request
- graph state
- safety decision
- route decision
- tool approvals
- candidate patch
- validation result
- approval decision
- span trace

## Evidence Boundary

Demo playback displays scanner evidence from the notebook outputs. Live endpoint mode validates schema and diff size in the Space, then marks the output for human review. Full Checkov validation remains the notebook/backend boundary unless a dedicated backend service is connected.

## GPU Boundary

The Space can run on CPU Basic because demo playback does not load Qwen3.5-9B. Fine-tuned live inference requires an external GPU endpoint or paid Hugging Face GPU hardware. The LoRA adapter should be published as a separate model artifact for reproducibility.
