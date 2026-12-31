"""Importers and exporters for GraphMatrix.

``import_file`` dispatches on file extension. Register new handlers with
``register_importer`` to extend without touching this module.
"""

from .importer import (
    ImportError_,
    export_delimited,
    import_file,
    import_sheet,
    register_importer,
    supported_extensions,
)
from .origin_io import (
    ORIGIN_EXTENSIONS,
    OriginImport,
    OriginReadError,
    import_origin_into,
    origin_import_commands,
    read_origin,
    write_origin,
)

__all__ = [
    "ORIGIN_EXTENSIONS",
    "ImportError_",
    "OriginImport",
    "OriginReadError",
    "export_delimited",
    "import_file",
    "import_origin_into",
    "import_sheet",
    "origin_import_commands",
    "read_origin",
    "register_importer",
    "supported_extensions",
    "write_origin",
]
