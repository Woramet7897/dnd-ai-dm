"""
paths.py — Central directory and file path configuration.
Pure standard library only. No project module imports.
"""

import os

# Root directory of the repository
BASE_DIR: str = os.path.dirname(os.path.abspath(__file__))

# Primary directories
DATA_DIR: str = os.path.join(BASE_DIR, "data")
CATALOG_DIR: str = os.path.join(DATA_DIR, "catalogs")
DOCS_DIR: str = os.path.join(BASE_DIR, "docs")

# Optional isolated save root for dev screenshot seeding (never touches real saves/ when set)
_DEV_SAVE_ROOT: str = os.environ.get("DND_DEV_SAVE_ROOT", "").strip()
_ACTIVE_SAVE_ROOT: str = os.path.abspath(_DEV_SAVE_ROOT) if _DEV_SAVE_ROOT else BASE_DIR

SAVES_DIR: str = os.path.join(_ACTIVE_SAVE_ROOT, "saves")
WORLD_SAVES_DIR: str = os.path.join(_ACTIVE_SAVE_ROOT, "world_saves")
BACKUP_DIR: str = os.path.join(_ACTIVE_SAVE_ROOT, "save_backups")
