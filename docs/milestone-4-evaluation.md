# Milestone 4: Measuring search

## What was built

- 40 questions with known right answers: 30 about Flask (Python) and 10 about cxxopts (C++).
- A script that asks each question in all three search modes and records how high the right code appears.

Only the search is measured, not the answers Gemini writes. If search misses the right code, the answer can't cite it.

## Results

| Search | Flask: first | Flask: top 5 | Flask: top 8 | Flask: MRR | cxxopts: top 5 | cxxopts: top 8 | cxxopts: MRR |
|---|---|---|---|---|---|---|---|
| Keyword | 13% | 50% | 63% | 0.31 | 60% | 60% | 0.40 |
| Vector | 33% | **80%** | **87%** | **0.55** | 70% | **90%** | **0.68** |
| Hybrid (used by the app) | 30% | 77% | 83% | 0.48 | 70% | 80% | 0.57 |

- **First / top 5 / top 8:** the share of questions with a right answer that high. The app sends the top 8 pieces to Gemini, so top 8 matters most.
- **MRR:** the average of 1 / position. 1.0 means always first.

Every question's result is in [flask-results.md](../backend/eval/flask-results.md) and [cxxopts-results.md](../backend/eval/cxxopts-results.md). Top 8 was worked out from the same runs.

Flask, right answer in the top 5, by kind of question (10 of each):

| Kind | Keyword | Vector | Hybrid |
|---|---|---|---|
| Uses a name from the code | 80% | 80% | **100%** |
| Describes it in similar words | 60% | **90%** | 80% |
| Uses different words | 10% | **70%** | 50% |

## What the results say

**Meaning search matters most.** On Flask it raised top 5 from 50% to 80%.

**Hybrid did not win overall, which was a surprise.** It was best when a question names something in the code, and worse than vector search when the question uses different words. In those questions the keyword search matches ordinary words such as "page" or "site". Hybrid trusts both lists equally, so weak keyword matches push good results down.

**Tests crowd the results.** About half of the top 8 pieces for Flask came from its tests and examples. Tests describe behaviour in words close to a question's, but the marked answer is the code that does the work.

**The gap is small.** Vector and hybrid differ by one question out of 30 in the top 5, which could be chance.

## Decisions

**Why not change the search now?** Tuning it on these 40 questions and then quoting the score on the same 40 would be like seeing the exam first. A fair change needs new questions that played no part in choosing it.

**What would I try?** Give the keyword list less weight unless the question contains a name from the code, and rank tests lower unless the question is about tests.

**Why three kinds of question?** An average hides what each search is good at. The kinds show it.

**Why fix the commit?** Code changes. With a fixed commit, scores from before and after a change can be compared.

**Why does the script stop if embeddings are unavailable?** The app falls back to keywords. In a measurement, that would quietly give hybrid the keyword score.

## Limits

- 40 questions is a small set, and two projects can't represent all code.
- The questions and answers were written with an AI assistant's help by reading the code. The answers were fixed before any scores were seen.
- Only the listed functions count. Another function, or a test, may also help a reader, so real usefulness may be higher than the score.

## Run it again

```powershell
cd backend
.venv\Scripts\python -m eval.run flask --index
.venv\Scripts\python -m eval.run flask
```

Use `cxxopts` for the C++ set. Question vectors are saved on disk, so repeat runs are free.

## Interview questions to practise

1. **How good is your search?** For Flask, the right code is in the 8 pieces sent to the model for 83% of questions, and in the top 5 for 77%.
2. **Is hybrid better than vector search?** Not on these questions overall. It was better for exact names and worse for reworded questions.
3. **Then why keep hybrid?** It found every question that used a name, it still works when the embedding service is down, and the overall gap is one question in 30. I would change it only with new test questions.
4. **What is MRR?** For each question, 1 divided by the position of the first right answer, then averaged. It rewards putting the right answer near the top.
5. **Do these scores show that the answers are correct?** No. They show that the right code reached the model. Checking answers would need its own test.
6. **How did you avoid fooling yourself?** The answers were fixed before scoring, the commit is fixed, bad labels stop the script, and I did not tune on the test questions.
