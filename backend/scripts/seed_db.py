"""Create the fictional gym database used by the Ask Your Data project.

Everything here is randomly generated with a fixed seed. No real people or
real data are involved. The dataset treats 2026-06-30 as "today", so a question
like "in the last 30 days" always gives the same answer.

Run from the backend folder:  python scripts/seed_db.py
"""
import random
import sqlite3
from datetime import date, timedelta
from pathlib import Path

SEED = 42
TODAY = date(2026, 6, 30)  # the dataset's fixed "today"
NUM_MEMBERS = 120
DB_PATH = Path(__file__).resolve().parent.parent / "data" / "gym.db"

FIRST_NAMES = [
    "Aarav", "Vihaan", "Aditya", "Arjun", "Rohan", "Karan", "Siddharth", "Omkar",
    "Prathamesh", "Tejas", "Saurabh", "Nikhil", "Amit", "Rahul", "Yash", "Pranav",
    "Ananya", "Diya", "Isha", "Kavya", "Meera", "Neha", "Priya", "Riya",
    "Sakshi", "Shruti", "Sneha", "Pooja", "Tanvi", "Aishwarya", "Komal", "Rutuja",
]
LAST_NAMES = [
    "Patil", "Deshmukh", "Kulkarni", "Joshi", "Shinde", "Jadhav", "More", "Pawar",
    "Gaikwad", "Kale", "Chavan", "Bhosale", "Mane", "Salunkhe", "Kamble", "Desai",
    "Naik", "Gokhale", "Phadke", "Sawant", "Thorat", "Waghmare", "Mulik", "Dixit",
]
CITIES = ["Pune", "Mumbai", "Solapur", "Nashik", "Nagpur", "Kolhapur", "Satara", "Sangli"]

PLANS = {"Basic": 800, "Standard": 1200, "Premium": 2000}  # monthly fee in rupees
TERMS = [1, 3, 6, 12]  # membership length in months
PAYMENT_METHODS = ["UPI", "Card", "Cash", "Net Banking"]
WORKOUTS = {  # calories burned per minute, roughly
    "Cardio": 8, "Strength": 6, "Yoga": 3, "HIIT": 11, "Zumba": 7, "Cycling": 9,
}

SCHEMA = """
CREATE TABLE members (
    member_id   INTEGER PRIMARY KEY,
    first_name  TEXT NOT NULL,
    last_name   TEXT NOT NULL,
    email       TEXT NOT NULL UNIQUE,
    city        TEXT NOT NULL,
    join_date   TEXT NOT NULL,
    status      TEXT NOT NULL CHECK (status IN ('active', 'inactive'))
);

CREATE TABLE memberships (
    membership_id INTEGER PRIMARY KEY,
    member_id     INTEGER NOT NULL REFERENCES members(member_id),
    plan_name     TEXT NOT NULL,
    start_date    TEXT NOT NULL,
    end_date      TEXT NOT NULL,
    monthly_fee   INTEGER NOT NULL
);

CREATE TABLE visits (
    visit_id         INTEGER PRIMARY KEY,
    member_id        INTEGER NOT NULL REFERENCES members(member_id),
    visit_date       TEXT NOT NULL,
    check_in_time    TEXT NOT NULL,
    duration_minutes INTEGER NOT NULL
);

CREATE TABLE payments (
    payment_id    INTEGER PRIMARY KEY,
    member_id     INTEGER NOT NULL REFERENCES members(member_id),
    membership_id INTEGER NOT NULL REFERENCES memberships(membership_id),
    payment_date  TEXT NOT NULL,
    amount        INTEGER NOT NULL,
    method        TEXT NOT NULL,
    status        TEXT NOT NULL CHECK (status IN ('paid', 'failed'))
);

CREATE TABLE workouts (
    workout_id       INTEGER PRIMARY KEY,
    visit_id         INTEGER NOT NULL REFERENCES visits(visit_id),
    workout_type     TEXT NOT NULL,
    duration_minutes INTEGER NOT NULL,
    calories_burned  INTEGER NOT NULL
);

CREATE INDEX idx_visits_member_date ON visits(member_id, visit_date);
CREATE INDEX idx_memberships_member ON memberships(member_id);
CREATE INDEX idx_payments_member ON payments(member_id);
CREATE INDEX idx_workouts_visit ON workouts(visit_id);
"""


