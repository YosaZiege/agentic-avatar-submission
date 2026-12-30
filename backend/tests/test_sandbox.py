"""Real sandbox checks - skipped when Docker or the image is unavailable."""

import pytest

from app.tools.sandbox import DockerSandbox

IMAGE = "mentor-sandbox:latest"


def _sandbox(timeout: int = 5) -> DockerSandbox:
    return DockerSandbox(IMAGE, timeout)


@pytest.mark.skipif(
    not _sandbox().image_exists(), reason="sandbox image not built or docker unavailable"
)
async def test_infinite_loop_times_out_gracefully():
    """An infinite loop must come back as a non-ok result, not hang the server."""
    result = await _sandbox(timeout=5).run_tests(
        "def spin():\n    while True:\n        pass\n",
        "from main import spin\n\ndef test_spin():\n    spin()\n",
    )
    assert not result.ok
    assert result.timed_out or result.error is not None or result.failed or result.errors
