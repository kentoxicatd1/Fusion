import faulthandler
import sys
from pathlib import Path

import pytest

from fusion.core.runtime import configure_native_libraries
from scripts.generate_fixtures import generate

configure_native_libraries()


def pytest_sessionstart() -> None:
    if sys.platform == "win32":
        # The MinGW runtime raises handled SEH exceptions that CPython's Windows
        # diagnostic handler can misreport or fault while printing. Genuine crashes
        # still make the test process exit unsuccessfully.
        faulthandler.disable()


@pytest.fixture(scope="session")
def media_fixtures(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return generate(tmp_path_factory.mktemp("fusion-media"))
