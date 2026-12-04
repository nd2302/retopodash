"""Build the release files into dist/:

    retopodash-<version>.zip         the Blender extension (Install from Disk, or upload to
                                     extensions.blender.org)
    retopodash-skill.zip             the Claude skill (Customize > Skills > Upload a skill)

Usage:  python scripts/build.py [--blender /path/to/blender]

With --blender (4.2 or newer) the extension is built and validated by Blender's own
``extension build`` command, which is what the Extensions platform expects. Without it the
zip is written directly, with the same layout.
"""
import argparse
import os
import re
import shutil
import subprocess
import sys
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ADDON = os.path.join(ROOT, "retopodash")
SKILL = os.path.join(ROOT, "skill", "retopodash")
DIST = os.path.join(ROOT, "dist")
SKIP_DIRS = {"__pycache__", ".git"}


def manifest_version():
    text = open(os.path.join(ADDON, "blender_manifest.toml"), encoding="utf-8").read()
    return re.search(r'^version\s*=\s*"([^"]+)"', text, re.M).group(1)


def check_versions(version):
    init = open(os.path.join(ADDON, "__init__.py"), encoding="utf-8").read()
    m = re.search(r'"version":\s*\((\d+),\s*(\d+),\s*(\d+)\)', init)
    if m and ".".join(m.groups()) != version:
        sys.exit("bl_info version %s does not match the manifest's %s"
                 % (".".join(m.groups()), version))


def sync_skill_references():
    subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "gen_api_docs.py")], check=True)
    ref = os.path.join(SKILL, "references")
    os.makedirs(ref, exist_ok=True)
    for name in ("api.md", "troubleshooting.md"):
        shutil.copyfile(os.path.join(ROOT, "docs", name), os.path.join(ref, name))


def zip_dir(src, dest, prefix=""):
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as zf:
        for dirpath, dirnames, filenames in os.walk(src):
            dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
            for f in sorted(filenames):
                if f.endswith((".pyc", ".zip")):
                    continue
                full = os.path.join(dirpath, f)
                arc = os.path.join(prefix, os.path.relpath(full, src))
                zf.write(full, arc)


def build_extension(version, blender):
    out = os.path.join(DIST, "retopodash-%s.zip" % version)
    if os.path.exists(out):
        os.remove(out)
    if blender:
        subprocess.run([blender, "--command", "extension", "build", "--source-dir", ADDON,
                        "--output-dir", DIST], check=True)
        subprocess.run([blender, "--command", "extension", "validate", out], check=True)
    else:
        zip_dir(ADDON, out)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--blender", help="Blender 4.2+ executable, to build and validate with it")
    args = ap.parse_args()
    version = manifest_version()
    check_versions(version)
    os.makedirs(DIST, exist_ok=True)
    sync_skill_references()
    ext = build_extension(version, args.blender)
    skill = os.path.join(DIST, "retopodash-skill.zip")
    zip_dir(SKILL, skill, prefix="retopodash")
    for path in (ext, skill):
        print("built %s (%d KB)" % (os.path.relpath(path, ROOT), os.path.getsize(path) // 1024))


if __name__ == "__main__":
    main()
