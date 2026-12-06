#!/usr/bin/env bash
# Sprawdzarka MiloSMP — pobranie i uruchomienie jedną komendą (Linux i macOS):
#
#   curl -fsSL https://raw.githubusercontent.com/milosz7-dev/milosmp-sprawdzarka/main/uruchom.sh | bash
#
# Skrypt pobiera 3 pliki do nowego katalogu tymczasowego i uruchamia program.
# Niczego nie instaluje. Program tylko czyta dane i nic nie wysyła przez sieć.
set -euo pipefail

REPO="https://raw.githubusercontent.com/milosz7-dev/milosmp-sprawdzarka/main"
DIR="$(mktemp -d "${TMPDIR:-/tmp}/sprawdzarka.XXXXXX")"

echo "== Sprawdzarka MiloSMP =="
echo "Pobieram do: $DIR"
for f in sprawdzarka.py sygnatury.txt logo.png; do
  curl -fsSL "$REPO/$f" -o "$DIR/$f"
done

PY=""
for c in python3 python; do
  if command -v "$c" >/dev/null 2>&1 && "$c" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 8) else 1)' 2>/dev/null; then
    PY="$c"; break
  fi
done
if [ -z "$PY" ]; then
  echo "Brak Pythona 3.8+."
  if [ "$(uname)" = "Darwin" ]; then
    echo "macOS: wpisz  xcode-select --install  albo zainstaluj Pythona z https://www.python.org/downloads/ i uruchom komendę ponownie."
  else
    echo "Linux: zainstaluj pakiet python3 (np. sudo apt install python3 python3-tk) i uruchom komendę ponownie."
  fi
  exit 1
fi

if command -v sha256sum >/dev/null 2>&1; then
  SUMA="$(sha256sum "$DIR/sprawdzarka.py" | cut -c1-16)"
else
  SUMA="$(shasum -a 256 "$DIR/sprawdzarka.py" | cut -c1-16)"
fi
echo "Suma programu: $SUMA (ta sama pojawi się w raporcie)"

# Linux: odczyt pamięci gry zwykle wymaga sudo (kernel.yama.ptrace_scope).
# Hasło trafia tylko do systemowego sudo; program poprosi o nie raz, na sam skan pamięci.
if [ "$(uname)" = "Linux" ] && [ "$(id -u)" != "0" ] && command -v sudo >/dev/null 2>&1; then
  SCOPE="$(cat /proc/sys/kernel/yama/ptrace_scope 2>/dev/null || echo 0)"
  if [ "$SCOPE" != "0" ]; then
    echo
    echo "Skan pamięci gry wymaga uprawnień administratora (sudo)."
    echo "Podaj hasło, żeby go włączyć, albo naciśnij Ctrl+C przy pytaniu o hasło, żeby pominąć."
    sudo -v </dev/tty || echo "Pominięto — pozycja „Pamięć gry” pokaże BRAK DANYCH."
  fi
fi

export TK_SILENCE_DEPRECATION=1
cd "$DIR"
if [ -e /dev/tty ]; then
  exec "$PY" sprawdzarka.py "$@" </dev/tty
else
  exec "$PY" sprawdzarka.py "$@"
fi
