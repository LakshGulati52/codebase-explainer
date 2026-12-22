"""Every indexing limit in one place. Repositories are untrusted input."""

MB = 1024 * 1024

MAX_DOWNLOAD_BYTES = 25 * MB  # compressed archive
MAX_UNPACKED_BYTES = 200 * MB  # stops "zip bombs": small archives that expand hugely
MAX_ARCHIVE_ENTRIES = 20_000
MAX_DOWNLOAD_SECONDS = 60

MAX_FILE_BYTES = 200 * 1024  # larger files are skipped, not an error
MAX_FILES = 500
MAX_TOTAL_SOURCE_BYTES = 10 * MB
MAX_PATH_LENGTH = 500

MAX_CHUNKS = 2_000
MAX_CHUNK_LINES = 120
MAX_CHUNK_CHARS = 6_000

MAX_ACTIVE_JOBS = 3  # running or waiting
STALE_AFTER_MINUTES = 10
