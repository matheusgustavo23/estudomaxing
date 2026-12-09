#!/bin/bash
# Gera dist/Estudomaxing-<versão>-x86_64.AppImage a partir do código deste repositório.
set -euo pipefail
cd "$(dirname "$0")/.."

VERSION="$(sed -n "s/^__version__ = '\(.*\)'/\1/p" estudomaxing.py)"
OUT="dist/Estudomaxing-${VERSION}-x86_64.AppImage"
APPDIR="build/Estudomaxing.AppDir"
TOOL="build/appimagetool"

rm -rf "$APPDIR"; mkdir -p "$APPDIR/usr/share/estudomaxing" dist build
cp estudomaxing.py icon.png dirt.png "$APPDIR/usr/share/estudomaxing/"
cp -r fonts "$APPDIR/usr/share/estudomaxing/"
cp packaging/AppRun "$APPDIR/AppRun"; chmod +x "$APPDIR/AppRun"
cp packaging/estudomaxing.desktop "$APPDIR/estudomaxing.desktop"
cp icon.png "$APPDIR/estudomaxing.png"; cp icon.png "$APPDIR/.DirIcon"
cp LICENSE "$APPDIR/usr/share/estudomaxing/LICENSE"

if [ ! -x "$TOOL" ]; then
    curl -fsSL -o "$TOOL" https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-x86_64.AppImage
    chmod +x "$TOOL"
fi
# sem FUSE no sistema, o appimagetool roda extraindo a si mesmo
if [ -e /dev/fuse ] && command -v fusermount >/dev/null 2>&1; then RUN=("$TOOL"); else RUN=("$TOOL" --appimage-extract-and-run); fi
ARCH=x86_64 "${RUN[@]}" "$APPDIR" "$OUT"
( cd dist && sha256sum "$(basename "$OUT")" > "$(basename "$OUT").sha256" )
echo "pronto: $OUT"
