import os
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
# Tests must never touch the real data folder (LOCALAPPDATA on Windows, XDG state on Linux).
os.environ["DOCKISLAND_DATA_DIR"] = tempfile.mkdtemp(prefix="dockisland-tests-")
