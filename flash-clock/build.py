"""Build the self-contained, locally signed Alfred package on macOS."""
import plistlib
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parent
SRC = ROOT / "workflow"
PACKAGE = ROOT / "flash-clock.alfredworkflow"


def run(*args):
    subprocess.run(args, check=True)


def build(work):
    info = plistlib.loads((SRC / "info.plist").read_bytes())
    assert info["readme"] == (SRC / "README.md").read_text()
    contents = work / "Flash Clock.app/Contents"
    bin_dir = contents / "MacOS"
    bin_dir.mkdir(parents=True)
    (contents / "Info.plist").write_bytes(plistlib.dumps(dict(
        CFBundleExecutable="FlashClock", CFBundleIdentifier=info["bundleid"] + ".panel",
        CFBundleName="Flash Clock", CFBundlePackageType="APPL", CFBundleVersion="1",
        CFBundleShortVersionString=info["version"], LSMinimumSystemVersion="14.0",
        LSUIElement=True, NSHighResolutionCapable=True,
    )))
    binaries = []
    for arch in ("arm64", "x86_64"):
        binary = work / arch
        run("swiftc", "-swift-version", "5", "-O", "-whole-module-optimization",
            "-target", arch + "-apple-macos14.0", *sorted(SRC.glob("*.swift")), "-o", binary)
        binaries.append(binary)
    run("lipo", "-create", *binaries, "-output", bin_dir / "FlashClock")
    run("codesign", "--force", "--sign", "-", "--timestamp=none", contents.parent)
    run("codesign", "--verify", "--strict", contents.parent)
    with ZipFile(work / PACKAGE.name, "w", compression=ZIP_DEFLATED, compresslevel=9) as archive:
        for name in ("README.md", "info.plist", "icon.png"):
            archive.write(SRC / name, name)
        for path in sorted(contents.rglob("*")):
            if path.is_file():
                archive.write(path, path.relative_to(work))
    (work / PACKAGE.name).replace(PACKAGE)


if __name__ == "__main__":
    with TemporaryDirectory(dir=ROOT) as temp:
        build(Path(temp))
    print(PACKAGE)
