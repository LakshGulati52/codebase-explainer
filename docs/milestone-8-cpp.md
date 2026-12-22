# Milestone 8: C++

## What was built

C++ files (`.cc`, `.cpp`, `.cxx`, `.h`, `.hh`, `.hpp`, `.hxx`) are now split into functions and classes, like Python files. Search, answers and citations needed no changes, because they only see chunks.

The new code is in `app/ingest/cpp.py`. `chunk_source` in `chunking.py` picks the right rules for each file's language.

## The hard part: macros

In `class FMT_API writer { ... }`, `FMT_API` is a macro. Only the preprocessor knows that, and running it would need every header and compiler flag. Without it, the parser takes the whole class for a function.

**The fix:** before parsing, macros in such places are replaced with spaces, in a copy that is used only for parsing. Everything keeps its position, so line numbers stay right, and the stored code is never changed. Macros are recognised by their capital letters and where they stand. That is a guess, but a wrong guess can only affect a chunk's name or edges, never its text.

The conditions of `#if` lines are hidden in the same way, because they aren't C++ and confused the parser too.

## Other rules special to C++

| Rule | Why |
|---|---|
| Names include namespaces, and `Stack<T>::push` becomes `Stack::push` | It is how people write and search for them |
| Methods of up to 5 lines inside a class stay in the class's chunk | C++ classes are full of one-line getters that mean little alone |
| `TEST(Queue, Push)` and `TEST_CASE("adds")` are functions, named with their arguments | Otherwise every test would be called `TEST` |
| Lines such as `}  // namespace fmt`, `public:` and `#endif` are not stored as chunks | They say nothing, and each would use up an embedding |

So for C++, every line is in exactly one chunk unless it is blank or only punctuation of that kind.

## Tried on real libraries

| Library | C++ files | Chunks | Lines outside any function or class |
|---|---|---|---|
| google/leveldb | 132 | 1,674 | 14% |
| gabime/spdlog | 157 | 2,653 | 18% |
| fmtlib/fmt | 71 | 2,785 | 13% |
| jarro2783/cxxopts | 8 | 291 | 5% |
| nlohmann/json | 633 | 5,813 | 11% |

- "Outside" is normal for includes, constants and comments at the top of a file.
- Keeping short methods with their class cut LevelDB from 2,310 chunks to 1,674.
- **Only leveldb and cxxopts fit the app's limits** of 500 files and 2,000 chunks. The others would be refused.
- The slowest C++ file took about 0.1 seconds.

**An independent check:** a separate script found LevelDB's definitions with plain text patterns and compared them with the chunks. Of 413, 408 matched. I read the other 5, and in each the script's pattern was wrong and the chunk was right.

**cxxopts** was also indexed from start to finish with a local database and fake embeddings: 294 chunks (3 from Python files) in 1.3 seconds. Search with real C++ embeddings hasn't been measured yet. Ten C++ questions are ready for the evaluation.

Python results are unchanged: 318 library files gave exactly the same chunks as before.

## Decisions

**Why not use Clang, which understands C++ fully?** It needs the project's build settings and headers, and it follows `#include` lines. That is slow and risky with untrusted code. tree-sitter reads one file as text.

**Why are `.h` files treated as C++?** They can be C or C++, and nothing in the name tells which. C++ rules read most C headers well. Plain `.c` files are not indexed.

## Known limits

- A macro written in small letters can still confuse the parser. The code stays searchable, but its name may be missing.
- When `#if` and `#else` each open a brace that is closed only once, nearby functions may get the wrong edges.

## Interview questions to practise

1. **Why is C++ harder to parse than Python?** Its meaning depends on macros and included files, so one file alone can be ambiguous. We accept a good guess, because a search tool doesn't need a compiler's precision.
2. **How do you know line numbers stay right after hiding macros?** They are replaced by the same number of bytes. A test compares the length of every line, and it caught a bug with non-English letters.
3. **How would you add another language?** Install its tree-sitter grammar, write a function that labels each line with its owner, and add its file endings. Splitting, storing, search and citations stay the same.
4. **Could a hostile C++ file hang the server?** File size is limited, our code doesn't use recursion, and the patterns are written to avoid slow backtracking. Tests use files built to trigger it, such as 60,000 unclosed `<`. The slowest took about a second.
