"""Quick sanity check of the gym database. Run: python scripts/check_db.py"""
import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "gym.db"
TODAY = "2026-06-30"  # the dataset's fixed "today"

conn = sqlite3.connect(DB_PATH)

print("Row counts:")
for table in ["members", "memberships", "payments", "visits", "workouts"]:
    count = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
    print(f"  {table}: {count}")

print("\nMembers by status:")
for status, count in conn.execute("SELECT status, COUNT(*) FROM members GROUP BY status"):
    print(f"  {status}: {count}")

print("\nFirst 3 members:")
for row in conn.execute("SELECT * FROM members LIMIT 3"):
    print(" ", row)

query = """
SELECT COUNT(*) FROM members m
WHERE m.status = 'active'
  AND NOT EXISTS (
      SELECT 1 FROM visits v
      WHERE v.member_id = m.member_id
        AND v.visit_date >= date(?, '-30 days')
  )
"""
count = conn.execute(query, (TODAY,)).fetchone()[0]
print(f"\nActive members with no visit in the last 30 days: {count}")
conn.close()