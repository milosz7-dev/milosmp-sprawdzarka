# Sprawdzarka MiloSMP

Narzędzie do sprawdzania gracza („screenshare”) na serwerze **MiloSMP**, dla **Linuksa, macOS i Windows**.
Gracz uruchamia je sam w trakcie sprawdzania przez administrację. Program skanuje komputer
i pokazuje w okienku wszystkie sprawdzenia: po lewej lista, po prawej szczegóły, na górze podsumowanie.

- **Tylko odczyt.** Nic nie usuwa, nic nie zmienia, nic nie wysyła przez internet.
- Raport (TXT lub JSON) zapisuje się **tylko** po kliknięciu „Zapisz raport”.
- Wymaga tylko Pythona 3.8+ z biblioteką standardową (okienko: Tkinter). Na Windowsie bez Pythona
  komenda sama pobierze gotowy plik `.exe`.

## Uruchomienie — jedna komenda

### Linux i macOS (Terminal)

```bash
curl -fsSL https://raw.githubusercontent.com/milosz7-dev/milosmp-sprawdzarka/main/uruchom.sh | bash
```

Na Linuksie skrypt zapyta, czy włączyć skan pamięci gry, i wtedy poprosi o hasło **sudo**. Hasło jest
potrzebne tylko do odczytu pamięci gry (system blokuje to zwykłym programom, `kernel.yama.ptrace_scope`).
Okienko i reszta skanu działają jako zwykły użytkownik. Po odpowiedzi „n” pozycja „Pamięć gry” pokaże
BRAK DANYCH.

### Windows (PowerShell)

Najlepiej **PowerShell jako administrator** (Start → wpisz „PowerShell” → prawy klik → „Uruchom jako administrator”):

```powershell
irm https://raw.githubusercontent.com/milosz7-dev/milosmp-sprawdzarka/main/uruchom.ps1 | iex
```

Bez administratora też działa, tylko nie sprawdzi Prefetch (listy uruchamianych programów).
Jeśli nie ma Pythona, pobierze się `SprawdzarkaMiloSMP.exe`. Przy ostrzeżeniu SmartScreen:
„Więcej informacji” → „Uruchom mimo to”. Plik nie jest podpisany cyfrowo.

### Ręcznie

Pobierz `sprawdzarka.py`, `sygnatury.txt` i `logo.png` do jednego folderu i uruchom:

```bash
python3 sprawdzarka.py                                  # okienko
python3 sprawdzarka.py --bez-okna                       # wynik w terminalu
python3 sprawdzarka.py --bez-okna --raport raport.txt   # + zapis raportu (.txt albo .json)
```

Bez ekranu graficznego albo bez Tkintera program sam przełączy się na tryb tekstowy.
Brak Tkintera na Linuksie: `sudo apt install python3-tk`. Na macOS najlepiej Python z python.org
(systemowy `/usr/bin/python3` ma stare Tk 8.5, okienko może wyglądać źle; wtedy użyj `--bez-okna`).

## Co sprawdza

Każda pozycja ma status **OK** / **PODEJRZANE** / **BRAK DANYCH** i szczegóły. Znaleziska dzielą się na
**MOCNE** (np. mod z klasami Wurst) i **DO SPRAWDZENIA** (np. Freecam, Baritone, świeżo opróżniony kosz).

| # | Sprawdzenie | Linux | macOS | Windows |
|---|---|---|---|---|
| 1 | **Procesy Javy / Minecrafta**: argumenty (`-javaagent`, `-agentpath`, debuger `jdwp`, `-Xbootclasspath`), jary na liście klas, wstrzykiwane biblioteki (`LD_PRELOAD`, `DYLD_INSERT_LIBRARIES`, `JAVA_TOOL_OPTIONS`), pliki załadowane przez grę (także **usunięte z dysku po załadowaniu**), autoclickery i edytory pamięci | `/proc` | `ps`, `lsof` | CIM, lista DLL |
| 2 | **Pamięć gry** („doomsday strings”): 124 ciągi klienta **Doomsday** (te same, co do System Informera / Process Hackera), 10 ciągów z regexu bez rozróżniania wielkości liter i nazwy/pakiety znanych klientów. Kodowanie ANSI i Unicode, sterta Javy i wstrzyknięte biblioteki. Szuka na kilku rdzeniach naraz | `/proc/<pid>/mem` (sudo) | ✖ (SIP) | `ReadProcessMemory` |
| 3 | **`.minecraft` i launchery** (oficjalny, Prism, PolyMC, MultiMC, TLauncher, SKLauncher, Lunar, Feather, Badlion, LabyMod, CurseForge, Modrinth, ATLauncher, GDLauncher): nazwy modów, **zawartość jarów** (pakiety klas, `fabric.mod.json`, `mods.toml`, wbudowane jary), hashe SHA-256, wersje gry z nietypowym klientem, paczki zasobów X-Ray, wyłączone mody, świeżo usunięte mody (folder zmieniony później niż pliki) | ✔ | ✔ | ✔ |
| 4 | **Pobrane, Pulpit, Kosz, katalogi tymczasowe**: pliki cheatów, jary w środku, usunięte jary z datą usunięcia | Kosz `.trashinfo` | `~/.Trash`* | `$Recycle.Bin`, dziennik NTFS (USN, admin): usunięte/przemianowane `.jar`, `.exe`, `.pf` |
| 5 | **Historia i logi**: historia powłoki (bash/zsh/fish, PowerShell), ostatnio otwierane pliki, polecenia czyszczące ślady, logi gry i launcherów (lista modów przy starcie) | `recently-used.xbel` | ostatnie elementy*, baza kwarantanny (skąd pobrano pliki) | Recent, Prefetch, BAM (admin), CrashDumps, WER, `.oracle_jre_usage`, godziny wejść na serwery z `latest.log` |
| 6 | **Czas działania i czyszczenie śladów**: restart komputera/gry tuż przed sprawdzaniem, pusta historia, historia → `/dev/null`, opróżniony kosz, skasowane `latest.log`, pusty Prefetch/Recent | ✔ | ✔ | ✔ |

