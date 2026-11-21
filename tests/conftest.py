import glob
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "jobs"))
sys.path.insert(0, str(ROOT))          # for `import api.main`

# Use the project-local JDK if JAVA_HOME isn't set (see README "Local setup").
if not os.environ.get("JAVA_HOME"):
    jdks = sorted(glob.glob(str(ROOT / ".tools" / "jdk-17*" / "Contents" / "Home")))
    if jdks:
        os.environ["JAVA_HOME"] = jdks[-1]
os.environ.setdefault("PYSPARK_PYTHON", sys.executable)


@pytest.fixture(scope="session")
def spark():
    import tlc_common as tc
    s = tc.get_spark("tlc-tests", "local[2]")
    s.conf.set("spark.sql.shuffle.partitions", "2")
    s.sparkContext.setLogLevel("ERROR")
    yield s
    s.stop()
