from __future__ import annotations

import os
from pathlib import Path
from typing import Any


def pytest_configure(config: Any) -> None:
    """Pin pytest's basetemp to a project-local, gitignored directory.

    The default basetemp lives under the OS temp folder
    (``%LOCALAPPDATA%\\Temp\\pytest-of-<user>`` on Windows). On some Windows
    machines that directory accumulates stale, ACL-locked subfolders, which
    makes ``tmp_path_factory`` raise ``PermissionError`` when it scans for the
    next ``pytest-N`` folder.

    To keep the test suite reproducible we pin basetemp to ``.pytest-tmp``
    inside the repository. A unique per-session subdirectory (keyed by PID) is
    used so that the directory never pre-exists — pytest creates it fresh and
    therefore never invokes ``shutil.rmtree`` to clean a stale basetemp (some
    sandboxed environments intercept ``shutil.rmtree`` and fail).

    Only the parent ``.pytest-tmp`` directory is pre-created here; the session
    subdirectory is left for pytest's ``tmp_path_factory`` to create. The
    ``.pytest-tmp`` directory is listed in ``.gitignore``.
    """
    project_root = Path(__file__).resolve().parent
    parent = project_root / ".pytest-tmp"
    parent.mkdir(exist_ok=True)
    basetemp = parent / f"session-{os.getpid()}"
    if config.option.basetemp is None:
        config.option.basetemp = str(basetemp)
