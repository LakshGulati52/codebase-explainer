# Search evaluation

30 questions about `pallets/flask` at commit `49943b5`, embedded with `gemini-embedding-2`. Written by `python -m eval.run`.

| Search | Right answer first (Hit@1) | In the top 5 (Hit@5) | MRR |
|---|---|---|---|
| keyword | 13% | 50% | 0.31 |
| vector | 33% | 80% | 0.55 |
| hybrid | 30% | 77% | 0.48 |

## Hit@5 by kind of question

| Kind | Questions | keyword | vector | hybrid |
|---|---|---|---|---|
| Uses a name from the code | 10 | 80% | 80% | 100% |
| Describes it in similar words | 10 | 60% | 90% | 80% |
| Uses different words | 10 | 10% | 70% | 50% |

## Every question

Position of the first right answer. `-` means not
in the top 10.

| Question | keyword | vector | hybrid |
|---|---|---|---|
| What does make_response accept as a return value? | 4 | 2 | 2 |
| What do double underscores do in from_prefixed_env? | 1 | 2 | 1 |
| How does jsonify build its response? | - | 2 | 5 |
| How is session_transaction implemented in the test client? | 3 | 6 | 5 |
| What is teardown_appcontext for? | 6 | 4 | 4 |
| What arguments does send_from_directory take? | 1 | 1 | 1 |
| How does find_best_app choose an application? | 2 | 2 | 2 |
| What does TaggedJSONSerializer.untag do? | 3 | 1 | 2 |
| Why would I use stream_with_context? | 3 | 6 | 2 |
| How does copy_current_request_context work? | 1 | 1 | 1 |
| How is a view function's return value turned into a response object? | 2 | 1 | 1 |
| How does Flask decide which error handler to use for an exception? | 8 | 2 | 2 |
| What happens when a blueprint is registered on the app? | 1 | 1 | 1 |
| How is the session cookie signed? | - | 2 | - |
| When is the session cookie sent to the browser? | 2 | 10 | 6 |
| How are flashed messages stored and read back? | 3 | 2 | 2 |
| How are environment variables loaded from a dotenv file? | 2 | 4 | 1 |
| Where are before_request functions actually called? | - | 2 | 3 |
| How does Flask run an async view? | 6 | 2 | 4 |
| How is the root path of a module found? | 2 | 1 | 1 |
| What stops me adding a page after the site has started handling visitors? | - | 9 | - |
| Can JavaScript on the page read the login cookie? | - | 1 | 3 |
| How long does someone stay signed in after closing the browser? | - | 1 | 1 |
| What happens when my code crashes while serving a visitor? | - | 9 | - |
| What is the first code to run when the web server passes on a visit? | - | 3 | 6 |
| Can I reject uploads that are too big? | 7 | 5 | 4 |
| How are dates and unique ids converted before being sent to the browser as data? | - | 5 | - |
| Which code fills an HTML page with values? | - | - | - |
| How can I let people download files without exposing the rest of the disk? | 2 | 1 | 1 |
| How can I list every address my site answers from the terminal? | - | 1 | 3 |
