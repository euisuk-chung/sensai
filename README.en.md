[한국어](README.md) · **English** · [简体中文](README.zh-CN.md)

# SensAI · A personal AI tutor that remembers where you got stuck

Choose a topic and the depth you want. Start with examples when comparing fractions and ask for a closer reading of a poem in another lesson. Each topic keeps its own questions, materials and most recent difficulty.

In **자유 질문** (open questions), select **난이도** (difficulty). Choose **아주 쉽게** for analogies, **기초** for worked examples, **심화** for reasoning or **응용** for applications and limits. After the first lesson, open **문제 → 확인 문제 만들기** to request practice. Clear **틀리면 추가 연습** before submitting for feedback only. A wrong answer alone leaves your difficulty unchanged.

[Subject and difficulty evaluation (Korean)](docs/SUBJECT_EVALUATION.md) covers 16 first lessons, 12 practice items and eight grading checks. Run `uv run python scripts/subject_eval.py` to list the examples without making API calls.

![Choosing a topic and difficulty in an empty workspace](docs/assets/choose-topic.jpg)

[Watch the 2:52 demo in Korean](https://youtu.be/ifQHVTqLlVA) · [See how a mistake leads to new practice](https://youtu.be/ifQHVTqLlVA?t=98) · [Read the original hackathon run](docs/sample-run/report.md)

![SensAI with topics and sources on the left, a chalkboard in the center and a conversation on the right](docs/assets/screen-dark.jpg)

**Language support** — The interface, teaching prompts and sample materials are in Korean. This guide pairs the on-screen labels with English translations. You can paste the Korean examples directly into the app.

## Run the sample on your computer

You need Python 3.12 or later, [uv](https://docs.astral.sh/uv/) and a running [Ollama](https://ollama.com) instance. The default setup runs inference locally and needs no API key. The initial package and model downloads need an internet connection.

```bash
git clone https://github.com/euisuk-chung/sensai.git
cd sensai
uv sync --locked
ollama pull qwen3-vl:8b-instruct
uv run sensai init --from examples/demo
uv run sensai serve
```

Open [the study workspace](http://127.0.0.1:8765) on the same computer. Allow several minutes for a local lesson. Press Ctrl+C in the terminal to stop the server. If you downloaded a ZIP, open the extracted project folder and start with `uv sync --locked`.

If you already initialized the workspace, restart with `uv run sensai serve` alone. If port 8765 is busy, run `uv run sensai serve --port 8766` and open [port 8766](http://127.0.0.1:8766).

To use your own materials, stop the server and choose a new, empty directory. In a POSIX shell, run the following from the repository root. Keep using that `SENSAI_HOME` when you restart the app.

```bash
export SENSAI_HOME="$HOME/sensai-study"
uv run sensai init
uv run sensai serve
```

## Try two lessons with the sample learner

### Ask about a new topic

Choose **나중에** (Later) on the setup screen. In **자유 질문** (Open question), paste the following question about the difference between long-term and short-term memory.

> 에이전트의 장기 기억은 단기 기억이랑 뭐가 달라?

The sample workspace includes a source on memory. This is the learner’s first lesson on that topic. Look for a new concept note and its conversation. Only approved review reminders go into the local calendar file.

![A first lesson on agent memory with the resulting note and conversation](docs/assets/new-concept.jpg)

### Revisit a mistake

1. Open **도구 사용과 함수 호출** (Tool use and function calling). Expand the previous mistake. Click a selected filename to read the source.
2. Ask for a clearer explanation by pasting `함수 호출이 뭔지 다시 설명해 줘. 저번 설명은 잘 이해가 안 됐어.` If a reminder appears, choose **거절** (Decline). The lesson continues.
3. Open **이 설명의 근거 보기** (View evidence) and compare the quoted passage with the source. Try a question under **문제** (Exercises). If the grade is wrong, use **채점이 틀렸다** (Correct the grade).
4. Check **이전 답안과 해설** (Previous answers and explanations) after a new exercise appears. In the demo, the learner says the model runs a weather function itself. SensAI prepares another exercise without a separate request. The learner then applies the distinction to movie recommendations. The model names the function and supplies arguments, and the application runs it.
5. Short on time? Enter `하루 10분으로` (10 minutes a day) under **설정 → 말로 바꾸기** (Settings → Change in plain language). Open **일정 → 오늘의 수업** (Schedule → Today's lesson) and select an activity to start it.

## How SensAI decides what to do

| What changes | What to expect |
| --- | --- |
| You ask about a familiar topic | The tutor checks prior explanations and mistakes before choosing how to explain it again. |
| You repeat a mistake or correct a grade | The record changes. SensAI checks whether it has enough evidence to prepare another exercise. |
| You upload the same note under another filename | A content check skips the duplicate without calling the model. |
| You ask about a topic you have mastered | If the note contains a matching passage, SensAI can answer from it and skip another lesson. |
| You decline a reminder or undo a run | Declining leaves the lesson available. Undoing a run marks its outputs as cancelled and removes the reminder it added. |

LangChain Deep Agents first reads the relevant material with read-only tools. The server checks quotations against the files the agent read. Lesson generation can write only to designated paths. Open **기록 → 전체** (History → All) to see inputs, references, tool calls and reasons for acting or waiting.

A separate review checks exercises against their sources. An uncertain question may be replaced with a fill-in-the-blank exercise from the original text. The app blocks grading if the review record is missing or the question or source has changed. Request a fresh explanation to generate a new set. Sources, explanations and grades can still contain errors.

## Verify the behavior

```bash
uv run pytest -q -rs
uv run python scripts/replay.py --only evt-0001
uv run python scripts/replay.py
```

- The tests run without model calls. The desktop layout test uses Chrome or Chromium. Check the skip report if it is unavailable.
- The short replay processes a question and a second delivery of the same event. The second delivery should make zero model calls.
- The full replay processes 16 events in a separate copy of the sample workspace. Both replays use real inference. Inspect `summary.json` and `report.md` in the new run directory under `runs/replay/`.

To explore without installing a model, read [events 08, 09 and 11](docs/sample-run/report.md) for an existing answer, a new exercise and a first lesson. Compare [the same question at two learner levels](docs/sample-run/level-only.md). The [evaluation notes](docs/EVALUATION.md) describe what is checked. Passing a replay establishes behavior on those inputs. It does not measure learning gains.

## Privacy and limitations

SensAI is a single-user desktop service. Keep it bound to loopback. The default workspace (`data/`), replay logs and plaintext `.env` file can contain private material or keys. Keep them out of public issues and commits. Optional cloud models can send excerpts, questions and history to a provider and incur charges. Web search has its own opt-in. Text-based PDFs are supported. Scanned PDFs require external OCR, and calendar integration is limited to a local file.

[English quickstart](docs/QUICKSTART.en.md) · Korean reference guides for [usage](docs/USER_GUIDE.md), [architecture](docs/ARCHITECTURE.md), [configuration](docs/CONFIGURATION.md), [troubleshooting](docs/TROUBLESHOOTING.md) and [security](SECURITY.md)

## Contribute

Start in `sensai/` for the CLI, web interface, agent pipeline and grading. `config/` and `skills/` hold model roles and eight teaching guides. Reproducible examples live in `examples/demo/` and `evals/`. Use `scripts/` and `tests/` to reproduce a change. Include the learner's problem, a small example, test results and any remaining limitations in your pull request. Use only material you can share.

Built for the 2026 LangChain Personal Agent Hackathon. [Contributing](CONTRIBUTING.md) · [MIT license](LICENSE)

[OpenMAIC](https://github.com/THU-MAIC/OpenMAIC) inspired the lesson structure. [OpenJarvis](https://github.com/open-jarvis/openjarvis) informed the local setup. Design references include [Jarvis](https://github.com/adewaskar/jarvis) and [Astryx](https://github.com/meta/astryx). The interface uses HTML, CSS, JavaScript and custom SVGs.
