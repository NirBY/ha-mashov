"""Cross-platform pytest launcher for the Mashov test suite.

On Windows, pytest-homeassistant-custom-component cannot start as-is, so this
wrapper patches the environment before handing all CLI arguments to pytest.
"""

import os
import sys
from unittest.mock import MagicMock

plugins = []

# The pytest-homeassistant-custom-component imports homeassistant.runner
# which requires Unix-only libraries. We mock them before pytest is started.
if os.name == "nt":
    sys.modules["fcntl"] = MagicMock()
    sys.modules["resource"] = MagicMock()

    # Imported only after the stubs above so nothing sees the real (missing) modules.

    import asyncio

    def _loopback_only(*args, **kwargs):
        """Replacement for ``pytest_socket.disable_socket`` that allows loopback only."""
        import pytest_socket

        # Windows event-loop wakeups use TCP socket pairs. Keep external
        # connections blocked instead of disabling pytest-socket entirely.
        pytest_socket.socket_allow_hosts(["127.0.0.1", "::1"])

    # The default Proactor loop is incompatible with some HA test fixtures;
    # the selector loop matches the Unix behaviour the plugin expects.

    # The HA plugin installs its own policy and replaces the setter on import.
    # Keep the original setter and apply our policy after plugin discovery.
    _set_policy = asyncio.set_event_loop_policy

    class _WindowsLoop:
        def pytest_configure(self):
            import pytest_socket

            pytest_socket.disable_socket = _loopback_only
            _set_policy(asyncio.WindowsSelectorEventLoopPolicy())

    plugins.append(_WindowsLoop())

import pytest

# Forward all command-line arguments to pytest unchanged.
if __name__ == "__main__":
    sys.exit(pytest.main(sys.argv[1:], plugins=plugins))
