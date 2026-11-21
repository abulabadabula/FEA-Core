"""FEA backend. Importing performs no I/O and enforces the native-only policy."""

from fea_backend.native_policy import install

install()

__version__ = "0.1.0"
