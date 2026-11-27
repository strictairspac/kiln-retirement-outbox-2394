import os

DATABASE_URL = os.environ["DATABASE_URL"]
REDIS_URL = os.environ.get("REDIS_URL", "redis://redis:6379/0")
ARCHIVE_DIR = os.environ.get("ARCHIVE_DIR", "/var/lib/workbench/archive")
REPAIR_DELAY_SECONDS = int(os.environ.get("REPAIR_DELAY_SECONDS", "2"))
JWT_SECRET = os.environ["JWT_SECRET"]
DEMO_PASSWORD = os.environ["DEMO_PASSWORD"]
SEED_DEMO = os.environ.get("SEED_DEMO", "true").lower() == "true"
