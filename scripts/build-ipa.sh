#!/usr/bin/env bash
# 在 macOS 上本地构建（等价于 CI 流程）
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
WORKDIR="${WORKDIR:-$ROOT/src/dart_simple_live}"
PATCH_URL="${PATCH_URL:-https://paste.c-net.org/SuedePledged}"
PATCH_SHA256="${PATCH_SHA256:-cdce612c6211eb98b29d0d211f79338a4817e5d77e4c8951507cb80baf34cb00}"

mkdir -p "$ROOT/dist"
curl -fsSL "$PATCH_URL" -o "$ROOT/dist/cast.patch"
echo "$PATCH_SHA256  $ROOT/dist/cast.patch" | shasum -a 256 -c -

if [ ! -d "$WORKDIR/.git" ]; then
  git clone --depth 1 https://github.com/xiaoyaocz/dart_simple_live.git "$WORKDIR"
fi
cd "$WORKDIR"
if git apply --check "$ROOT/dist/cast.patch" 2>/dev/null; then
  git apply "$ROOT/dist/cast.patch"
elif git apply --reverse --check "$ROOT/dist/cast.patch" 2>/dev/null; then
  echo ">> 补丁已应用过"
else
  echo "!! 补丁无法应用" >&2; exit 1
fi

cd "$WORKDIR/simple_live_app"
flutter pub get
flutter analyze --no-pub || true
flutter build ios --release --no-codesign

mkdir -p "$ROOT/dist/Payload"
rm -rf "$ROOT/dist/Payload/Runner.app"
cp -R build/ios/iphoneos/Runner.app "$ROOT/dist/Payload/Runner.app"
rm -rf "$ROOT/dist/Payload/Runner.app/_CodeSignature"
cd "$ROOT/dist" && zip -qry SimpleLive-Cast.ipa Payload
ls -lh "$ROOT/dist/SimpleLive-Cast.ipa"
