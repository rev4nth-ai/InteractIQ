# Teaching materials and grounded answers

Written for engineers. Date: 29 December 2026.

## Flow

```text
Upload (PDF, PPTX, DOCX, TXT, MD)
  -> extract text per page or slide     in a separate process with limits; original file is discarded
  -> 160-word passages, 30 overlap      a passage never crosses a page
  -> embed with qwen3-embedding:0.6b    optional, runs in the background
Question or topic
  -> passages of this classroom only
  -> keep a passage only if its meaning fits, or if it holds nearly every important word
  -> order by 60% meaning + 40% word match (BM25)
  -> best 3 or 4 passages, labelled S1, S2, ...
  -> nothing fits: say so, and do not ask the model
  -> Qwen writes JSON with source ids
  -> checks -> page shows the answer with its sources
```

## Checks after generation

The model is not trusted to follow its instructions. `insights.check` enforces them:

| Check | Action |
|---|---|
| Output does not match the JSON schema | Retry once, then fail with a message |
| A citation names a source that was not supplied | Remove the citation. Remove the statement if none is left |
| A number is not in the facts or sources | Remove the statement |
| Quiz options repeat | Remove the question |
| Nothing is left | Fail and say so |
| No passage fits the question | The model is not asked at all |

The page shows how many statements were removed. These checks do not prove that a sentence follows from its source, and they cannot tell whether a quiz answer is right. A teacher still has to read the result.

## Isolation and privacy

- Every passage row carries its classroom id, and every query filters on it.
- Access to the classroom is checked before retrieval.
- Student names are never put in a prompt.
- Text inside a document is labelled as reference material, not instructions. The model has no tools, so a hostile document cannot make it act.

## Deletion

Deleting a material removes its passages and vectors. Deleting a student removes their marks and generated text. Deleting a session removes AI notes about it. Answers already generated from a deleted material keep the quoted passages until the answer is deleted.

## Limits

- Scanned pages have no text and are refused. There is no text recognition.
- Vectors are stored as bytes and compared in Python. That is fast enough for some thousands of passages per classroom. Beyond that, move to `pgvector`.
- The search box on the Materials tab matches words only, so it never waits for the model.
- The search cut-off was measured on short lesson texts and encyclopedia articles, not on real school documents.
- Until a new document has been read by the embedding model, only word search finds it. That takes about a second per passage, and longer while a recording is analysed.

## Measured search quality

Measured on the server, 29 December 2026: 9 articles from the Simple English Wikipedia (CC BY-SA) in 100 passages, 26 questions asked in other words, and 8 questions about something else.

| Method | Right passage first | Right passage in the first four | Unrelated question gets no passage |
|---|---:|---:|---:|
| Words only | 16 of 26 | 21 of 26 | 3 of 8 |
| Released version: words and meaning | 17 of 26 | 25 of 26 | 3 of 8 |
| **Now: meaning must fit** | **18 of 26** | **25 of 26** | **8 of 8** |

Before, one shared word was enough. "What does a verb do in a sentence?" found a passage about death sentences in the French Revolution, and the model had to refuse by itself. On a second set of 20 short lesson texts with 21 questions and 8 unrelated ones, the results are 19, 21, and 8 of 8. All 19 single search terms, such as "caldera", still find their passage.

The best similarity was 0.43 or more for every question the texts answer, and 0.36 or less for every unrelated one. The cut-off is 0.37. I wrote the questions myself, so this is a small test by the developers.

## Choice of embedding model

Measured on the server, 29 December 2026: 20 short school passages, 21 paraphrased questions, 8 off-topic questions.

| Model | Right passage first | Lowest right score | Highest off-topic score | Loaded size |
|---|---:|---:|---:|---:|
| **qwen3-embedding:0.6b with instruction** | **21 of 21** | **0.44** | **0.30** | 1.29 GB |
| embeddinggemma with prefix | 19 of 21 | 0.24 | 0.19 | 0.69 GB |
| nomic-embed-text with prefix | 19 of 21 | 0.46 | 0.53 | 0.39 GB |

Qwen was chosen because it found every passage and separates relevant from irrelevant clearly. The cut-off is 0.37.
