"""Build the offline AçorOS manual from the project documentation."""

project = "AçorOS"
author = "AçorOS contributors"
language = "en"
extensions = ["myst_parser"]
source_suffix = {".rst": "restructuredtext", ".md": "markdown"}
exclude_patterns = ["_build", "_themes"]
html_theme_path = ["_themes"]
html_theme = "atlantic"
html_title = "AçorOS Manual"
html_short_title = html_title
html_static_path = ["../website/assets"]
html_favicon = "../website/assets/acoros.png"
html_use_index = False
html_show_sourcelink = False
html_show_sphinx = False
html_css_files = ["atlantic.css"]
html_js_files = [("atlantic.js", {"defer": "defer"})]
html_show_search_summary = False
html_permalinks_icon = "#"
pygments_style = "friendly"
