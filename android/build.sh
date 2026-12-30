#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
: "${TOOLS:?Android build-tools 35}" "${PLATFORM:?android.jar}" "${KEYSTORE:?Private signing key}" "${PASS:?Keystore password}"
dir=$(mktemp -d "$PWD/build-XXXXXXXX")
trap 'rm -rf "$dir"' EXIT
mkdir -p "$dir"/{classes,res/drawable-nodpi}
cp ../app/static/icon-192.png "$dir/res/drawable-nodpi/icon.png"
"$TOOLS/aapt2" compile --dir "$dir/res" -o "$dir/res.zip"
"$TOOLS/aapt2" link -I "$PLATFORM" --manifest AndroidManifest.xml -o "$dir/base.apk" "$dir/res.zip"
java -m jdk.compiler/com.sun.tools.javac.Main -source 8 -target 8 -encoding UTF-8 -cp "$PLATFORM" -d "$dir/classes" src/ru/snabzhenets/client/*.java
"$TOOLS/d8" --min-api 26 --lib "$PLATFORM" --output "$dir" "$dir"/classes/ru/snabzhenets/client/*.class
(cd "$dir"; python3 -c "import zipfile;zipfile.ZipFile('base.apk','a',zipfile.ZIP_DEFLATED).write('classes.dex')")
"$TOOLS/zipalign" -f 4 "$dir/base.apk" "$dir/align.apk"
"$TOOLS/apksigner" sign --ks "$KEYSTORE" --ks-pass env:PASS --out "$dir/client.apk" "$dir/align.apk"
"$TOOLS/apksigner" verify --verbose --print-certs "$dir/client.apk"
cp "$dir/client.apk" "${OUT:-Snabzhenets.apk}"
