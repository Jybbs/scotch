"""
Reads the project addresses an installed distribution declares.
"""

from importlib.metadata import PackageMetadata


def addresses(package: PackageMetadata) -> dict[str, str]:
    """
    Reads the `Project-URL` entries of an installed package's metadata, each
    naming an address behind a label and a comma.

    Returns:
        Each address keyed by its label.
    """
    return dict(entry.split(", ", 1) for entry in package.get_all("Project-URL"))
