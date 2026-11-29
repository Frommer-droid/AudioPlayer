# Build — AudioPlayer

## Требования

- Windows 10/11 x64
- Python 3.12+
- Git
- Visual Studio Build Tools с C++ (для `AudioPlayerShell-*.dll`)
- Inno Setup 6 (если нужен installer)

## Окружение

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements-build.txt
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Зафиксированные версии:

- Python: 3.12+
- PyInstaller: 6.22.3
- PySide6: 6.12.0
- mutagen: 1.48.1
- numpy: 2.5.4
- av: 19.0.2

## Сборка

```powershell
.\Build_Tools\build.ps1
```

Скрипт:

- снимает snapshot пользовательских данных;
- убирает старую сборку в `$env:TEMP\AudioPlayer\release-<version>\old-payload`;
- собирает чистую `AudioPlayer\`;
- выполняет `Build_Tools\post_build.py`;
- восстанавливает настройки и кэш.

Результат:

```text
D:\dev\AudioPlayer\AudioPlayer\AudioPlayer.exe
D:\dev\AudioPlayer\AudioPlayer\VERSION
```

## Проверка

```powershell
Get-Content .\AudioPlayer\VERSION
Test-Path .\AudioPlayer\AudioPlayer.exe
.\.venv\Scripts\python.exe .\Build_Tools\verify_build.py $env:TEMP\AudioPlayer\release-<version>
```

## Installer

```powershell
& "D:\dev\tools\Inno Setup 6\ISCC.exe" "Build_Tools\AudioPlayer.iss"
```

`AudioPlayer.iss` исключает `settings.json`, `*.log`, `*.tmp`, `*.bak`,
`.cache\*` и `AudioPlayer-WindowsAudio.cmd`.

## Известные ограничения

- Для сборки shell helper нужны MSVC Build Tools.
- Без Visual Studio Build Tools `build_shell_helper.ps1` не соберёт DLL.
- Личные настройки и кэш не входят в installer.
