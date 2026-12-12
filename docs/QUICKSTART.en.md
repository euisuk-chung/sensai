# SensAI · A tutor that remembers where you got stuck

SensAI runs a single-user study workspace on your desktop. It connects questions, mistakes, source notes and review sessions by concept. The interface, teaching prompts and sample materials are in Korean.

## Start with a sample learner

Use Python 3.12+, [uv](https://docs.astral.sh/uv/) and a running [Ollama](https://ollama.com) instance. From the extracted source directory or repository root, run

```bash
uv sync --locked
ollama pull qwen3-vl:8b-instruct
uv run sensai init --from examples/demo
uv run sensai serve
```

Open [the study desk](http://127.0.0.1:8765). Initial package and model downloads require a connection. The default preset uses local inference with a 32,768-token context. No API key is needed. Allow several minutes for the first lesson. Stop the server with Ctrl+C.

1. Select **나중에** (later), then **도구 사용과 함수 호출** (tool calling). Open an earlier mistake or click a source name.
2. Ask `함수 호출이 뭔지 다시 설명해 줘. 저번 설명은 잘 이해가 안 됐어.` in the concept's chat. Choose **거절** to decline a calendar request. The lesson can still proceed.
3. Open **이 설명의 근거 보기** to inspect evidence. Select **문제** to submit an answer. Read **기록** for the decision, tool use and outputs.
4. To start your own workspace, stop the server, set `export SENSAI_HOME="$HOME/sensai-study"` in a POSIX shell and run `uv run sensai init` followed by `uv run sensai serve` in that same shell. Use a new directory. Keep the sample data separate.

## Verify

```bash
uv run pytest -q -rs
uv run python scripts/replay.py
```

Tests use no external model. The desktop layout test needs Chrome or Chromium and websockets. Replay uses real inference on a separate copy of the sample. Compare `summary.json` and `report.md` under `runs/replay/` with the [reference report](sample-run/report.md). Model output and timing vary.

Keep the service on loopback. Local notes, answers and logs contain personal data. API presets send context to a provider and can incur charges. Web search has a separate opt-in. Keep keys in a private `.env` file. See [configuration](CONFIGURATION.md), [security](../SECURITY.md) and the [Korean guide](USER_GUIDE.md).