def generate(rng):
    """Build all rows in memory and return them as lists of tuples."""
    members, memberships, payments, visits, workouts = [], [], [], [], []
    membership_id = payment_id = visit_id = workout_id = 0

    earliest_join = date(2024, 1, 1)
    latest_join = TODAY - timedelta(days=14)
    join_span = (latest_join - earliest_join).days

    for member_id in range(1, NUM_MEMBERS + 1):
        first = rng.choice(FIRST_NAMES)
        last = rng.choice(LAST_NAMES)
        email = f"{first}.{last}{member_id}@example.com".lower()
        city = rng.choice(CITIES)
        join_date = earliest_join + timedelta(days=rng.randint(0, join_span))

        plan = rng.choice(list(PLANS))
        visit_probability = rng.uniform(0.12, 0.5)  # chance of visiting on any day

        # About 1 in 5 members stop coming to the gym 31-120 days before "today".
        stop_visiting = None
        if rng.random() < 0.2:
            candidate = TODAY - timedelta(days=rng.randint(31, 120))
            if candidate > join_date:
                stop_visiting = candidate

        # Memberships: one after another until the member leaves or today is reached.
        periods = []
        last_end = join_date
        start = join_date
        while start <= TODAY:
            term = rng.choice(TERMS)
            end = start + timedelta(days=term * 30 - 1)
            if rng.random() < 0.2:
                plan = rng.choice(list(PLANS))
            fee = PLANS[plan]

            membership_id += 1
            memberships.append(
                (membership_id, member_id, plan, start.isoformat(), end.isoformat(), fee)
            )

            payment_id += 1
            pay_status = "paid" if rng.random() < 0.95 else "failed"
            payments.append(
                (payment_id, member_id, membership_id, start.isoformat(),
                 fee * term, rng.choice(PAYMENT_METHODS), pay_status)
            )

            periods.append((start, end))
            last_end = end
            if rng.random() < 0.15:  # member leaves after this membership
                break
            start = end + timedelta(days=1)

        status = "active" if last_end >= TODAY else "inactive"
        members.append(
            (member_id, first, last, email, city, join_date.isoformat(), status)
        )

        # Visits only happen on days covered by a membership, never after "today".
        for period_start, period_end in periods:
            day = period_start
            last_day = min(period_end, TODAY)
            while day <= last_day:
                still_coming = stop_visiting is None or day <= stop_visiting
                if still_coming and rng.random() < visit_probability:
                    visit_id += 1
                    duration = rng.randint(30, 120)
                    check_in = f"{rng.randint(6, 21):02d}:{rng.choice([0, 15, 30, 45]):02d}"
                    visits.append(
                        (visit_id, member_id, day.isoformat(), check_in, duration)
                    )

                    # Each visit has one or two workouts that share the visit time.
                    count = rng.choice([1, 2])
                    for _ in range(count):
                        workout_type = rng.choice(list(WORKOUTS))
                        minutes = duration // count
                        calories = int(minutes * WORKOUTS[workout_type] * rng.uniform(0.9, 1.1))
                        workout_id += 1
                        workouts.append(
                            (workout_id, visit_id, workout_type, minutes, calories)
                        )
                day += timedelta(days=1)

    return members, memberships, payments, visits, workouts


def main():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    if DB_PATH.exists():
        DB_PATH.unlink()  # start fresh every time

    rng = random.Random(SEED)  # fixed seed = same data on every run
    members, memberships, payments, visits, workouts = generate(rng)

    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA)
    conn.executemany("INSERT INTO members VALUES (?,?,?,?,?,?,?)", members)
    conn.executemany("INSERT INTO memberships VALUES (?,?,?,?,?,?)", memberships)
    conn.executemany("INSERT INTO payments VALUES (?,?,?,?,?,?,?)", payments)
    conn.executemany("INSERT INTO visits VALUES (?,?,?,?,?)", visits)
    conn.executemany("INSERT INTO workouts VALUES (?,?,?,?,?)", workouts)
    conn.commit()
    conn.close()

    print(f"Database created at {DB_PATH}")
    print(f"members={len(members)} memberships={len(memberships)} payments={len(payments)} "
          f"visits={len(visits)} workouts={len(workouts)}")


if __name__ == "__main__":
    main()