import sys
import pathlib
import sqlite3
import time

sys.path.insert(0, str(pathlib.Path(__file__).parent.parent))

from backend.services.evidence.guidelines_db import (
    init_guidelines_db, insert_chunks, chunk_count, DB_PATH,
)
from backend.services.evidence.guidelines_crawler import crawl_all
from backend.services.evidence.guidelines_chunker import chunk_all
from backend.services.evidence.guidelines_embedder import embed_chunks

init_guidelines_db()

existing = chunk_count()
if existing > 0:
    if "--force" not in sys.argv:
        print(f"Index already built ({existing} chunks). Run with --force to rebuild.")
        sys.exit(0)
    else:
        with sqlite3.connect(DB_PATH) as conn:
            conn.execute("DELETE FROM guideline_chunks")
            conn.commit()
        print(f"Cleared {existing} existing chunks. Rebuilding...")

# --- crawl ---
t0 = time.time()
raw_results = crawl_all()
print(f"  Crawl:   {time.time() - t0:.1f}s")

# --- chunk ---
t1 = time.time()
chunks = chunk_all(raw_results)
print(f"  Chunk:   {time.time() - t1:.1f}s")

# --- embed ---
t2 = time.time()
embedded = embed_chunks(chunks)
print(f"  Embed:   {time.time() - t2:.1f}s")

# --- insert ---
t3 = time.time()
insert_chunks(embedded)
print(f"  Insert:  {time.time() - t3:.1f}s")

print(f"\nDone. Indexed {len(embedded)} chunks from {len(raw_results)} sources into openrx_guidelines.db")
print(f"Total time: {time.time() - t0:.1f}s")