\* macOS: do Kosza i listy ostatnich elementów potrzebny jest „Pełny dostęp do dysku” dla Terminala
(Ustawienia systemowe → Prywatność i ochrona). Bez tego program pokaże BRAK DANYCH.

Raport zawiera **sumę kontrolną programu** i sygnatur. Komenda instalacyjna wypisuje tę samą sumę na
starcie, więc admin może sprawdzić, że gracz nie uruchomił przerobionej wersji.

## Sygnatury — `sygnatury.txt`

Zwykły plik tekstowy z sekcjami. Admin może go edytować bez znajomości Pythona:

- `[nazwy]`: charakterystyczne nazwy cheatów, szukane wszędzie (pliki, mody, procesy, historia).
- `[nazwy_kontekst]`: zwykłe słowa („future”, „impact”, „xray”), sprawdzane tylko przy jarach, modach,
  wersjach i paczkach zasobów, żeby nie łapać np. `pip install future`.
- `[nazwy_slabe]`: rzeczy często zakazane, ale nie zawsze cheaty (Baritone, Freecam). Wynik „do sprawdzenia”.
- `[pakiety]` / `[pakiety_slabe]`: ścieżki klas w jarach (`net/wurstclient/`). Łapie mody z **przemienioną nazwą**.
- `[ciagi_mocne]` / `[ciagi_slabe]`: ciągi szukane w pamięci gry.
- `[ciagi_doomsday]`: ciągi klienta Doomsday (dokładny zapis). `[ciagi_doomsday_ci]`: to samo bez rozróżniania
  wielkości liter. To zwykłe ciągi, nie regex. Komentarz w pliku to tylko linia `# ` (krzyżyk i spacja),
  więc ciągi typu `#@_]D$f7+:!s` działają.
- `[procesy]`: autoclickery, edytory pamięci.
- `[agenci_dozwoleni]`: normalne `-javaagent` (authlib-injector, Lunar, Feather…).
- `[wersje_dozwolone]`: wzorce zwykłych folderów `versions/`.
- `[sha256]`: hashe potwierdzonych cheatów (`sha256sum plik.jar`, na macOS `shasum -a 256 plik.jar`).

Nazwa pasuje jako osobne słowo (`wurst` łapie `Wurst-Client-7.57.jar`, ale nie `bratwurst.jar`).
Prefiks `re:` oznacza wyrażenie regularne. Po zmianie pliku na GitHubie komenda pobiera już nową wersję.
Program ma też wbudowaną, krótszą listę zapasową.

## Czego NIE wykrywa (bez fałszywej pewności)

Wynik to **wskazówka dla admina, nie wyrok**. Brak znalezisk nie znaczy, że komputer jest czysty.

- **Nowe i prywatne cheaty**, których nie ma w sygnaturach (nazwy, pakiety, hashe trzeba dopisywać).
- **Cheaty zewnętrzne** działające poza Javą (np. własne programy czytające pamięć, sterowniki,
  makra w myszce/klawiaturze, autoclicker sprzętowy), jeśli nazwa procesu nie pasuje do sygnatur.
- **Drugi komputer, maszyna wirtualna, inne konto systemowe, pendrive.** Program widzi tylko bieżące
  konto i typowe foldery.
- **Ukryte foldery w nietypowych miejscach**: launchery i mody poza standardowymi ścieżkami.
- **Zaciemnione (obfuskowane) klienty** z przemianowanymi pakietami i bez znanych ciągów.
- **macOS: pamięć gry.** SIP i hardened runtime blokują odczyt, nawet z sudo. Pozostaje lista
  załadowanych plików (`lsof`).
