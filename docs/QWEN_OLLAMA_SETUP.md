# Qwen and Ollama setup

Written for whoever runs the InteractIQ server. Date: 29 December 2026.

## What runs

| Part | Setting |
|---|---|
| Ollama 0.40.26 | systemd service `ollama`, starts at boot, restarts on failure |
| Address | `127.0.0.1:11434` only. Never open this port |
| Writing model | `qwen3.5:2b` |
| Search model | `qwen3-embedding:0.6b` |
| Limits | One loaded model, one request at a time, 4096-token context, 5.6 GB memory cap |
| Cloud features | Off (`OLLAMA_NO_CLOUD=1`) |

If memory runs out, Linux stops Ollama before the InteractIQ API or an audio analysis.

## Model choice

Checked in the Ollama library on 29 December 2026:

| Model | Smallest download | Fits an 8 GB server beside InteractIQ |
|---|---:|---|
| Qwen4 | 35B only | No |
| Qwen3.8 | 27B only | No |
| Qwen3.6 | 27B only | No |
| Qwen3.5 0.8B | 1.2 GB | Yes, but its output was not good enough |
| Qwen3.5 2B | 2.7 GB | Yes |
| Qwen3.5 4B | 3.3 GB | Only while no audio is being analysed |

Measured on this server with InteractIQ's own tasks, 29 December 2026:

| | Qwen3.5 2B | Qwen3.5 4B |
|---|---:|---:|
| Memory while loaded | 3.7 GB | 4.5 GB |
| Server memory left, with the API running | 3.2 GB | 2.4 GB |
| Writing speed | 5.7 tokens/s | 2.9 tokens/s |
| Lesson summary | 64 s | 142 s |
| Three-question quiz | 63 to 179 s | 109 to 119 s |
| Usable quiz questions, marked by hand | 8 of 9 | 8 of 9 |
| Said "not in the sources" when it should | 2 of 2 | 1 of 1 tested |

**2B was chosen.** 4B was not clearly better, takes about twice as long, and leaves less room for audio analysis. On a server with 16 GB or more, 4B is worth testing again.

The 179 s quiz overran its output limit and was written twice. The limit is now higher.

### What the model is not trusted with

Reading its answers, not only checking their format, changed the design:

- **Recommendations.** Given a class where the teacher spoke 82% of the time and students 0%, 2B advised *more* teacher talk. Python's rules now decide every recommendation and next step. The model only adds an activity idea, shown as "AI idea".
- **Sorting questions.** On 90 questions of real classes it agreed with my own labels 54 times. Fixed rules agree 73 times and answer at once, so they replaced it. Every report now shows what each question asks for, without AI.
- **Quiz answers.** Of 18 questions written from real articles, 4 had a wrong key or two right options. Now the model answers its own quiz a second time from the passage, with the options in another order. Only questions with the same single answer both times are kept. That helps, but not enough: of 23 questions that passed, 4 still had a wrong answer or a second right one. So the website shows the model's answer as a suggestion only, and **the teacher has to mark the right answer** before the quiz can be saved.
- **Sources for revision.** It cited the French Revolution for photosynthesis. Python now picks the passages for each topic.

## Quality on real material

Read by the developer on 29 December 2026: four public classes of 10 minutes and four encyclopedia articles. Teachers have not judged it yet.

| Task | Result |
|---|---|
| Lesson summary, 4 classes | The gist is right in all four. Of 11 key points, 9 are right and 2 partly wrong |
| Answers from materials, 5 questions with an answer in the text | 4 right. One gave a total for another year than the question asked about |
| 3 questions about something else | The model is not asked. The page says that nothing fits |
| Quiz | See above |
| Lesson objectives and concepts | Right, and all concepts are in the text |
| Suggestions, notes for parents, revision plan | Facts and actions come from rules. Ideas are usable but general |

## Install

```bash
sudo mkdir -p /etc/systemd/system/ollama.service.d
sudo cp deploy/ollama-interactiq.conf /etc/systemd/system/ollama.service.d/interactiq.conf
curl -fsSL https://ollama.com/install.sh -o /tmp/ollama_install.sh   # read it first
sh /tmp/ollama_install.sh
ollama pull qwen3.5:2b
ollama pull qwen3-embedding:0.6b
sudo cp deploy/interactiq-api-ai.conf /etc/systemd/system/interactiq-api.service.d/ai.conf
sudo systemctl daemon-reload && sudo systemctl restart interactiq-api
```

Copy the limits before installing, so Ollama never runs without them.

## Settings

| Variable | Meaning |
|---|---|
| `INTERACTIQ_LLM_MODEL` | Writing model. Empty turns AI features off |
| `INTERACTIQ_EMBED_MODEL` | Search model. It also compares a class with its lesson plan by meaning, about 80 s for 72 minutes. Empty keeps words only |
| `INTERACTIQ_OLLAMA_URL` | Must be this machine. Other addresses are refused |
| `INTERACTIQ_LLM_TIMEOUT_S` | Limit for one model call, 300 by default |

## Time and memory in use

Measured on the server with 2B, on real classes and articles:

| Request | Time |
|---|---:|
| Suggest next steps | 19 to 29 s |
| Notes for a parent meeting | 29 s |
| Answer a question from materials | 43 to 60 s |
| Revision plan | 104 s |
| Explain a learning gap | 57 s |
| Find objectives | 71 s |
| Lesson summary of 10 minutes | 78 to 91 s |
| Quiz with 3 questions, checked twice | 140 to 168 s |

The first request after a pause takes a few seconds longer, because the model is loaded again.

- The model uses up to 3.7 GB. At least 2.9 GB stayed free during all tests.
- Requests wait while a recording is analysed. The model leaves memory 60 seconds after its last use, and at once when a recording needs the server.
- `ollama ps` can show a "GPU" share on this server. There is no GPU. Ollama counts the matrix units of the processor (AMX) that way.

## Check

```bash
systemctl is-active ollama
ss -ltnp | grep 11434                              # must show 127.0.0.1 only
ollama list                                        # both models must be there
journalctl -u interactiq-api | grep insight        # kind, seconds, statements removed
```

## When it does not work

| Message on the page | Do this |
|---|---|
| No local language model is configured | Set `INTERACTIQ_LLM_MODEL` and restart the API |
| The configured model is not installed | `ollama pull` the name shown in the settings |
| The local model service is not running | `sudo systemctl restart ollama` |
| Took too long to answer | The server is busy. Try again, or raise the timeout |
| Not supported by the evidence, so it was discarded | Upload more relevant material, or name a narrower topic |

To switch AI off, remove `/etc/systemd/system/interactiq-api.service.d/ai.conf`, reload systemd, and restart the API. Everything else keeps working.
