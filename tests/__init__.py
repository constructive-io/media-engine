"""The engine's tests.

A machine that uses the engine has settings of its own: which adapter fills
a slot, which model, where a server is. The tests are about the engine as it
comes, so those are put aside here, before any test is loaded. A test that
wants one sets it.
"""

import atexit as _atexit
import os
import shutil as _shutil
import tempfile as _tempfile

#: The settings a machine makes its own choices with: one variable a slot.
CHOICES = ("ADAPTER", "MODEL", "URL", "KEY", "EXTRA")

for _name in [name for name in os.environ
              if name.startswith(tuple(f"CONSTRUCTIVE_MEDIA_{choice}_" for choice in CHOICES))]:
    del os.environ[_name]

# A hearing is kept in the engine's database (`transcription.hearings`); the tests keep none there, and a test
# of keeping gives a store of its own.
os.environ["CONSTRUCTIVE_MEDIA_HEARINGS"] = "off"

# Every temporary folder the engine makes goes in a scratch folder of the tests' own (`scratch`), so what a command
# sweeps on its way in is only ever what the tests left, and the cap and keep settings of the machine are put aside.
for _name in ("CONSTRUCTIVE_MEDIA_SCRATCH_KEEP", "CONSTRUCTIVE_MEDIA_WORK_CAP_GB", "CONSTRUCTIVE_MEDIA_SPACE",
              "CONSTRUCTIVE_MEDIA_AGENT"):
    os.environ.pop(_name, None)
for _name in [name for name in os.environ if name.startswith("CONSTRUCTIVE_MEDIA_WORK_CAP_")]:
    del os.environ[_name]
_SCRATCH = _tempfile.mkdtemp(prefix="constructive-media-tests-")
os.environ["CONSTRUCTIVE_MEDIA_SCRATCH_DIR"] = _SCRATCH
_atexit.register(_shutil.rmtree, _SCRATCH, True)

# What the engine keeps in its home (notes it could not put beside a file, a short's notes made again over) goes in
# a home of the tests' own, never the machine's.
# A process a test starts with a home of its own (and the tests' marker) keeps it.
if not os.environ.get("CONSTRUCTIVE_MEDIA_TESTS_HOME"):
    _HOME = _tempfile.mkdtemp(prefix="constructive-media-home-")
    os.environ["CONSTRUCTIVE_MEDIA_HOME"] = os.environ["CONSTRUCTIVE_MEDIA_TESTS_HOME"] = _HOME
    os.environ.pop("CONSTRUCTIVE_MEDIA_PERSON", None)
    _atexit.register(_shutil.rmtree, _HOME, True)
