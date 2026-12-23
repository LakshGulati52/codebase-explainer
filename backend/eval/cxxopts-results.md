# Search evaluation

10 questions about `jarro2783/cxxopts` at commit `e1ba1d1`, embedded with `gemini-embedding-2`. Written by `python -m eval.run`.

| Search | Right answer first (Hit@1) | In the top 5 (Hit@5) | MRR |
|---|---|---|---|
| keyword | 30% | 60% | 0.40 |
| vector | 60% | 70% | 0.68 |
| hybrid | 50% | 70% | 0.57 |

## Hit@5 by kind of question

| Kind | Questions | keyword | vector | hybrid |
|---|---|---|---|---|
| Uses a name from the code | 4 | 100% | 100% | 100% |
| Describes it in similar words | 3 | 67% | 33% | 67% |
| Uses different words | 3 | 0% | 67% | 33% |

## Every question

Position of the first right answer. `-` means not
in the top 10.

| Question | keyword | vector | hybrid |
|---|---|---|---|
| What does throw_or_mimic do? | 2 | 1 | 1 |
| How does checked_parse_arg get an option's value? | 1 | 1 | 1 |
| What does consume_positional return? | 1 | 1 | 1 |
| Why is finalise_aliases needed? | 1 | 1 | 1 |
| What happens when an integer argument is too large for its type? | 5 | 7 | 4 |
| How is the full help text put together? | 3 | 2 | 1 |
| How are errors reported when exceptions are disabled? | - | 6 | 6 |
| Which words switch a yes or no setting on? | - | 1 | - |
| How is long text made to fit a narrow terminal? | - | 1 | 3 |
| What if someone types a flag the program doesn't know? | - | - | - |
