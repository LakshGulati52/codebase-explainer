"""Turns a GitHub link into stored files and chunks.

github.py    link -> commit -> compressed archive
archive.py   archive -> source files (never written to disk, never run)
chunking.py  source file -> functions, classes and leftover code
service.py   runs those steps and saves the result
"""