- **Linux bez sudo** i **Windows przy grze uruchomionej jako administrator**: pamięć gry może być niedostępna.
- **Skan pamięci ma limit** (16 GB / 240 s). Przy przerwaniu raport mówi to wprost.
- **Skuteczne czyszczenie śladów** narzędziami typu BleachBit, `shred`, wyczyszczony Prefetch. Program wskazuje
  oznaki czyszczenia (pusta historia, świeże zmiany folderów), ale nie odtworzy usuniętych danych.
  Nie czyta Amcache, ShimCache, $MFT ani Unified Log macOS. Dziennik NTFS i BAM czyta tylko z uprawnieniami administratora.
- **Fałszywe alarmy**: ciąg w pamięci może pochodzić z czatu lub nazwy gracza, a „Freecam” bywa legalnym
  modem w singleplayerze. Zawsze obejrzyj ścieżkę/plik razem z graczem.

## Ściąga dla admina: ręczne sprawdzanie

Program robi większość automatycznie. Te kroki zostają dla admina na czacie głosowym lub ekranie gracza.

**W Minecrafcie** naciśnij po kolei klawisze, pod którymi cheaty zwykle otwierają menu: prawy i lewy Shift,
prawy i lewy Ctrl, prawy i lewy Alt, P, O, M.

**Słowa do szukania w logach** (program szuka ich sam w logach gry i launcherów): Wurst, Impact, Meteor, catlean,
Aristois, LiquidBounce, bleach, thunderhack, inertia, baritone, elytra, invmove, Lambda. Rzadsze: ares, Sigma,
Future Client, Prestige, SalHack, Kami/Kami Blue, EarthHack, Seppuku, Phobos, Pyro, RusherHack, Konas, Gamesense,
Triton, BaseClient, Bope, Cornos, ForgeHax. `connecting` w `latest.log` pokazuje, kiedy gracz wchodził na serwer
(program wypisuje to w szczegółach).

**Windows, Win+R** (program sprawdza je automatycznie, oznaczone ✔):

| Miejsce | Program |
|---|---|
| `C:\ProgramData\Oracle\Java\.oracle_jre_usage\` | ✔ |
| `prefetch` | ✔ (admin) |
| `shell:recent` | ✔ |
| `shell:history` (historia Internet Explorera/Edge Legacy) | ✖ |
| `%localappdata%\CrashDumps` | ✔ |
| `searches` (zapisane wyszukiwania) | ✖ |
| `%temp%` | ✔ |
| `C:\ProgramData\Microsoft\Windows\WER\ReportArchive` | ✔ |
| Kosz `C:\$Recycle.Bin` | ✔ |
| Dziennik NTFS (`.jar`, `.exe`, `.config`, `.version`, `.pf`, `.timestamp`, `.zip`, `.rar`, `fabric`) | ✔ (admin) |

**Zewnętrzne narzędzia na Windows** (nie są nasze, linki dla adminów):

- Echo (BAM, darmowe): https://echo.ac/free, Journal: https://dl.echo.ac/tool/journal
- System Informer (dawniej Process Hacker): pamięć `javaw.exe`, zakładka Memory → Strings, ciągi z `[ciagi_doomsday]`:
  https://sourceforge.net/projects/systeminformer/files/systeminformer-3.2.25011-release-setup.exe/download
- LastActivityView: https://www.nirsoft.net/utils/lastactivityview.zip
- WinPrefetchView: https://www.nirsoft.net/utils/winprefetchview-x64.zip
- Everything (szybkie szukanie plików): https://www.voidtools.com/downloads/
- UsbDriveLog: https://www.nirsoft.net/utils/usb_drive_log.html
- JournalTrace: https://github.com/spokwn/JournalTrace
- BAM Parser: https://github.com/spokwn/BAM-parser/releases/tag/v1.2.9

## Testy

- **Linux** (Ubuntu, Python 3.12): pełny skan w trybie tekstowym i zapis raportu TXT/JSON. Przy działającym
  kliencie (Prism, Flatpak) program wykrył mody Meteor Client i Wurst (nazwa + klasy w jarze), paczki X-Ray
  w profilach Lunar Client, Baritone i Freecam (do sprawdzenia) oraz wpisy w logach launchera. Skan pamięci:
  ok. 50 MB/s.
- **Windows**: skan w trybie tekstowym przechodzi na GitHub Actions (`windows-latest`, Windows Server 2025):
  lista procesów, Kosz, Recent, historia PowerShell, czas działania. Tam też powstaje plik `.exe`.
  Nie był testowany na prawdziwym komputerze z działającym Minecraftem (skan pamięci, lista DLL gry).
- **macOS**: nie testowany na prawdziwym Macu (brak sprzętu). Kod używa tylko `ps`, `lsof`, `sysctl`,
  `sqlite3` i `plistlib`. Do sprawdzenia przy pierwszym użyciu: okienko na systemowym Pythonie, dostęp do
  Kosza i ostatnich elementów bez „Pełnego dostępu do dysku”.
