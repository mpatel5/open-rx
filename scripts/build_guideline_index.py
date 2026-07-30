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

include_mothertobaby = "--no-mothertobaby" not in sys.argv
include_dailymed = "--no-dailymed" not in sys.argv
force = "--force" in sys.argv
mothertobaby_only = "--mothertobaby-only" in sys.argv
dailymed_only = "--dailymed-only" in sys.argv

init_guidelines_db()

existing = chunk_count()
if mothertobaby_only or dailymed_only:
    with sqlite3.connect(DB_PATH) as conn:
        if mothertobaby_only:
            deleted = conn.execute(
                "DELETE FROM guideline_chunks WHERE source_url LIKE ?",
                ("%mothertobaby.org/fact-sheets/%",),
            ).rowcount
            print(f"Cleared {deleted} existing MotherToBaby chunks.")
        if dailymed_only:
            deleted = conn.execute(
                "DELETE FROM guideline_chunks WHERE source_url LIKE ?",
                ("%dailymed.nlm.nih.gov/dailymed/drugInfo.cfm%",),
            ).rowcount
            print(f"Cleared {deleted} existing DailyMed chunks.")
        conn.commit()
elif existing > 0:
    if not force:
        print(f"Index already built ({existing} chunks). Run with --force to rebuild.")
        sys.exit(0)
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("DELETE FROM guideline_chunks")
        conn.commit()
    print(f"Cleared {existing} existing chunks. Rebuilding...")

# --- crawl ---
t0 = time.time()
if mothertobaby_only:
    from backend.services.evidence.guidelines_crawler import mothertobaby_sources
    raw_results = crawl_all(sources=mothertobaby_sources())
elif dailymed_only:
    from backend.services.evidence.guidelines_crawler import dailymed_sources
    raw_results = crawl_all(sources=dailymed_sources())
else:
    raw_results = crawl_all(
        include_mothertobaby=include_mothertobaby,
        include_dailymed=include_dailymed,
    )
print(f"  Crawl:   {time.time() - t0:.1f}s  ({len(raw_results)} sources)")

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

print(
    f"\nDone. Indexed {len(embedded)} chunks from {len(raw_results)} sources into openrx_guidelines.db"
)
print(f"Total time: {time.time() - t0:.1f}s")
mtb = sum(1 for r in raw_results if "mothertobaby.org" in (r.get("url") or ""))
dm = sum(1 for r in raw_results if "dailymed.nlm.nih.gov" in (r.get("url") or ""))
print(f"MotherToBaby sources in this build: {mtb}")
print(f"DailyMed sources in this build: {dm}")
