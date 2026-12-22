"""Turns a GitHub link into stored files and chunks.

github.py    link -> commit -> compressed archive
archive.py   archive -> source files (never written to disk, never run)
chunking.py  source file -> functions, classes and leftover code
cpp.py       the part of chunking that is special to C++
service.py   runs those steps and saves the result
"""
