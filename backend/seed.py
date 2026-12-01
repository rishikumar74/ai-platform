"""Create the demo account with sample tasks and documents.

Usage (from the backend folder, with the virtual environment active):
    python seed.py           # create missing demo data; safe to run on an existing database
    python seed.py --reset   # delete the demo account and recreate it

Also makes sure the admin account and the demo goals exist (used when upgrading from v1).
"""
import sys
from datetime import date, timedelta
from pathlib import Path

from sqlalchemy import select

from app.config import get_settings
from app.database import SessionLocal, init_db
from app.models import ActivityLog, Goal, Task, TaskDependency, User, utcnow
from app.routers.documents import ingest_file
from app.security import hash_password

DEMO_EMAIL = "demo@example.com"
DEMO_PASSWORD = "demo123"
ADMIN_EMAIL = "admin@example.com"
ADMIN_PASSWORD = "admin123"
DEMO_GOALS = [
    (
        "Complete the major project",
        "Finish implementation, report and viva for the final year project.",
        20,
        ["Complete major project Review 2", "Literature survey: 10 papers", "Write testing chapter of report", "Prepare for mock viva", "Clean up GitHub repository"],
    ),
    (
        "Get placement ready",
        "Resume, DSA practice and internship paperwork before placement season.",
        30,
        ["Update resume with project details", "Practice DSA: graphs", "Submit internship report"],
    ),
]
SAMPLE_DIR = Path(__file__).parent / "sample_data"

# v3 demo data: effort estimates (hours), actual hours on finished work (so the AI can learn how
# accurate your estimates are) and dependencies between tasks.
DEMO_ESTIMATES = {
    "Complete major project Review 2": None,
    "Finalize database schema": (3, 4),
    "Implement authentication module": (4, 5.5),
    "Build RAG pipeline": (8, None),
    "Prepare Review 2 slides": (3, None),
    "Literature survey: 10 papers": (6, 7),
    "Submit internship report": (1.5, None),
    "Pay semester exam fee": (0.5, None),
    "Read chapter 5 of Operating Systems": (2, 2),
    "Practice DSA: graphs": (3, 4),
    "Update resume with project details": (1, 1.5),
    "Book lab slot for testing": (0.5, None),
    "Write testing chapter of report": (6, None),
    "Prepare for mock viva": (4, None),
    "Clean up GitHub repository": (1.5, 2),
}
DEMO_DEPENDENCIES = [  # (task, depends on)
    ("Prepare Review 2 slides", "Build RAG pipeline"),
    ("Write testing chapter of report", "Book lab slot for testing"),
    ("Prepare for mock viva", "Write testing chapter of report"),
    ("Prepare for mock viva", "Prepare Review 2 slides"),
]


def build_sample_docx() -> Path:
    """Create a DOCX sample so the demo shows all three supported formats paths (TXT + DOCX)."""
    import docx

    path = SAMPLE_DIR / "product_requirements.docx"
    if path.exists():
        return path
    d = docx.Document()
    d.add_heading("TaskFlow Mobile App - Product Requirements", 0)
    d.add_paragraph(
        "TaskFlow is a mobile app that helps students plan study sessions. The first release (v1.0) is planned "
        "for 15 December and targets Android devices running Android 10 or newer."
    )
    d.add_heading("Core Features", 1)
    for item in [
        "Study planner: students add subjects and exam dates; the app generates a weekly study schedule.",
        "Pomodoro timer with 25-minute focus sessions and 5-minute breaks, configurable in settings.",
        "Progress tracking: daily streaks and a weekly report of hours studied per subject.",
        "Offline mode: all data is stored locally with SQLite and synced to the cloud when online.",
    ]:
        d.add_paragraph(item, style="List Bullet")
    d.add_heading("Non-Functional Requirements", 1)
    d.add_paragraph(
        "The app must launch in under 2 seconds on a mid-range phone, use less than 150 MB of storage, and "
        "support English and Hindi. User data is encrypted at rest using AES-256."
    )
    d.add_heading("Budget and Team", 1)
    t = d.add_table(rows=1, cols=2)
    t.rows[0].cells[0].text, t.rows[0].cells[1].text = "Item", "Value"
    for k, v in [("Total budget", "Rs. 6,50,000"), ("Team size", "5 (2 Android devs, 1 backend, 1 designer, 1 QA)"), ("Beta testers", "200 students")]:
        row = t.add_row().cells
        row[0].text, row[1].text = k, v
    d.save(str(path))
    return path


def ensure_admin(db) -> None:
    if db.scalar(select(User).where(User.email == ADMIN_EMAIL)):
        return
    db.add(User(full_name="Platform Admin", email=ADMIN_EMAIL, password_hash=hash_password(ADMIN_PASSWORD), role="admin"))
    db.commit()
    print(f"  created admin account {ADMIN_EMAIL} / {ADMIN_PASSWORD}")


def ensure_demo_goals(db, user: User) -> None:
    if db.scalar(select(Goal).where(Goal.user_id == user.id)):
        return
    today = date.today()
    for title, desc, days, task_titles in DEMO_GOALS:
        goal = Goal(user_id=user.id, title=title, description=desc, target_date=today + timedelta(days=days))
        db.add(goal)
        db.flush()
        for t in db.scalars(select(Task).where(Task.user_id == user.id, Task.title.in_(task_titles))).all():
            t.goal_id = goal.id
            for sub in t.subtasks:
                sub.goal_id = goal.id
    db.commit()
    print("  created demo goals")


