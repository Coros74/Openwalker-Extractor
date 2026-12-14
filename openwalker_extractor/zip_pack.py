"""Package the existing local extraction tree without changing its layout."""
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile


def extract_zip(output: Path, extract_folder):
    if output.suffix.lower() != ".zip":
        raise ValueError("ZIP output must end in .zip.")
    if output.exists() or output.is_symlink():
        raise FileExistsError(f"Output already exists: {output}")
    if not output.parent.is_dir():
        raise ValueError("Select an existing destination folder.")
    with TemporaryDirectory(prefix="openwalker-extract-") as scratch:
        folder = Path(scratch) / "pack"
        result = extract_folder(folder)
        # Exclusive create prevents a concurrent extraction from overwriting
        # an existing pack, including on removable filesystems without links.
        stream = output.open("xb")
        try:
            with stream, ZipFile(stream, "w", compression=ZIP_DEFLATED, allowZip64=False) as archive:
                for file in sorted(folder.rglob("*")):
                    if file.is_file():
                        archive.write(file, file.relative_to(folder).as_posix())
        except BaseException:
            output.unlink(missing_ok=True)
            raise
    return result
