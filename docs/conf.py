"""Sphinx configuration for the GraphMatrix documentation site."""

from __future__ import annotations

import sys
from pathlib import Path

DOCS_DIR = Path(__file__).resolve().parent
REPO_ROOT = DOCS_DIR.parent
sys.path.insert(0, str(REPO_ROOT / "src"))

from graphmatrix import __version__  # noqa: E402

project = "GraphMatrix"
author = "GraphMatrix"
version = __version__
release = __version__
copyright = "MIT"

extensions = [
    "myst_parser",
    "sphinx_design",
    "sphinx_gallery.gen_gallery",
]

source_suffix = {
    ".md": "markdown",
    ".rst": "restructuredtext",
}
root_doc = "index"
exclude_patterns = [
    "_build",
    "README.md",
    "gallery/GALLERY_HEADER.md",
]
nitpicky = False

myst_enable_extensions = [
    "attrs_inline",
    "colon_fence",
    "deflist",
    "fieldlist",
    "substitution",
]
myst_heading_anchors = 4

sphinx_gallery_conf = {
    "examples_dirs": ["gallery"],
    "gallery_dirs": ["auto_examples"],
    "filename_pattern": r"plot_.*\.py$",
    "within_subsection_order": "FileNameSortKey",
    "plot_gallery": True,
    "download_all_examples": True,
    "remove_config_comments": True,
    "show_memory": False,
    "thumbnail_size": (480, 320),
    "backreferences_dir": None,
}

html_theme = "pydata_sphinx_theme"
html_title = "GraphMatrix Documentation"
html_static_path = ["_static"]
html_css_files = ["custom.css"]
html_show_sourcelink = False

html_theme_options = {
    "github_url": "https://github.com/hitaishi2222/GraphMatrix",
    "use_edit_page_button": True,
    "show_toc_level": 2,
    "navigation_with_keys": True,
    "header_links_before_dropdown": 5,
}

html_context = {
    "github_user": "hitaishi2222",
    "github_repo": "GraphMatrix",
    "github_version": "main",
    "doc_path": "docs",
}

html_favicon = str(REPO_ROOT / "assets" / "banner.svg")