def ensure_v3_demo(db, user: User) -> None:
    """Add estimates, actual hours and dependencies to the demo tasks (only if they have none yet)."""
    tasks = {t.title: t for t in db.scalars(select(Task).where(Task.user_id == user.id)).all()}
    if db.scalar(select(TaskDependency).where(TaskDependency.user_id == user.id)) or any(t.estimated_hours for t in tasks.values()):
        return
    for title, hours in DEMO_ESTIMATES.items():
        t = tasks.get(title)
        if t is None or hours is None:
            continue
        t.estimated_hours, t.actual_hours = hours
        if t.status == "in_progress" and t.started_at is None:
            t.started_at = t.created_at
    for a, b in DEMO_DEPENDENCIES:
        if a in tasks and b in tasks:
            db.add(TaskDependency(user_id=user.id, task_id=tasks[a].id, depends_on_id=tasks[b].id))
    db.commit()
    print("  added effort estimates and task dependencies to the demo data")


def seed(reset: bool = False) -> None:
    init_db()  # also upgrades an older database (adds new tables/columns, keeps data)
    db = SessionLocal()
    try:
        ensure_admin(db)
        existing = db.scalar(select(User).where(User.email == DEMO_EMAIL))
        if existing and not reset:
            ensure_demo_goals(db, existing)
            ensure_v3_demo(db, existing)
            print(f"Demo account already exists ({DEMO_EMAIL}); your data was kept. Use --reset to recreate it.")
            return
        if existing:
            for f in get_settings().vectors_path.glob(f"user_{existing.id}.*"):
                f.unlink()
            for doc in existing.documents:
                (get_settings().uploads_path / doc.stored_name).unlink(missing_ok=True)
            db.delete(existing)
            db.commit()
            from app.services import vector_store

            vector_store._cache.pop(existing.id, None)

        user = User(full_name="Demo Student", email=DEMO_EMAIL, password_hash=hash_password(DEMO_PASSWORD))
        db.add(user)
        db.flush()
        today = date.today()
        now = utcnow()

        def task(title, desc, priority, status, due_in, created_days_ago, completed_days_ago=None, parent=None):
            t = Task(
                user_id=user.id,
                parent_id=parent.id if parent else None,
                title=title,
                description=desc,
                priority=priority,
                status=status,
                deadline=today + timedelta(days=due_in) if due_in is not None else None,
                created_at=now - timedelta(days=created_days_ago),
                completed_at=now - timedelta(days=completed_days_ago) if completed_days_ago is not None else None,
            )
            db.add(t)
            db.flush()
            return t

        # Main project with subtasks
        proj = task("Complete major project Review 2", "Module design, database design and 50% working demo.", "high", "in_progress", 6, 12)
        task("Finalize database schema", "Tables for users, tasks, documents and chunks.", "high", "completed", 2, 12, 9, proj)
        task("Implement authentication module", "JWT login and registration.", "high", "completed", 3, 11, 7, proj)
        task("Build RAG pipeline", "Chunking, embeddings and FAISS search.", "high", "in_progress", 5, 10, None, proj)
        task("Prepare Review 2 slides", "Max 15 slides, every member presents.", "medium", "todo", 6, 5, None, proj)

        task("Literature survey: 10 papers", "Summarise 10 recent papers on RAG and task automation.", "medium", "completed", -8, 13, 10)
        task("Submit internship report", "Upload the signed report to the placement portal.", "high", "todo", -2, 9)
        task("Pay semester exam fee", "", "medium", "todo", -1, 6)
        task("Read chapter 5 of Operating Systems", "Deadlock detection and avoidance.", "low", "completed", -3, 8, 4)
        task("Practice DSA: graphs", "Solve 5 problems on BFS/DFS and shortest paths.", "medium", "completed", 1, 7, 2)
        task("Update resume with project details", "", "medium", "completed", 4, 6, 1)
        task("Book lab slot for testing", "Need 2 hours on Friday.", "low", "todo", 3, 3)
        task("Write testing chapter of report", "Unit, integration and user acceptance tests.", "medium", "todo", 14, 2)
        task("Prepare for mock viva", "Revise architecture and RAG explanation.", "high", "todo", 20, 1)
        task("Clean up GitHub repository", "Add README, remove unused files.", "low", "completed", 2, 5, 0)

        activity = [
            (12, "task_created", "task", "Created task \"Complete major project Review 2\""),
            (10, "task_completed", "task", "Completed task \"Literature survey: 10 papers\""),
            (9, "task_completed", "task", "Completed task \"Finalize database schema\""),
            (7, "task_completed", "task", "Completed task \"Implement authentication module\""),
            (4, "task_completed", "task", "Completed task \"Read chapter 5 of Operating Systems\""),
            (2, "task_completed", "task", "Completed task \"Practice DSA: graphs\""),
            (1, "task_completed", "task", "Completed task \"Update resume with project details\""),
            (0, "task_completed", "task", "Completed task \"Clean up GitHub repository\""),
        ]
        for days_ago, action, etype, desc in activity:
            db.add(ActivityLog(user_id=user.id, action=action, entity_type=etype, description=desc, created_at=now - timedelta(days=days_ago, hours=2)))
        db.commit()

        files = [SAMPLE_DIR / "team_handbook.txt", SAMPLE_DIR / "major_project_guidelines.txt", build_sample_docx()]
        for f in files:
            doc = ingest_file(db, user, f.name, f.read_bytes())
            print(f"  indexed {doc.filename}: {doc.num_chunks} chunks")
        ensure_demo_goals(db, user)
        ensure_v3_demo(db, user)

        print(f"Demo data ready. Login: {DEMO_EMAIL} / {DEMO_PASSWORD}  |  Admin: {ADMIN_EMAIL} / {ADMIN_PASSWORD}")
    finally:
        db.close()


if __name__ == "__main__":
    seed(reset="--reset" in sys.argv)
