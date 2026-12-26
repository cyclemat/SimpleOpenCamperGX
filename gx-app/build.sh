#!/bin/sh
# Baut SimpleOpenCamper.gx-app (GX-App fuer Venus OS ab v3.90-beta21 mit GX Apps). Laeuft unter Linux/WSL.
# Braucht: python3, zip, sha256sum, die Qt-Werkzeuge rcc, lupdate, lrelease (Ubuntu: qt6-base-dev-tools,
# qt6-tools-dev-tools, qt6-l10n-tools; ggf. PATH um /usr/lib/qt6/libexec und /usr/lib/qt6/bin ergaenzen) und
# den tools/-Ordner von gui-v2 (GUIV2=Pfad zu einem Klon von github.com/victronenergy/gui-v2).
# Packen wie im Foliensatz "GX Apps preview" (Folie 11): gx-app.json + <AppId>.zip (Ordner gui-v2/) + SHA256SUMS.
set -e
cd "$(dirname "$0")"
: "${GUIV2:?GUIV2=<Pfad zu gui-v2> setzen}"
export PATH="$PATH:/usr/lib/qt6/libexec:/usr/lib/qt6/bin"
APP=SimpleOpenCamper
PLUGIN=Camper

rm -rf out
mkdir -p out/gui-v2
(
  cd "$APP.$PLUGIN"
  python3 "$GUIV2/tools/gui-v2-plugin-compiler.py" \
    --appid "$APP" --pluginname "$PLUGIN" --plugintitle "Simple Open Camper" \
    --navigation Camper_Page.qml icon_camper.svg soc_camper_title BeforeNotifications
)
mv "$APP.$PLUGIN/$APP.$PLUGIN.json" out/gui-v2/
cp gx-app.json out/
cd out
zip -q -r -D "$APP.zip" gui-v2
sha256sum gx-app.json "$APP.zip" > SHA256SUMS
zip -q "$APP.gx-app" gx-app.json "$APP.zip" SHA256SUMS
echo "fertig: $(pwd)/$APP.gx-app"
