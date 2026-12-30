# Сборка для разработчика

Обычному пользователю достаточно EXE. Инструкция по запуску находится в START-WINDOWS.md. Не добавляйте в архивы ключи пользователей, базы данных, рабочие каталоги сборки и ключи подписи.

## Windows x64

Для выпуска использованы Go 1.26.12, go-winres 0.3.3, CPython 3.14.11 embeddable amd64 и cloudflared 2026.12.2 amd64. Пример для отдельной Linux-среды с Python 3, pip, Go и unzip. Команды запускаются из корня проекта. Используйте пустую папку сборки.

```bash
set -eu
BUILD=$(mktemp -d)
R="$BUILD/runtime"
mkdir -p "$R"
curl -fLSs 'https://www.python.org/ftp/python/3.14.11/python-3.14.11-embed-amd64.zip' -o "$BUILD/python.zip"
echo "52b9775fe08eb7344068fb2ea161482cd78fdccbbe921603271cd60aaaec5964  $BUILD/python.zip" | sha256sum -c -
unzip -q "$BUILD/python.zip" -d "$R"
printf 'python314.zip\n.\nsite\nimport site\n' > "$R/python314._pth"
python3 -m pip install --target "$R/site" --no-compile --only-binary=:all: --platform win_amd64 --python-version 3.14 --implementation cp --abi cp314 -r windows/requirements-windows.txt
curl -fLSs 'https://github.com/cloudflare/cloudflared/releases/download/2026.12.2/cloudflared-windows-amd64.exe' -o "$R/cloudflared.exe"
echo "6957105acaf646bd45a85f651057bde93738a7124dc41d6324f8abfe530a7264  $R/cloudflared.exe" | sha256sum -c -
curl -fLSs https://raw.githubusercontent.com/cloudflare/cloudflared/2026.12.2/LICENSE -o "$R/LICENSE-cloudflared.txt"
cp "$(go env GOROOT)/LICENSE" "$R/LICENSE-go.txt"
go install github.com/tc-hib/go-winres@v0.3.3
export PATH="$(go env GOPATH)/bin:$PATH"
python3 windows/package.py "$R" "$BUILD/work" "$BUILD/Snabzhenets.exe"
```

Встроенный Python использует SQLite. В составе EXE нет базы, содержимого .env или внешних тестовых данных. Рабочие файлы устанавливаются при запуске в профиль пользователя. Обновления выпускаются новым EXE. Данные не перезаписываются.

## Android

Для APK нужны JDK 21, Android SDK Platform 35, Build Tools 35 и Python 3. Установите TOOLS как абсолютный путь к build-tools/35.0.0, PLATFORM как путь к platforms/android-35/android.jar, KEYSTORE как путь к защищённому хранилищу подписи, PASS в окружении сборки, OUT как путь к выходному APK. Выполните bash android/build.sh. Для обновлений поверх существующего APK требуется тот же ключ подписи и увеличение versionCode. Без ключа потребуется переустановка. Данные остаются на ноутбуке, для новой установки телефона потребуется новое приглашение.
