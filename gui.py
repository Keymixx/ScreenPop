"""Root launcher for the ScreenPop desktop client."""

import sys

# Workaround for Python 3.15 (PEP 810) + PySide6/shiboken6 lazy imports
if hasattr(sys, "set_lazy_imports_filter"):
    sys.set_lazy_imports_filter(lambda *args: False)

from screenpop.gui import main

if __name__ == "__main__":
    main()
