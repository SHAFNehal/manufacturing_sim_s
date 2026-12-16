"""Shared branding for self-contained HTML exports."""
from base64 import b64encode
from functools import cache
from importlib.resources import files


@cache
def logo_html() -> str:
    """Embed the packaged logo so a single HTML file works offline."""
    image = files(__package__).joinpath("library_logo.png").read_bytes()
    encoded = b64encode(image).decode("ascii")
    return (
        '<img class="logo" alt="Manufacturing Simulator (Small)" '
        f'width="120" height="80" src="data:image/png;base64,{encoded}">'
    )
