#!/bin/zsh
# 文件名：build_macos_dmg.sh
# 所属软件：飞书 AI回复 灵动岛 V0.1.0
# 说明：生成包含完整运行时的 macOS 安装镜像。
set -euo pipefail

root_dir="${0:A:h}"
version="$(<"$root_dir/VERSION")"
architecture="$(uname -m)"
output_dir="${1:-$root_dir/dist}"
mkdir -p "$output_dir"
output_dir="${output_dir:A}"
dmg_name="Feishu-AI-Reply-Island-$version-macOS-$architecture"
build_dir="$(mktemp -d "${TMPDIR:-/tmp}/feishu-island-dmg.XXXXXX")"
trap 'rm -rf "$build_dir"' EXIT

app_path="$build_dir/image/FeishuKnowledgeOverlay.app"
backend_path="$app_path/Contents/Resources/backend"
signing_identity="${FKA_CODESIGN_IDENTITY:-}"
signing_options=()
if [[ -n "$signing_identity" ]]; then
  signing_options=(--codesign-identity "$signing_identity")
fi

cd "$root_dir"
./build_macos_app.sh "$app_path"
uv venv --managed-python --python 3.12.11 "$build_dir/venv"
build_python="$build_dir/venv/bin/python"
uv pip install --python "$build_python" pyinstaller==6.17.0 certifi==2026.7.22
certificates="$build_dir/certificates"
mkdir -p "$certificates"
"$build_python" - "$certificates" <<'PYTHON'
from importlib.metadata import distribution
from pathlib import Path
from shutil import copyfile
import sys
import sysconfig

import certifi

destination = Path(sys.argv[1])
copyfile(certifi.where(), destination / "cacert.pem")
stdlib = Path(sysconfig.get_path("stdlib"))
python_license = next(
    path for path in (stdlib / "LICENSE.txt", Path(sys.base_prefix) / "LICENSE") if path.is_file()
)
copyfile(python_license, destination / "Python-LICENSE.txt")
for name in ("pyinstaller", "certifi"):
    package = distribution(name)
    license_file = next(path for path in package.files if "/licenses/" in str(path))
    copyfile(package.locate_file(license_file), destination / f"{name}-LICENSE.txt")
PYTHON
"$build_python" -m PyInstaller \
  --noconfirm --clean --log-level WARN --onedir \
  --name FeishuKnowledgeBackend \
  --distpath "$build_dir/dist" \
  --workpath "$build_dir/work" \
  --specpath "$build_dir" \
  --add-data "${certificates}:certificates" \
  --add-data "$root_dir/ui/overlay.html:ui" \
  --add-data "$root_dir/docs/design/desktop-console.html:docs/design" \
  "${signing_options[@]}" \
  server.py

mkdir -p "${backend_path:h}"
ditto "$build_dir/dist/FeishuKnowledgeBackend" "$backend_path"
ln -s /Applications "$build_dir/image/Applications"
if [[ -n "$signing_identity" ]]; then
  codesign --force --options runtime --timestamp --sign "$signing_identity" "$app_path"
  codesign --verify --deep --strict "$app_path"
fi

hdiutil create -quiet -fs HFS+ -format UDZO -volname "Feishu AI Reply Island $version" \
  -srcfolder "$build_dir/image" "$build_dir/$dmg_name.dmg"
if [[ -n "$signing_identity" ]]; then
  codesign --timestamp --sign "$signing_identity" "$build_dir/$dmg_name.dmg"
fi
hdiutil verify -quiet "$build_dir/$dmg_name.dmg"
mv "$build_dir/$dmg_name.dmg" "$output_dir/$dmg_name.dmg"
printf 'event=dmg_built path=%s\n' "$output_dir/$dmg_name.dmg"
