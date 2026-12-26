"""Check the installed code used by the offline lunar projector."""
from importlib import metadata, util
from pathlib import Path
import sys
from zipfile import ZipFile

# Distribution names and their import roots differ for PyERFA.
_IMPORT_NAMES = {"pyerfa": "erfa"}


def verify_dependencies(expected, wheels):
    """Compare installed package payloads to the already hash-verified wheels."""
    if sys.pycache_prefix is not None:
        raise ValueError("external astronomy bytecode cache is unsupported")
    checked = set()
    for filename, wheel in wheels.items():
        distribution_name, version, *_ = filename.split("-")
        if expected.get(distribution_name) != version or distribution_name in checked:
            raise ValueError("wheel does not match executing dependency lock")
        checked.add(distribution_name)
        distribution = metadata.distribution(distribution_name)
        if distribution.version != version:
            raise ValueError("installed astronomy dependency version mismatch")
        package = _IMPORT_NAMES.get(distribution_name, distribution_name)
        with ZipFile(wheel) as archive:
            files = set()
            for entry in archive.infolist():
                name = entry.filename
                path = Path(name)
                if entry.is_dir():
                    continue
                if path.is_absolute() or ".." in path.parts or name in files:
                    raise ValueError("invalid wheel payload path")
                if path.parts[0].endswith(".dist-info"):
                    continue
                if path.parts[0].endswith(".data"):
                    if len(path.parts) > 2 and path.parts[1] in ("scripts", "headers", "data"):
                        continue
                    raise ValueError("unsupported installed wheel layout")
                installed = distribution.locate_file(name)
                if not installed.is_file() or installed.read_bytes() != archive.read(entry):
                    raise ValueError("installed astronomy dependency bytes mismatch")
                files.add(name)

        # Reject an import shadowing the verified distribution, including on
        # a path added before this check. A fresh process is required.
        if any(name == package or name.startswith(package + ".") for name in sys.modules):
            raise ValueError("astronomy dependencies must be verified before import")
        spec = util.find_spec(package)
        origin = Path(distribution.locate_file(f"{package}/__init__.py")).resolve()
        if (f"{package}/__init__.py" not in files or spec is None or not spec.origin
                or Path(spec.origin).resolve() != origin
                or [Path(path).resolve() for path in (spec.submodule_search_locations or ())]
                   != [origin.parent]):
            raise ValueError("astronomy import path differs from verified wheel")
        for path in origin.parent.rglob("*"):
            if path.is_file() and path.suffix in (".py", ".pyc", ".so", ".pyd"):
                # An import can read existing bytecode even with -B.
                name = str(path.relative_to(origin.parent.parent))
                if name not in files:
                    raise ValueError("unverified executable file in astronomy package")
    if not expected or checked != set(expected):
        raise ValueError("missing executing astronomy dependencies")
