#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Sprawdzarka MiloSMP — narzędzie do sprawdzania gracza (screenshare) dla Linuksa, macOS i Windows.

Uruchomienie:   python3 sprawdzarka.py              (okienko)
                python3 sprawdzarka.py --bez-okna   (wynik w terminalu)
                python3 sprawdzarka.py --bez-okna --raport raport.txt   (lub .json)

Program TYLKO CZYTA dane na tym komputerze. Niczego nie usuwa, nie zmienia
i nie wysyła przez sieć. Plik raportu powstaje wyłącznie, gdy o to poprosisz.
Wymaga tylko Pythona 3.8+ (biblioteka standardowa, okienko: Tkinter).
"""

import datetime
import getpass
import gzip
import hashlib
import json
import os
import platform
import plistlib
import re
import socket
import sqlite3
import subprocess
import sys
import threading
import time
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

WERSJA = "1.1"
NAZWA = "Sprawdzarka MiloSMP"

OK = "OK"
PODEJRZANE = "PODEJRZANE"
BRAK = "BRAK DANYCH"

MOCNE = "mocne"
SLABE = "do sprawdzenia"
INFO = "info"

IS_LINUX = sys.platform.startswith("linux")
IS_MAC = sys.platform == "darwin"
IS_WIN = os.name == "nt"
HOME = Path.home()
# Uruchomione przez sudo: sprawdzamy katalog gracza, a nie roota
if not IS_WIN and hasattr(os, "geteuid") and os.geteuid() == 0 and os.environ.get("SUDO_USER"):
    try:
        import pwd
        HOME = Path(pwd.getpwnam(os.environ["SUDO_USER"]).pw_dir)
        for _k in ("XDG_DATA_HOME", "XDG_CONFIG_HOME", "HISTFILE"):
            if os.environ.get(_k, "").startswith("/root"):
                del os.environ[_k]
    except (ImportError, KeyError):
        pass
TU = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
TU_PLIK = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
APPDATA = Path(os.environ.get("APPDATA", HOME / "AppData" / "Roaming"))
LOCALAPPDATA = Path(os.environ.get("LOCALAPPDATA", HOME / "AppData" / "Local"))

# Limity, żeby skan nie trwał w nieskończoność
LIMIT_JAROW = 3000
LIMIT_ROZMIAR_HASH = 200 * 1024 * 1024
LIMIT_PAMIEC_BAJTY = 16 * 1024 * 1024 * 1024
LIMIT_PAMIEC_SEKUNDY = 240
DOBA = 24 * 3600


# ---------------------------------------------------------------------------
# Pomocnicze
# ---------------------------------------------------------------------------

def teraz():
    return time.time()


def czas(t):
    try:
        return datetime.datetime.fromtimestamp(t).strftime("%Y-%m-%d %H:%M:%S")
    except (OverflowError, OSError, ValueError, TypeError):
        return "?"


def ile_temu(t):
    d = teraz() - t
    if d < 0:
        return "w przyszłości"
    if d < 120:
        return "%d s temu" % d
    if d < 7200:
        return "%d min temu" % (d // 60)
    if d < 2 * DOBA:
        return "%.1f h temu" % (d / 3600)
    return "%d dni temu" % (d // DOBA)


def dlugosc(sek):
    sek = int(sek)
    d, r = divmod(sek, DOBA)
    h, r = divmod(r, 3600)
    m, _ = divmod(r, 60)
    if d:
        return "%d d %d h %d min" % (d, h, m)
    if h:
        return "%d h %d min" % (h, m)
    return "%d min" % m


def skroc(p):
    s = str(p)
    h = str(HOME)
    if s.startswith(h):
        return "~" + s[len(h):]
    return s


def czytaj_tekst(p, limit=8 * 1024 * 1024):
    try:
        with open(p, "rb") as f:
            dane = f.read(limit)
        return dane.decode("utf-8", "replace")
    except OSError:
        return None


def mtime(p):
    try:
        return os.stat(p).st_mtime
    except OSError:
        return None


def sha256_pliku(p):
    try:
        if os.path.getsize(p) > LIMIT_ROZMIAR_HASH:
            return None
        h = hashlib.sha256()
        with open(p, "rb") as f:
            for blok in iter(lambda: f.read(1024 * 1024), b""):
                h.update(blok)
        return h.hexdigest()
    except OSError:
        return None


def uruchom(cmd, timeout=15):
    """Uruchamia program tylko do odczytu (ps, lsof, sysctl). Zwraca stdout albo None."""
    try:
        r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                           timeout=timeout)
        return r.stdout.decode("utf-8", "replace")
    except (OSError, subprocess.SubprocessError):
        return None


def chodz(korzen, max_glebokosc=6, limit=20000):
    """os.walk z limitem głębokości i liczby plików; nie wchodzi w dowiązania."""
    korzen = str(korzen)
    baza = korzen.rstrip(os.sep).count(os.sep)
    licznik = 0
    for kat, podkat, pliki in os.walk(korzen, onerror=lambda e: None, followlinks=False):
        if kat.count(os.sep) - baza >= max_glebokosc:
            podkat[:] = []
        for p in pliki:
            licznik += 1
            if licznik > limit:
                return
            yield os.path.join(kat, p)


# ---------------------------------------------------------------------------
# Sygnatury
# ---------------------------------------------------------------------------

WBUDOWANE_SYGNATURY = """
[nazwy]
wurst
wurstclient
meteor-client
meteorclient
aristois
impactclient
liquidbounce
futureclient
rusherhack
vape
doomsday
ravenb+
sigmaclient
kamiblue
salhack
thunderhack
bleachhack
novoline
riseclient
astolfo
xraymod
advancedxray
killaura
autoclicker
xclicker
[nazwy_kontekst]
impact
future
raven
sigma
kami
phobos
konas
inertia
pyro
xray
x-ray
[nazwy_slabe]
baritone
freecam
seedcracker
autototem
elytrafly
chestesp
[pakiety]
net/wurstclient/
meteordevelopment/meteorclient/
net/ccbluex/liquidbounce/
me/zeroeightsix/kami/
org/kamiblue/
net/futureclient/
org/rusherhack/
me/deftware/client/
org/bleachhack/
thunder/hack/
me/earth/phobos/
me/ionar/salhack/
[pakiety_slabe]
baritone/api/
[ciagi_mocne]
wurstclient
meteorclient
LiquidBounce
RusherHack
Aristois
futureclient
ThunderHack
[ciagi_slabe]
KillAura
AutoCrystal
CrystalAura
TriggerBot
AimAssist
Freecam
XRay
[procesy]
xclicker
autoclicker
gameconqueror
scanmem
pince
cheatengine
[agenci_dozwoleni]
authlib-injector
lunar
feather
badlion
labymod
[wersje_dozwolone]
re:^\\d+\\.\\d+(\\.\\d+)?(-(pre|rc)\\d+)?$
re:^\\d\\dw\\d\\d[a-z]$
re:^(fabric-loader|quilt-loader|neoforge|forge|optifine|labymod).*$
re:^\\d+(\\.\\d+)+.*(forge|fabric|optifine|quilt).*$
[sha256]
"""


class Sygnatury:
    def __init__(self):
        self.sekcje = {}
        self.zrodlo = "wbudowane"
        self.suma = ""
        plik = TU_PLIK / "sygnatury.txt"
        if not plik.is_file():
            plik = TU / "sygnatury.txt"
        tekst = None
        if plik.is_file():
            tekst = czytaj_tekst(plik)
            if tekst is not None:
                self.zrodlo = str(plik)
        if tekst is None:
            tekst = WBUDOWANE_SYGNATURY
        self.suma = hashlib.sha256(tekst.encode("utf-8")).hexdigest()[:16]
        self._parsuj(tekst)
        self.nazwy = self._wzorce("nazwy")
        self.nazwy_kontekst = self._wzorce("nazwy_kontekst")
        self.nazwy_slabe = self._wzorce("nazwy_slabe")
        self.procesy = self._wzorce("procesy")
        self.wersje = self._wzorce("wersje_dozwolone", calosc=True)
        self.pakiety = [p.lower() for p in self.sekcje.get("pakiety", [])]
        self.pakiety_slabe = [p.lower() for p in self.sekcje.get("pakiety_slabe", [])]
        self.agenci_ok = [a.lower() for a in self.sekcje.get("agenci_dozwoleni", [])]
        self.hashe = {}
        for linia in self.sekcje.get("sha256", []):
            czesci = linia.split(None, 1)
            if czesci and re.fullmatch(r"[0-9a-fA-F]{64}", czesci[0]):
                self.hashe[czesci[0].lower()] = czesci[1] if len(czesci) > 1 else "znany cheat"
        # Ciągi do pamięci: mocne + pakiety (z / i z .)
        mocne = list(self.sekcje.get("ciagi_mocne", []))
        for p in self.sekcje.get("pakiety", []):
            p = p.strip("/")
            mocne += [p, p.replace("/", ".")]
        mocne = set(m for m in mocne if len(m) >= 4)
        self.ciagi_mocne = sorted(m for m in mocne if not any(k != m and k in m for k in mocne))
        self.ciagi_slabe = sorted(set(m for m in self.sekcje.get("ciagi_slabe", []) if len(m) >= 4))
        # Doomsday: dokładne (doklejane do mocnych) i bez rozróżniania wielkości liter
        self.ciagi_doomsday = sorted(set(m for m in self.sekcje.get("ciagi_doomsday", []) if len(m) >= 5))
        self.ciagi_ci = sorted(set(m for m in self.sekcje.get("ciagi_doomsday_ci", []) if len(m) >= 5))

    def _parsuj(self, tekst):
        sekcja = None
        for linia in tekst.splitlines():
            linia = linia.strip()
            if not linia or linia == "#" or linia.startswith("# "):
                continue
            m = re.fullmatch(r"\[([a-z_]+)\]", linia)
            if m:
                sekcja = m.group(1)
                self.sekcje.setdefault(sekcja, [])
                continue
            if sekcja:
                self.sekcje[sekcja].append(linia)

    def _wzorce(self, sekcja, calosc=False):
        wynik = []
        for w in self.sekcje.get(sekcja, []):
            try:
                if w.startswith("re:"):
                    wynik.append((w[3:], re.compile(w[3:], re.I)))
                elif calosc:
                    wynik.append((w, re.compile("^" + re.escape(w) + "$", re.I)))
                else:
                    # osobne słowo: przed i po nie może być litery
                    wynik.append((w, re.compile(r"(?<![a-z])" + re.escape(w.lower()) + r"(?![a-z])", re.I)))
            except re.error:
                pass
        return wynik

    @staticmethod
    def _dopasuj(wzorce, tekst):
        for nazwa, rx in wzorce:
            if rx.search(tekst):
                return nazwa
        return None

    def nazwa_mocna(self, tekst, kontekst_mc=False):
        """Zwraca dopasowaną nazwę cheatu albo None."""
        n = self._dopasuj(self.nazwy, tekst)
        if n is None and kontekst_mc:
            n = self._dopasuj(self.nazwy_kontekst, tekst)
        return n

    def nazwa_slaba(self, tekst):
        return self._dopasuj(self.nazwy_slabe, tekst)

    def proces(self, tekst):
        return self._dopasuj(self.procesy, tekst) or self._dopasuj(self.nazwy, tekst)

    def wersja_znana(self, nazwa):
        return any(rx.search(nazwa) for _, rx in self.wersje)


# ---------------------------------------------------------------------------
# Wynik sprawdzenia
# ---------------------------------------------------------------------------

class Wynik:
    def __init__(self, ident, nazwa, opis):
        self.ident = ident
        self.nazwa = nazwa
        self.opis = opis
        self.status = OK
        self.podsumowanie = ""
        self.znaleziska = []   # (poziom, tekst)
        self.szczegoly = []    # linie informacyjne
        self.brak_danych = []  # czego nie dało się sprawdzić
        self.czas = 0.0
        self.mialo_dane = False

    def znalezisko(self, poziom, tekst):
        if (poziom, tekst) not in self.znaleziska:
            self.znaleziska.append((poziom, tekst))

    def info(self, tekst):
        self.szczegoly.append(tekst)

    def brak(self, tekst):
        self.brak_danych.append(tekst)

    def zakoncz(self):
        mocne = sum(1 for p, _ in self.znaleziska if p == MOCNE)
        slabe = sum(1 for p, _ in self.znaleziska if p == SLABE)
        if mocne or slabe:
            self.status = PODEJRZANE
            czesci = []
            if mocne:
                czesci.append("%d mocnych" % mocne)
            if slabe:
                czesci.append("%d do sprawdzenia" % slabe)
            self.podsumowanie = "Znaleziono: " + ", ".join(czesci)
        elif not self.mialo_dane:
            self.status = BRAK
            self.podsumowanie = "Nie udało się sprawdzić (szczegóły niżej)"
        else:
            self.status = OK
            self.podsumowanie = "Nic podejrzanego nie znaleziono"

    def jako_slownik(self):
        return {
            "id": self.ident, "nazwa": self.nazwa, "opis": self.opis,
            "status": self.status, "podsumowanie": self.podsumowanie,
            "znaleziska": [{"poziom": p, "tekst": t} for p, t in self.znaleziska],
            "szczegoly": self.szczegoly, "brak_danych": self.brak_danych,
            "czas_s": round(self.czas, 2),
        }


# ---------------------------------------------------------------------------
# Procesy
# ---------------------------------------------------------------------------

ZNACZNIKI_KLIENTA = [
    "net.minecraft.client.main.main", "--gamedir", "--assetsdir", "--accesstoken",
    "knotclient", "net.fabricmc.loader", "cpw.mods.bootstraplauncher", "net.minecraftforge",
    "net.neoforged", "org.quiltmc", "launchwrapper", "org.prismlauncher", "org.multimc",
    "com.moonsworth", "lunarclient", "feather", "badlion", "labymod", "org.lwjgl",
    "-djava.library.path", ".minecraft", "minecraft/versions",
]
ZNACZNIKI_LAUNCHERA = ["tlauncher", "minecraft-launcher", "atlauncher", "sklauncher",
                       "legacylauncher", "polymc", "multimc", "prismlauncher"]


class Proces:
    def __init__(self, pid, argv, nazwa=""):
        self.pid = pid
        self.argv = argv
        self.nazwa = nazwa or (os.path.basename(argv[0]) if argv else "?")
        self.env = None
        self.start = None

    @property
    def cmd(self):
        return " ".join(self.argv)

    def jest_java(self):
        a0 = os.path.basename(self.argv[0]).lower() if self.argv else ""
        return a0.startswith("java") or "java" == self.nazwa.lower() or a0 == "javaw"

    def jest_klientem(self):
        c = self.cmd.lower().replace("\\", "/")
        if "paper" in c and "nogui" in c:
            return False
        return self.jest_java() and any(z in c for z in ZNACZNIKI_KLIENTA)


def lista_procesow():
    procesy = []
    if IS_LINUX:
        for d in os.listdir("/proc"):
            if not d.isdigit():
                continue
            try:
                with open("/proc/%s/cmdline" % d, "rb") as f:
                    surowe = f.read()
                argv = [a.decode("utf-8", "replace") for a in surowe.split(b"\0") if a]
                with open("/proc/%s/comm" % d) as f:
                    nazwa = f.read().strip()
            except OSError:
                continue
            p = Proces(int(d), argv, nazwa)
            try:
                with open("/proc/%s/environ" % d, "rb") as f:
                    env = {}
                    for kv in f.read().split(b"\0"):
                        if b"=" in kv:
                            k, v = kv.split(b"=", 1)
                            env[k.decode("utf-8", "replace")] = v.decode("utf-8", "replace")
                    p.env = env
            except OSError:
                pass
            try:
                with open("/proc/%s/stat" % d) as f:
                    pola = f.read().rsplit(")", 1)[1].split()
                start_tiki = int(pola[19])
                uptime = float(open("/proc/uptime").read().split()[0])
                p.start = teraz() - uptime + start_tiki / os.sysconf("SC_CLK_TCK")
            except (OSError, ValueError, IndexError):
                pass
            procesy.append(p)
    elif IS_WIN:
        skrypt = ("Get-CimInstance Win32_Process | ForEach-Object { [pscustomobject]@{p=$_.ProcessId;"
                  "n=$_.Name;c=$_.CommandLine;s=if($_.CreationDate){[int64](($_.CreationDate.ToUniversalTime()"
                  " - [datetime]'1970-01-01').TotalSeconds)}else{0}} } | ConvertTo-Json -Compress")
        wyj = powershell(skrypt, timeout=60)
        try:
            dane = json.loads(wyj) if wyj else []
        except ValueError:
            dane = []
        if isinstance(dane, dict):
            dane = [dane]
        for d in dane:
            cmd = d.get("c") or d.get("n") or ""
            argv = [a.strip('"') for a in re.findall(r'"[^"]*"|\S+', cmd)] or [d.get("n") or "?"]
            p = Proces(int(d.get("p") or 0), argv, d.get("n") or "")
            p.start = d.get("s") or None
            procesy.append(p)
    else:
        wyj = uruchom(["ps", "-axww", "-o", "pid=,lstart=,command="])
        if wyj:
            for linia in wyj.splitlines():
                m = re.match(r"\s*(\d+)\s+(\w{3}\s+\w{3}\s+\d+\s+[\d:]+\s+\d{4})\s+(.*)", linia)
                if not m:
                    continue
                cmd = m.group(3)
                p = Proces(int(m.group(1)), cmd.split(), os.path.basename(cmd.split()[0]) if cmd.split() else "")
                try:
                    p.start = time.mktime(time.strptime(m.group(2), "%a %b %d %H:%M:%S %Y"))
                except ValueError:
                    pass
                procesy.append(p)
    return procesy


def powershell(skrypt, timeout=30):
    """Windows: uruchamia polecenie PowerShell tylko do odczytu, zwraca stdout."""
    flagi = {}
    if IS_WIN:
        flagi["creationflags"] = 0x08000000  # CREATE_NO_WINDOW
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                            "-Command", "[Console]::OutputEncoding=[Text.Encoding]::UTF8; " + skrypt],
                           stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=timeout, **flagi)
        return r.stdout.decode("utf-8", "replace")
    except (OSError, subprocess.SubprocessError):
        return None


def srodowisko_mac(pid):
    """macOS: `ps eww` pokazuje zmienne środowiskowe własnych procesów (czasem nie)."""
    wyj = uruchom(["ps", "eww", "-o", "command=", "-p", str(pid)])
    if not wyj:
        return None
    env = {}
    for m in re.finditer(r"(DYLD_[A-Z_]+|LD_PRELOAD|JAVA_TOOL_OPTIONS|_JAVA_OPTIONS|JDK_JAVA_OPTIONS)=(\S+)", wyj):
        env[m.group(1)] = m.group(2)
    return env


def otwarte_pliki(pid):
    """Pliki .jar/.so/.dylib otwarte lub zmapowane przez proces. Zwraca (lista, usunięte) albo None."""
    pliki, usuniete = set(), set()
    if IS_LINUX:
        dane = False
        try:
            with open("/proc/%d/maps" % pid) as f:
                for linia in f:
                    czesci = linia.split(None, 5)
                    if len(czesci) == 6:
                        sciezka = czesci[5].strip()
                        if sciezka.endswith("(deleted)"):
                            usuniete.add(sciezka)
                        elif sciezka.startswith("/"):
                            pliki.add(sciezka)
            dane = True
        except OSError:
            pass
        try:
            for fd in os.listdir("/proc/%d/fd" % pid):
                try:
                    cel = os.readlink("/proc/%d/fd/%s" % (pid, fd))
                except OSError:
                    continue
                if cel.endswith("(deleted)"):
                    usuniete.add(cel)
                elif cel.startswith("/"):
                    pliki.add(cel)
            dane = True
        except OSError:
            pass
        if not dane:
            return None
    elif IS_WIN:
        wyj = powershell("(Get-Process -Id %d).Modules | ForEach-Object { $_.FileName }" % pid, timeout=30)
        if not wyj:
            return None
        for linia in wyj.splitlines():
            if linia.strip():
                pliki.add(linia.strip())
    else:
        wyj = uruchom(["lsof", "-n", "-P", "-Fn", "-p", str(pid)], timeout=30)
        if not wyj:
            return None
        for linia in wyj.splitlines():
            if linia.startswith("n/"):
                pliki.add(linia[1:])
    filtr = lambda s: re.search(r"\.(jar|so(\.\d+)*|dylib|dll|zip)( \(deleted\))?$", s, re.I)
    return sorted(p for p in pliki if filtr(p)), sorted(u for u in usuniete if filtr(u) or "memfd" in u)


SYSTEMOWE = ("/usr/", "/lib", "/opt/", "/System/", "/Library/Java/", "/nix/store/",
             "/snap/", "/app/", "/var/lib/flatpak/")
SYSTEMOWE_WIN = ("c:\\windows\\", "c:\\program files\\", "c:\\program files (x86)\\")
TYMCZASOWE_RX = (r"^(/tmp/|/var/tmp/|/dev/shm/|/private/var/folders/|/var/folders/|%s/(Downloads|Pobrane)/|"
                 r"[a-z]:/users/[^/]+/appdata/local/temp/|[a-z]:/users/[^/]+/downloads/)")
ZNANE_NATYWNE_RX = r"(natives|lwjgl|jna|jansi|netty|junixsocket|sqlite|essential|discord|4j|/native-\d+|opus|rnnoise|speex|lame|glfw|openal|java-runtime|jre|jdk|steam|nvidia|amd|intel)"


def ukosniki(s):
    return str(s).replace("\\", "/")


def sprawdz_procesy(ctx, w):
    sig = ctx["sig"]
    procesy = lista_procesow()
    if not procesy:
        w.brak("Nie udało się odczytać listy procesów.")
        return
    w.mialo_dane = True
    ctx["procesy"] = procesy
    w.info("Działających procesów: %d" % len(procesy))
    java = [p for p in procesy if p.jest_java()]
    klienci = [p for p in java if p.jest_klientem()]
    ctx["klienci"] = klienci
    w.info("Procesy Javy: %d, w tym wyglądające na klienta Minecrafta: %d" % (len(java), len(klienci)))
    if not klienci:
        w.znalezisko(SLABE, "Nie znaleziono działającego klienta Minecrafta — sprawdzanie powinno odbywać się przy włączonej grze.")

    # Programy obce (autoclickery, edytory pamięci)
    for p in procesy:
        if p.pid == os.getpid():
            continue
        tekst = p.nazwa + " " + (os.path.basename(p.argv[0]) if p.argv else "")
        trafienie = sig.proces(tekst)
        if trafienie:
            w.znalezisko(MOCNE, "Działający program pasujący do sygnatury „%s”: PID %d  %s" % (trafienie, p.pid, p.cmd[:200]))

    for p in java:
        rola = "KLIENT MINECRAFTA" if p in klienci else "inny proces Javy"
        if any(z in p.cmd.lower() for z in ZNACZNIKI_LAUNCHERA) and p not in klienci:
            rola = "launcher"
        w.info("")
        w.info("── PID %d (%s)%s" % (p.pid, rola, ("  uruchomiony " + czas(p.start)) if p.start else ""))
        w.info("   " + (p.cmd[:1500] + (" …" if len(p.cmd) > 1500 else "")))
        mc = p in klienci or rola == "launcher"

        for arg in p.argv:
            al = arg.lower()
            if al.startswith("-javaagent:") or al.startswith("-agentpath:") or al.startswith("-agentlib:"):
                if al.startswith("-agentlib:jdwp"):
                    w.znalezisko(SLABE if not mc else MOCNE, "PID %d: włączony debuger Javy (%s) — pozwala podpiąć się do gry z zewnątrz." % (p.pid, arg))
                elif any(a in al for a in sig.agenci_ok):
                    w.info("   agent Javy (znany, dozwolony): " + arg)
                elif mc:
                    w.znalezisko(MOCNE, "PID %d: nieznany agent Javy wstrzykiwany do gry: %s" % (p.pid, arg))
                else:
                    w.znalezisko(SLABE, "PID %d: agent Javy w innym procesie: %s" % (p.pid, arg))
            if al.startswith("-xbootclasspath") and mc:
                w.znalezisko(MOCNE, "PID %d: modyfikacja bootclasspath (podmiana klas): %s" % (p.pid, arg))
            if al.endswith(".jar") or ".jar" + os.pathsep in al or ".jar:" in al:
                for kawalek in re.split(r";" if IS_WIN else r"[:;]", arg):
                    if kawalek.lower().endswith(".jar"):
                        n = sig.nazwa_mocna(os.path.basename(kawalek), kontekst_mc=True)
                        if n:
                            w.znalezisko(MOCNE, "PID %d: jar na liście klas pasuje do „%s”: %s" % (p.pid, n, kawalek))
                        elif re.match(TYMCZASOWE_RX % re.escape(ukosniki(HOME).lower()), ukosniki(kawalek).lower()) and mc:
                            w.znalezisko(SLABE, "PID %d: jar ładowany z katalogu tymczasowego: %s" % (p.pid, kawalek))
        n = sig.nazwa_mocna(p.cmd, kontekst_mc=False)
        if n and mc:
            w.znalezisko(MOCNE, "PID %d: argumenty uruchomienia zawierają „%s”." % (p.pid, n))

        # Zmienne środowiskowe
        env = p.env if IS_LINUX else (None if IS_WIN else srodowisko_mac(p.pid))
        if env is None:
            w.info("   (brak dostępu do zmiennych środowiskowych tego procesu%s)" % (
                " — Windows ich nie udostępnia" if IS_WIN else ""))
        else:
            for k in ("LD_PRELOAD", "LD_AUDIT", "DYLD_INSERT_LIBRARIES", "DYLD_LIBRARY_PATH",
                      "DYLD_FRAMEWORK_PATH", "JAVA_TOOL_OPTIONS", "_JAVA_OPTIONS", "JDK_JAVA_OPTIONS"):
                v = env.get(k)
                if not v:
                    continue
                if k in ("LD_PRELOAD", "LD_AUDIT", "DYLD_INSERT_LIBRARIES"):
                    # Steam/OBS/gamemode potrafią coś tu dodać — wypisujemy, oceniamy po ścieżce
                    if all(re.search(r"(gameoverlayrenderer|libgamemode|obs|mangohud|vkbasalt|libstrangle)", x, re.I)
                           for x in re.split(r"[: ]", v) if x):
                        w.info("   %s=%s (znana nakładka: Steam/OBS/MangoHud/gamemode)" % (k, v))
                    else:
                        w.znalezisko(MOCNE if mc else SLABE, "PID %d: wstrzykiwana biblioteka %s=%s" % (p.pid, k, v))
                elif "javaagent" in v.lower() or "agentpath" in v.lower():
                    if any(a in v.lower() for a in sig.agenci_ok):
                        w.info("   %s=%s (znany agent)" % (k, v))
                    else:
                        w.znalezisko(MOCNE if mc else SLABE, "PID %d: agent w zmiennej %s=%s" % (p.pid, k, v))
                else:
                    w.info("   %s=%s" % (k, v))

        # Otwarte / zmapowane pliki
        if p in klienci:
            op = otwarte_pliki(p.pid)
            if op is None:
                w.info("   (brak dostępu do listy otwartych plików)")
                continue
            pliki, usuniete = op
            jary = [x for x in pliki if x.lower().endswith(".jar")]
            natywne = [x for x in pliki if not x.lower().endswith((".jar", ".zip"))]
            w.info("   Otwarte pliki .jar: %d, biblioteki natywne: %d" % (len(jary), len(natywne)))
            ctx.setdefault("jary_klienta", set()).update(jary)
            for u in usuniete:
                ul = u.lower()
                if ul.startswith("/memfd:"):
                    w.info("   pamięć współdzielona sterownika/JVM (normalne): " + u)
                elif ".jar" in ul:
                    w.znalezisko(MOCNE, "PID %d: gra ma załadowany plik .jar, który został już USUNIĘTY z dysku: %s" % (p.pid, u))
                elif re.search(ZNANE_NATYWNE_RX, ul):
                    w.info("   usunięta biblioteka natywna Javy (normalne — Java rozpakowuje je do /tmp i kasuje): " + u)
                else:
                    w.znalezisko(SLABE, "PID %d: załadowana biblioteka, której nie ma już na dysku: %s" % (p.pid, u))
            tmp_rx = TYMCZASOWE_RX % re.escape(ukosniki(HOME).lower())
            for x in pliki:
                xl = ukosniki(x).lower()
                n = sig.nazwa_mocna(os.path.basename(xl), kontekst_mc=True)
                if n:
                    w.znalezisko(MOCNE, "PID %d: załadowany plik pasuje do „%s”: %s" % (p.pid, n, x))
                elif re.match(tmp_rx, xl):
                    if re.search(ZNANE_NATYWNE_RX, xl):
                        w.info("   plik z katalogu tymczasowego (zwykle normalne: natives/LWJGL/JNA/Essential): " + x)
                    elif xl.endswith(".jar"):
                        w.znalezisko(SLABE, "PID %d: jar załadowany z katalogu tymczasowego/Pobranych: %s" % (p.pid, x))
                    else:
                        w.info("   biblioteka z katalogu tymczasowego (do wglądu): " + x)
            for x in natywne:
                xl = x.lower()
                if not x.startswith(SYSTEMOWE) and not xl.startswith(SYSTEMOWE_WIN) and not re.search(ZNANE_NATYWNE_RX, xl):
                    w.info("   nietypowa biblioteka natywna: " + x)


# ---------------------------------------------------------------------------
# Pamięć procesu
# ---------------------------------------------------------------------------

KAWALEK = 16 * 1024 * 1024
NAKLADKA = 256
ZADANIE = 128 * 1024 * 1024


def przygotuj_wzorce(sig):
    """(dokładne, bez_wielkości_liter): listy (nazwa, bajty). Java 9+ trzyma Stringi jako Latin-1,
    natywne biblioteki (np. Doomsday) często jako UTF-16 — dla mocnych ciągów szukamy obu."""
    dokladne, ci = [], []
    for w in sig.ciagi_mocne + sig.ciagi_doomsday:
        dokladne.append((w, w.encode("latin-1", "ignore")))
        dokladne.append((w, w.encode("utf-16-le")))
    for w in sig.ciagi_slabe:
        dokladne.append((w, w.encode("latin-1", "ignore")))
    for w in sig.ciagi_ci:
        ci.append((w, w.lower().encode("latin-1", "ignore")))
        ci.append((w, w.lower().encode("utf-16-le")))
    return dokladne, ci


def _szukaj_w(dane, pos, wz, trafienia):
    if not dane or (dane[0] == 0 and dane[-1] == 0 and not dane.strip(b"\x00")):
        return  # pusta (wyzerowana) pamięć
    dokladne, ci = wz
    for nazwa, bajty in dokladne:
        if nazwa not in trafienia:
            i = dane.find(bajty)
            if i >= 0:
                trafienia[nazwa] = pos + i
    if ci:
        niskie = dane.lower()  # tylko litery ASCII, długość bez zmian
        for nazwa, bajty in ci:
            if nazwa not in trafienia:
                i = niskie.find(bajty)
                if i >= 0:
                    trafienia[nazwa] = pos + i


def regiony_linux(pid):
    """Regiony pamięci do przeszukania. Rzuca PermissionError, gdy system nie pozwala czytać pamięci."""
    regiony = []
    with open("/proc/%d/maps" % pid) as f:
        for linia in f:
            czesci = linia.split(None, 5)
            if len(czesci) < 5 or "r" not in czesci[1]:
                continue
            sciezka = czesci[5].strip() if len(czesci) == 6 else ""
            if sciezka in ("[vvar]", "[vsyscall]", "[vdso]", "[vvar_vclock]"):
                continue
            if sciezka and not sciezka.startswith("["):
                sl = sciezka.lower()
                usuniety = sl.endswith("(deleted)")
                # pliki z dysku sprawdzamy osobno; tu tylko usunięte i spoza systemu/Javy
                if not usuniety and (sciezka.startswith(SYSTEMOWE) or sl.endswith((".jar", "/modules", ".jsa"))
                                     or re.search(r"(java-runtime|/jre|/jdk|/fonts/|\.cache/)", sl)):
                    continue
            a, b = [int(x, 16) for x in czesci[0].split("-")]
            regiony.append((a, b))
    with open("/proc/%d/mem" % pid, "rb", buffering=0):
        pass  # sprawdzenie uprawnień (ptrace_scope)
    return regiony


def _windows_api():
    import ctypes
    from ctypes import wintypes
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)

    class MBI(ctypes.Structure):
        _fields_ = [("BaseAddress", ctypes.c_void_p), ("AllocationBase", ctypes.c_void_p),
                    ("AllocationProtect", wintypes.DWORD), ("PartitionId", wintypes.WORD),
                    ("RegionSize", ctypes.c_size_t), ("State", wintypes.DWORD),
                    ("Protect", wintypes.DWORD), ("Type", wintypes.DWORD)]

    k32.OpenProcess.restype = wintypes.HANDLE
    k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k32.VirtualQueryEx.argtypes = [wintypes.HANDLE, ctypes.c_void_p, ctypes.POINTER(MBI), ctypes.c_size_t]
    k32.VirtualQueryEx.restype = ctypes.c_size_t
    k32.ReadProcessMemory.argtypes = [wintypes.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t,
                                      ctypes.POINTER(ctypes.c_size_t)]
    k32.ReadProcessMemory.restype = wintypes.BOOL
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    return ctypes, k32, MBI


def _otworz_windows(pid):
    ctypes, k32, MBI = _windows_api()
    h = k32.OpenProcess(0x0400 | 0x0010, False, pid)  # QUERY_INFORMATION | VM_READ
    if not h:
        raise PermissionError("OpenProcess: błąd %d" % ctypes.get_last_error())
    return ctypes, k32, MBI, h


def regiony_windows(pid):
    ctypes, k32, MBI, h = _otworz_windows(pid)
    MEM_COMMIT, MEM_PRIVATE, MEM_IMAGE = 0x1000, 0x20000, 0x1000000
    CZYTELNE = (0x02, 0x04, 0x08, 0x20, 0x40, 0x80)
    regiony, adr, mbi = [], 0, MBI()
    try:
        while k32.VirtualQueryEx(h, ctypes.c_void_p(adr), ctypes.byref(mbi), ctypes.sizeof(mbi)):
            baza = mbi.BaseAddress or 0
            if mbi.State == MEM_COMMIT and mbi.Type in (MEM_PRIVATE, MEM_IMAGE) \
                    and (mbi.Protect & 0xFF) in CZYTELNE and not (mbi.Protect & 0x100):
                regiony.append((baza, baza + mbi.RegionSize))
            nastepny = baza + mbi.RegionSize
            if nastepny <= adr:
                break
            adr = nastepny
    finally:
        k32.CloseHandle(h)
    return regiony


_WZ = None


def _init_pracownika(wz):
    global _WZ
    _WZ = wz


def _pracuj(zadanie):
    """Przeszukuje jeden kawałek pamięci (wywoływane w osobnym procesie). Zwraca (trafienia, bajty)."""
    pid, a, b = zadanie
    trafienia, bajty = {}, 0
    if IS_WIN:
        ctypes, k32, MBI, h = _otworz_windows(pid)
        bufor = ctypes.create_string_buffer(KAWALEK + NAKLADKA)
        n_ok = ctypes.c_size_t()
        try:
            pos = a
            while pos < b:
                ile = min(KAWALEK, b - pos)
                n = min(ile + NAKLADKA, b - pos)
                if k32.ReadProcessMemory(h, ctypes.c_void_p(pos), bufor, n, ctypes.byref(n_ok)):
                    dane = bufor.raw[:n_ok.value]
                    bajty += len(dane)
                    _szukaj_w(dane, pos, _WZ, trafienia)
                pos += ile
        finally:
            k32.CloseHandle(h)
    else:
        with open("/proc/%d/mem" % pid, "rb", buffering=0) as mem:
            pos = a
            while pos < b:
                ile = min(KAWALEK, b - pos)
                try:
                    mem.seek(pos)
                    dane = mem.read(min(ile + NAKLADKA, b - pos))
                except (OSError, ValueError, OverflowError):
                    break
                if not dane:
                    break
                bajty += len(dane)
                _szukaj_w(dane, pos, _WZ, trafienia)
                pos += ile
    return trafienia, bajty


def _pracuj_nr(nr_zadanie):
    nr, zadanie = nr_zadanie
    return nr, _pracuj(zadanie)


def skanuj_pamiec(pid, sig, limit_bajtow=None, limit_s=None):
    """Zwraca (trafienia{ciąg: adres}, bajty, przerwano, liczba_regionów, procesów_roboczych).
    Rzuca PermissionError, gdy nie wolno czytać pamięci."""
    limit_bajtow = limit_bajtow or LIMIT_PAMIEC_BAJTY
    limit_s = limit_s or LIMIT_PAMIEC_SEKUNDY
    regiony = regiony_windows(pid) if IS_WIN else regiony_linux(pid)
    zadania = []
    for a, b in regiony:
        while a < b:
            zadania.append((pid, a, min(b, a + ZADANIE)))
            a += ZADANIE
    wz = przygotuj_wzorce(sig)
    trafienia, bajty, przerwano = {}, 0, None
    start = teraz()
    n = max(1, min(8, (os.cpu_count() or 2) - 1))

    def dolicz(wynik):
        nonlocal bajty
        t, b_ = wynik
        bajty += b_
        for k, v in t.items():
            trafienia.setdefault(k, v)

    def limit():
        if bajty >= limit_bajtow:
            return "limit rozmiaru"
        if teraz() - start > limit_s:
            return "limit czasu"
        return None

    pula = None
    if n > 1 and len(zadania) > 1:
        try:
            import multiprocessing
            pula = multiprocessing.get_context("spawn").Pool(n, initializer=_init_pracownika, initargs=(wz,))
        except Exception:
            pula = None
    zrobione = set()
    if pula is not None:
        try:
            for i, wynik in pula.imap_unordered(_pracuj_nr, enumerate(zadania)):
                zrobione.add(i)
                dolicz(wynik)
                przerwano = limit()
                if przerwano:
                    break
        except (OSError, Exception):
            # np. procesy robocze nie mają prawa czytać pamięci (ptrace_scope) — dokończ tutaj
            pula_blad = True
        else:
            pula_blad = False
        finally:
            pula.terminate()
            pula.join()
        if not pula_blad:
            return trafienia, bajty, przerwano, len(regiony), n
    n = 1
    _init_pracownika(wz)
    for i, z in enumerate(zadania):
        if i in zrobione:
            continue
        dolicz(_pracuj(z))
        przerwano = limit()
        if przerwano:
            break
    return trafienia, bajty, przerwano, len(regiony), n


def pamiec_przez_sudo(pid):
    """Linux: ponowne uruchomienie samego skanu pamięci z uprawnieniami roota (sudo bez hasła,
    jeśli przed chwilą je podano w terminalu, albo graficzne okno pkexec). Zwraca słownik albo None."""
    skrypt = str(Path(__file__).resolve())
    polecenia = [["sudo", "-n", sys.executable, skrypt, "--pamiec", str(pid)]]
    if os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"):
        polecenia.append(["pkexec", sys.executable, skrypt, "--pamiec", str(pid)])
    for cmd in polecenia:
        try:
            r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                               timeout=LIMIT_PAMIEC_SEKUNDY + 120)
        except (OSError, subprocess.SubprocessError):
            continue
        try:
            dane = json.loads(r.stdout.decode("utf-8", "replace"))
            if isinstance(dane, dict) and "trafienia" in dane:
                dane["metoda"] = cmd[0]
                return dane
        except ValueError:
            continue
    return None


def tryb_pamiec(pid):
    """Wywoływane jako root: skanuje pamięć jednego procesu i wypisuje JSON (nic więcej nie robi)."""
    sig = Sygnatury()
    try:
        traf, bajty, przerwano, nreg, n = skanuj_pamiec(pid, sig)
        print(json.dumps({"trafienia": traf, "bajty": bajty, "przerwano": przerwano, "regiony": nreg, "procesy": n}))
    except OSError as e:
        print(json.dumps({"blad": str(e)}))


def sprawdz_pamiec(ctx, w):
    sig = ctx["sig"]
    klienci = ctx.get("klienci")
    if klienci is None:
        klienci = [p for p in lista_procesow() if p.jest_klientem()]
    if not klienci:
        w.brak("Brak działającego klienta Minecrafta — nie ma czego skanować. Włącz grę i skanuj ponownie.")
        return
    w.info("Szukane ciągi: %d mocnych, %d Doomsday (+%d bez wielkości liter), %d słabych." % (
        len(sig.ciagi_mocne), len(sig.ciagi_doomsday), len(sig.ciagi_ci), len(sig.ciagi_slabe)))
    if IS_MAC:
        w.brak("macOS: odczyt pamięci innego procesu wymaga uprawnień roota i jest blokowany przez "
               "System Integrity Protection (SIP) oraz „hardened runtime” Javy z launchera. "
               "Skrypt w Pythonie (bez dodatkowych bibliotek) nie może go wykonać. "
               "Zamiast tego sprawdź załadowane pliki w pozycji „Procesy Javy” (lsof).")
        return
    for p in klienci:
        w.info("")
        w.info("── PID %d" % p.pid)
        metoda = "bezpośrednio"
        try:
            traf, bajty, przerwano, nreg, nproc = skanuj_pamiec(p.pid, sig)
            metoda = "bezpośrednio, %d proc." % nproc
        except PermissionError as e:
            dane = pamiec_przez_sudo(p.pid) if IS_LINUX and os.geteuid() != 0 else None
            if dane and "blad" not in dane:
                traf, bajty, przerwano, nreg = dane["trafienia"], dane["bajty"], dane["przerwano"], dane["regiony"]
                metoda = "przez %s, %d proc." % (dane["metoda"], dane.get("procesy", 1))
            else:
                if IS_WIN:
                    powod = ("Windows nie pozwolił odczytać pamięci gry (%s). Uruchom PowerShell jako "
                             "administrator i powtórz komendę." % e)
                else:
                    scope = czytaj_tekst("/proc/sys/kernel/yama/ptrace_scope")
                    powod = "brak uprawnień"
                    if scope and scope.strip() in ("1", "2", "3"):
                        powod = ("system blokuje odczyt pamięci innych programów (kernel.yama.ptrace_scope=%s), "
                                 "a sudo/pkexec nie zostało potwierdzone. Uruchom: sudo python3 sprawdzarka.py "
                                 "albo komendę instalacyjną i podaj hasło, gdy zapyta." % scope.strip())
                w.brak("PID %d: %s" % (p.pid, powod))
                continue
        except OSError as e:
            w.brak("PID %d: błąd odczytu pamięci: %s" % (p.pid, e))
            continue
        w.mialo_dane = True
        w.info("   Przeskanowano %.0f MB w %d regionach pamięci (%s)%s." % (
            bajty / 1048576, nreg, metoda, (" — przerwano: %s" % przerwano) if przerwano else ""))
        if przerwano:
            w.info("   Skan nie objął całej pamięci — brak trafień nie jest pełnym dowodem.")
        mocne_set = set(sig.ciagi_mocne)
        doomsday = set(sig.ciagi_doomsday) | set(sig.ciagi_ci)
        n_dd = sum(1 for c in traf if c in doomsday)
        if n_dd:
            w.znalezisko(MOCNE, "PID %d: w pamięci gry są ciągi klienta DOOMSDAY (%d z %d)." % (p.pid, n_dd, len(doomsday)))
        for ciag, adr in sorted(traf.items()):
            if ciag in doomsday:
                w.znalezisko(MOCNE, "PID %d: ciąg Doomsday „%s” (adres 0x%x)" % (p.pid, ciag, adr))
            elif ciag in mocne_set:
                w.znalezisko(MOCNE, "PID %d: w pamięci gry jest ciąg „%s” (adres 0x%x)" % (p.pid, ciag, adr))
            else:
                w.znalezisko(SLABE, "PID %d: w pamięci gry jest ciąg „%s” (adres 0x%x) — może pochodzić z czatu/serwera, sprawdź kontekst" % (p.pid, ciag, adr))
        if not traf:
            w.info("   Brak trafień.")


# ---------------------------------------------------------------------------
# Folder .minecraft i launchery
# ---------------------------------------------------------------------------

def katalogi_gry():
    """Lista (opis, ścieżka) instalacji Minecrafta/launcherów, które istnieją."""
    h = HOME
    kandydaci = []
    if IS_MAC:
        app = h / "Library" / "Application Support"
        kandydaci += [
            ("Minecraft (oficjalny)", app / "minecraft"),
            ("Prism Launcher", app / "PrismLauncher"),
            ("PolyMC", app / "PolyMC"),
            ("MultiMC", app / "multimc"),
            ("TLauncher", app / "tlauncher"),
            ("TLauncher", app / ".tlauncher"),
            ("Feather", app / ".feather"),
            ("Feather", app / "feather"),
            ("Badlion", app / "minecraft" / "Badlion Client"),
            ("Modrinth App", app / "com.modrinth.theseus"),
            ("Modrinth App", app / "ModrinthApp"),
            ("CurseForge", h / "Documents" / "curseforge" / "minecraft"),
            ("ATLauncher", app / "ATLauncher"),
            ("GDLauncher", app / "gdlauncher_carbon"),
            ("SKLauncher", app / "minecraft" / "sklauncher"),
        ]
    elif IS_WIN:
        kandydaci += [
            ("Minecraft (oficjalny / TLauncher)", APPDATA / ".minecraft"),
            ("Prism Launcher", APPDATA / "PrismLauncher"),
            ("PolyMC", APPDATA / "PolyMC"),
            ("MultiMC", h / "MultiMC"),
            ("MultiMC", h / "Desktop" / "MultiMC"),
            ("MultiMC", h / "Downloads" / "MultiMC"),
            ("TLauncher", APPDATA / ".tlauncher"),
            ("Feather", APPDATA / ".feather"),
            ("Badlion", APPDATA / "Badlion Client"),
            ("Modrinth App", APPDATA / "com.modrinth.theseus"),
            ("Modrinth App", APPDATA / "ModrinthApp"),
            ("CurseForge", h / "curseforge" / "minecraft"),
            ("ATLauncher", APPDATA / "ATLauncher"),
            ("GDLauncher", APPDATA / "gdlauncher_carbon"),
            ("SKLauncher", APPDATA / ".minecraft" / "sklauncher"),
            ("LabyMod", APPDATA / ".minecraft" / "labymod-neo"),
            ("Minecraft Launcher (Microsoft Store)", LOCALAPPDATA / "Packages" / "Microsoft.4297127D64EC6_8wekyb3d8bbwe" / "LocalCache" / "Roaming" / ".minecraft"),
        ]
    else:
        xdg = Path(os.environ.get("XDG_DATA_HOME", h / ".local" / "share"))
        cfg = Path(os.environ.get("XDG_CONFIG_HOME", h / ".config"))
        flat = h / ".var" / "app"
        kandydaci += [
            ("Minecraft (oficjalny / TLauncher)", h / ".minecraft"),
            ("Prism Launcher", xdg / "PrismLauncher"),
            ("Prism Launcher (Flatpak)", flat / "org.prismlauncher.PrismLauncher" / "data" / "PrismLauncher"),
            ("PolyMC", xdg / "PolyMC"),
            ("MultiMC", xdg / "multimc"),
            ("MultiMC", h / "MultiMC"),
            ("TLauncher", h / ".tlauncher"),
            ("Feather", h / ".feather"),
            ("Modrinth App", xdg / "com.modrinth.theseus"),
            ("Modrinth App", xdg / "ModrinthApp"),
            ("Modrinth App", cfg / "com.modrinth.theseus"),
            ("CurseForge", h / "curseforge" / "minecraft"),
            ("ATLauncher", xdg / "atlauncher"),
            ("GDLauncher", cfg / "gdlauncher_carbon"),
            ("Minecraft (Flatpak)", flat / "com.mojang.Minecraft" / ".minecraft"),
            ("Bedrock (mcpelauncher)", xdg / "mcpelauncher"),
        ]
    kandydaci += [("Lunar Client", h / ".lunarclient"), ("Badlion", h / ".badlion")]
    wynik, widziane = [], set()
    for opis, p in kandydaci:
        try:
            r = p.resolve()
        except OSError:
            continue
        if p.is_dir() and r not in widziane:
            widziane.add(r)
            wynik.append((opis, p))
    return wynik


def zbadaj_jar(sciezka, sig):
    """Zagląda do środka pliku .jar. Zwraca (lista znalezisk [(poziom, tekst)], id_moda)."""
    znal = []
    mod_id = None
    try:
        with zipfile.ZipFile(sciezka) as z:
            nazwy = z.namelist()
            niskie = [n.lower() for n in nazwy[:60000]]
            for pak in sig.pakiety:
                if any(n.startswith(pak) for n in niskie):
                    znal.append((MOCNE, "zawiera klasy cheatu „%s”" % pak))
            for pak in sig.pakiety_slabe:
                if any(n.startswith(pak) for n in niskie):
                    znal.append((SLABE, "zawiera klasy „%s”" % pak))
            for meta in ("fabric.mod.json", "quilt.mod.json"):
                if meta in nazwy:
                    try:
                        dane = json.loads(z.read(meta).decode("utf-8", "replace"), strict=False)
                        if meta == "quilt.mod.json":
                            dane = dane.get("quilt_loader", {})
                        mod_id = "%s (%s)" % (dane.get("id", "?"), dane.get("name", "") or dane.get("metadata", {}).get("name", ""))
                    except (ValueError, KeyError, AttributeError, zipfile.BadZipFile, RuntimeError):
                        pass
            for meta in ("META-INF/mods.toml", "META-INF/neoforge.mods.toml"):
                if meta in nazwy:
                    try:
                        t = z.read(meta).decode("utf-8", "replace")
                        ids = re.findall(r'modId\s*=\s*"([^"]+)"', t)
                        dn = re.findall(r'displayName\s*=\s*"([^"]+)"', t)
                        mod_id = "%s (%s)" % (",".join(ids[:3]), ",".join(dn[:2]))
                    except (KeyError, zipfile.BadZipFile, RuntimeError):
                        pass
            for n in nazwy:
                if n.lower().endswith(".jar") and n.startswith("META-INF/jars/"):
                    t = sig.nazwa_mocna(os.path.basename(n), kontekst_mc=True)
                    if t:
                        znal.append((MOCNE, "zawiera wbudowany jar „%s” (pasuje do „%s”)" % (n, t)))
    except (zipfile.BadZipFile, OSError, RuntimeError, NotImplementedError, ValueError) as e:
        znal.append((INFO, "nie da się otworzyć jako archiwum (%s)" % e.__class__.__name__))
    if mod_id:
        t = sig.nazwa_mocna(mod_id, kontekst_mc=True)
        if t:
            znal.append((MOCNE, "ID/nazwa moda %s pasuje do „%s”" % (mod_id, t)))
        else:
            s = sig.nazwa_slaba(mod_id)
            if s:
                znal.append((SLABE, "ID/nazwa moda %s pasuje do „%s”" % (mod_id, s)))
    return znal, mod_id


def sprawdz_minecraft(ctx, w):
    sig = ctx["sig"]
    katalogi = katalogi_gry()
    if not katalogi:
        w.brak("Nie znaleziono folderu .minecraft ani znanych launcherów w katalogu domowym.")
        w.znalezisko(SLABE, "Brak jakiejkolwiek instalacji Minecrafta w typowych miejscach — gra może być uruchamiana z nietypowego folderu lub innego konta.")
        return
    w.mialo_dane = True
    granica_swiezosci = teraz() - DOBA
    jarow = 0
    mody_lista = []
    for opis, kat in katalogi:
        w.info("")
        w.info("── %s: %s" % (opis, skroc(kat)))
        mods_katalogi, versions_katalogi, rp_katalogi = [], [], []
        for kat2, podkat, _ in os.walk(str(kat), onerror=lambda e: None):
            glebokosc = kat2[len(str(kat)):].count(os.sep)
            if glebokosc > 6:
                podkat[:] = []
                continue
            # pomijamy ciężkie i nieistotne katalogi
            podkat[:] = [d for d in podkat if d not in ("assets", "libraries", "saves", "screenshots",
                                                          "cache", "Cache", "logs", "crash-reports",
                                                          "node_modules", "jre", "java", "runtime",
                                                          "shaderpacks", ".git", "backups")]
            baza = os.path.basename(kat2)
            if baza == "mods" or baza == "coremods":
                mods_katalogi.append(kat2)
            elif baza == "versions":
                versions_katalogi.append(kat2)
                podkat[:] = []
            elif baza in ("resourcepacks", "texturepacks"):
                rp_katalogi.append(kat2)
                podkat[:] = []
        # mody
        for mk in mods_katalogi:
            try:
                wpisy = list(os.scandir(mk))
            except OSError:
                continue
            pliki = [e for e in wpisy if e.is_file()]
            najnowszy = max([e.stat().st_mtime for e in pliki] or [0])
            mt_kat = mtime(mk) or 0
            w.info("   mods: %s — %d plików" % (skroc(mk), len(pliki)))
            if pliki and mt_kat > najnowszy + 60 and mt_kat > granica_swiezosci:
                w.znalezisko(SLABE, "W folderze %s coś usunięto lub przemianowano %s (%s), a żaden obecny plik nie jest tak świeży." % (skroc(mk), ile_temu(mt_kat), czas(mt_kat)))
            elif not pliki and mt_kat > granica_swiezosci:
                w.znalezisko(SLABE, "Folder %s jest pusty, ale był zmieniany %s (%s) — mody mogły zostać usunięte." % (skroc(mk), ile_temu(mt_kat), czas(mt_kat)))
            for e in sorted(pliki, key=lambda e: e.name.lower()):
                if jarow >= LIMIT_JAROW:
                    break
                nazwa = e.name
                if not nazwa.lower().endswith((".jar", ".zip", ".disabled", ".litemod", ".jar.old", ".bak")):
                    continue
                jarow += 1
                sciezka = e.path
                st = e.stat()
                opis_pliku = "%s (%d KB, zmieniony %s)" % (nazwa, st.st_size // 1024, czas(st.st_mtime))
                mody_lista.append(sciezka)
                t = sig.nazwa_mocna(nazwa, kontekst_mc=True)
                if t:
                    w.znalezisko(MOCNE, "Mod %s — nazwa pasuje do „%s”" % (skroc(sciezka), t))
                else:
                    s = sig.nazwa_slaba(nazwa)
                    if s:
                        w.znalezisko(SLABE, "Mod %s — nazwa pasuje do „%s”" % (skroc(sciezka), s))
                znal, mod_id = zbadaj_jar(sciezka, sig)
                for poziom, tekst in znal:
                    if poziom == INFO:
                        w.info("      %s: %s" % (nazwa, tekst))
                    else:
                        w.znalezisko(poziom, "Mod %s — %s" % (skroc(sciezka), tekst))
                h = sha256_pliku(sciezka)
                if h and h in sig.hashe:
                    w.znalezisko(MOCNE, "Mod %s — hash SHA-256 pasuje do: %s" % (skroc(sciezka), sig.hashe[h]))
                if st.st_mtime > granica_swiezosci:
                    w.info("      ŚWIEŻY (ostatnia doba): " + opis_pliku)
                if nazwa.lower().endswith((".disabled", ".jar.old", ".bak")):
                    w.info("      wyłączony mod: " + opis_pliku)
                w.info("      " + opis_pliku + ((" — " + mod_id) if mod_id else ""))
        # versions
        for vk in versions_katalogi:
            try:
                wersje = sorted(e.name for e in os.scandir(vk) if e.is_dir())
            except OSError:
                continue
            w.info("   versions: %s — %d wersji" % (skroc(vk), len(wersje)))
            for v in wersje:
                t = sig.nazwa_mocna(v, kontekst_mc=True)
                vp = os.path.join(vk, v)
                if t:
                    w.znalezisko(MOCNE, "Wersja gry „%s” w %s pasuje do „%s”" % (v, skroc(vk), t))
                elif not sig.wersja_znana(v):
                    w.info("      nietypowa wersja (do wglądu): %s (zmieniona %s)" % (v, czas(mtime(vp) or 0)))
                # profil wersji: inheritsFrom / mainClass / argumenty z agentem
                js = os.path.join(vp, v + ".json")
                tekst = czytaj_tekst(js, 2 * 1024 * 1024) if os.path.isfile(js) else None
                if tekst:
                    m = re.search(r'"mainClass"\s*:\s*"([^"]+)"', tekst)
                    if m:
                        mc_ = m.group(1)
                        tm = sig.nazwa_mocna(mc_, kontekst_mc=True) or next((pk for pk in sig.pakiety if pk.replace("/", ".").strip(".") in mc_.lower()), None)
                        if tm:
                            w.znalezisko(MOCNE, "Wersja „%s” uruchamia klasę %s (pasuje do „%s”)" % (v, mc_, tm))
                    if "javaagent" in tekst.lower():
                        w.znalezisko(SLABE, "Profil wersji „%s” dodaje -javaagent — sprawdź, co to za agent." % v)
                jar = os.path.join(vp, v + ".jar")
                if os.path.isfile(jar):
                    h = sha256_pliku(jar)
                    if h and h in sig.hashe:
                        w.znalezisko(MOCNE, "Jar wersji %s — hash pasuje do: %s" % (skroc(jar), sig.hashe[h]))
                    for poziom, tekst2 in zbadaj_jar(jar, sig)[0]:
                        if poziom != INFO:
                            w.znalezisko(poziom, "Jar wersji %s — %s" % (skroc(jar), tekst2))
        # resourcepacki (X-Ray w paczce zasobów)
        for rk in rp_katalogi:
            try:
                paczki = list(os.scandir(rk))
            except OSError:
                continue
            for e in paczki:
                t = sig.nazwa_mocna(e.name, kontekst_mc=True)
                if t:
                    w.znalezisko(MOCNE, "Paczka zasobów %s pasuje do „%s” (np. X-Ray)" % (skroc(e.path), t))
        # pozostałe jary w katalogu launchera (poza mods/versions/libraries)
        for sciezka in chodz(kat, max_glebokosc=3, limit=20000):
            su = ukosniki(sciezka)
            if su.lower().endswith(".jar") and "/mods/" not in su and "/versions/" not in su \
                    and "/libraries/" not in su and "/jre" not in su and "/runtime" not in su:
                t = sig.nazwa_mocna(os.path.basename(sciezka), kontekst_mc=True)
                if t:
                    w.znalezisko(MOCNE, "Plik %s pasuje do „%s”" % (skroc(sciezka), t))
    ctx["mody"] = mody_lista
    w.info("")
    w.info("Razem sprawdzonych modów/jarów: %d" % jarow)


# ---------------------------------------------------------------------------
# Pobrane, Kosz, katalogi tymczasowe
# ---------------------------------------------------------------------------

ROZSZERZENIA_PODEJRZANE = (".jar", ".zip", ".rar", ".7z", ".exe", ".dll", ".so", ".dylib",
                           ".dmg", ".pkg", ".app", ".sh", ".appimage", ".tar.gz", ".jar.part",
                           ".crdownload")


_KOSZ_WIN = None


def kosz_windows():
    """Windows: C:\\$Recycle.Bin\\<SID>\\$I*: oryginalna ścieżka i data usunięcia. Lista (ścieżka, czas, plik $R)."""
    global _KOSZ_WIN
    if _KOSZ_WIN is not None:
        return _KOSZ_WIN
    wynik = []
    import struct
    dyski = [d + ":\\" for d in "CDEFGH" if os.path.isdir(d + ":\\")]
    for dysk in dyski:
        baza = os.path.join(dysk, "$Recycle.Bin")
        try:
            sidy = os.listdir(baza)
        except OSError:
            continue
        for sid in sidy:
            kat = os.path.join(baza, sid)
            try:
                pliki = os.listdir(kat)
            except OSError:
                continue
            for n in pliki:
                if not n.startswith("$I"):
                    continue
                try:
                    with open(os.path.join(kat, n), "rb") as f:
                        dane = f.read(70000)
                    wersja, _rozm, ft = struct.unpack_from("<qqq", dane, 0)
                    if wersja == 2:
                        dl = struct.unpack_from("<i", dane, 24)[0]
                        sciezka = dane[28:28 + dl * 2].decode("utf-16-le", "replace").rstrip("\0")
                    else:
                        sciezka = dane[24:24 + 520].decode("utf-16-le", "replace").split("\0")[0]
                    kiedy = ft / 1e7 - 11644473600
                    wynik.append((sciezka, kiedy, os.path.join(kat, "$R" + n[2:])))
                except (OSError, struct.error):
                    continue
    _KOSZ_WIN = wynik
    return wynik


def katalog_pobranych():
    kandydaci = []
    if IS_LINUX:
        wyj = uruchom(["xdg-user-dir", "DOWNLOAD"], timeout=5)
        if wyj and wyj.strip() and wyj.strip() != str(HOME):
            kandydaci.append(Path(wyj.strip()))
    kandydaci += [HOME / "Downloads", HOME / "Pobrane", HOME / "Desktop", HOME / "Pulpit"]
    if IS_WIN:
        kandydaci += [HOME / "OneDrive" / "Desktop", HOME / "OneDrive" / "Pulpit", HOME / "Documents"]
    wynik = []
    for k in kandydaci:
        if k.is_dir() and k not in wynik:
            wynik.append(k)
    return wynik


def sprawdz_pliki(ctx, w):
    sig = ctx["sig"]
    granica = teraz() - 7 * DOBA

    def ocen_plik(sciezka, gdzie, st=None):
        nazwa = os.path.basename(sciezka)
        nl = nazwa.lower()
        kontekst = nl.endswith(ROZSZERZENIA_PODEJRZANE) or os.path.isdir(sciezka)
        t = sig.nazwa_mocna(nazwa, kontekst_mc=kontekst)
        if t:
            w.znalezisko(MOCNE, "%s: %s pasuje do „%s”%s" % (gdzie, skroc(sciezka), t,
                                                          (" (zmieniony %s)" % czas(st.st_mtime)) if st else ""))
            return True
        s = sig.nazwa_slaba(nazwa) if kontekst else None
        if s:
            w.znalezisko(SLABE, "%s: %s pasuje do „%s”" % (gdzie, skroc(sciezka), s))
            return True
        if nl.endswith(".jar"):
            znal, mod_id = zbadaj_jar(sciezka, sig)
            for poziom, tekst in znal:
                if poziom != INFO:
                    w.znalezisko(poziom, "%s: %s — %s" % (gdzie, skroc(sciezka), tekst))
            h = sha256_pliku(sciezka)
            if h and h in sig.hashe:
                w.znalezisko(MOCNE, "%s: %s — hash pasuje do: %s" % (gdzie, skroc(sciezka), sig.hashe[h]))
            if st and st.st_mtime > granica:
                w.info("   świeży plik .jar: %s (%s)%s" % (skroc(sciezka), czas(st.st_mtime), (" — " + mod_id) if mod_id else ""))
        return False

    # Pobrane / Pulpit
    for kat in katalog_pobranych():
        w.mialo_dane = True
        n = 0
        for sciezka in chodz(kat, max_glebokosc=3, limit=30000):
            n += 1
            try:
                st = os.stat(sciezka)
            except OSError:
                continue
            ocen_plik(sciezka, "Pobrane/Pulpit", st)
        w.info("%s: sprawdzono %d plików" % (skroc(kat), n))

    # Kosz
    if IS_LINUX:
        kosze = [Path(os.environ.get("XDG_DATA_HOME", HOME / ".local" / "share")) / "Trash"]
        try:
            for m in Path("/media").glob("*/*/.Trash-%d" % os.getuid()):
                kosze.append(m)
        except OSError:
            pass
        for kosz in kosze:
            info = kosz / "info"
            pliki = kosz / "files"
            if not kosz.is_dir():
                continue
            w.mialo_dane = True
            wpisy = []
            try:
                wpisy = list(info.glob("*.trashinfo"))
            except OSError:
                pass
            w.info("Kosz %s: %d elementów" % (skroc(kosz), len(wpisy)))
            for ti in wpisy:
                t = czytaj_tekst(ti, 65536) or ""
                m_p = re.search(r"^Path=(.*)$", t, re.M)
                m_d = re.search(r"^DeletionDate=(.*)$", t, re.M)
                orig = m_p.group(1) if m_p else ti.stem
                try:
                    from urllib.parse import unquote
                    orig = unquote(orig)
                except ImportError:
                    pass
                data = m_d.group(1) if m_d else "?"
                nazwa = os.path.basename(orig)
                kont = nazwa.lower().endswith(ROZSZERZENIA_PODEJRZANE) or "minecraft" in orig.lower() or "/mods/" in orig
                tr = sig.nazwa_mocna(orig, kontekst_mc=kont)
                if tr:
                    w.znalezisko(MOCNE, "Kosz: usunięto %s (pasuje do „%s”), data usunięcia %s" % (orig, tr, data))
                elif nazwa.lower().endswith(".jar") or "/mods/" in orig or ".minecraft" in orig:
                    w.znalezisko(SLABE, "Kosz: usunięty plik związany z grą: %s (usunięto %s)" % (orig, data))
                fp = pliki / ti.stem
                if fp.is_file() and fp.name.lower().endswith(".jar"):
                    ocen_plik(str(fp), "Kosz")
    elif IS_MAC:
        kosz = HOME / ".Trash"
        try:
            elementy = list(os.scandir(kosz))
            w.mialo_dane = True
            w.info("Kosz ~/.Trash: %d elementów" % len(elementy))
            for e in elementy:
                try:
                    st = e.stat()
                except OSError:
                    st = None
                if not ocen_plik(e.path, "Kosz", st) and e.name.lower().endswith(".jar"):
                    w.znalezisko(SLABE, "Kosz: plik .jar %s (przeniesiony %s)" % (e.name, czas(st.st_ctime) if st else "?"))
        except PermissionError:
            w.brak("macOS nie pozwala czytać Kosza (~/.Trash) bez uprawnienia „Pełny dostęp do dysku” dla Terminala "
                   "(Ustawienia systemowe → Prywatność i ochrona → Pełny dostęp do dysku).")
        except OSError:
            pass
    elif IS_WIN:
        for wpis in kosz_windows():
            w.mialo_dane = True
            orig, data, plik_r = wpis
            nazwa = os.path.basename(ukosniki(orig))
            su = ukosniki(orig).lower()
            kont = nazwa.lower().endswith(ROZSZERZENIA_PODEJRZANE) or "minecraft" in su or "/mods/" in su
            tr = sig.nazwa_mocna(orig, kontekst_mc=kont)
            if tr:
                w.znalezisko(MOCNE, "Kosz: usunięto %s (pasuje do „%s”), data usunięcia %s" % (orig, tr, czas(data)))
            elif nazwa.lower().endswith(".jar") or "/mods/" in su or ".minecraft" in su:
                w.znalezisko(SLABE, "Kosz: usunięty plik związany z grą: %s (usunięto %s)" % (orig, czas(data)))
            if plik_r and plik_r.lower().endswith(".jar") and os.path.isfile(plik_r):
                ocen_plik(plik_r, "Kosz")
        w.info("Kosz Windows: %d elementów" % len(kosz_windows()))

    if IS_WIN:
        sprawdz_usn(ctx, w)

    # Katalogi tymczasowe
    tmp = [] if IS_WIN else ["/tmp", "/var/tmp", "/dev/shm"]
    if os.environ.get("TMPDIR"):
        tmp.append(os.environ["TMPDIR"])
    if IS_WIN and os.environ.get("TEMP"):
        tmp.append(os.environ["TEMP"])
    for t in tmp:
        if not os.path.isdir(t):
            continue
        n = 0
        for sciezka in chodz(t, max_glebokosc=3, limit=20000):
            n += 1
            nl = sciezka.lower()
            if nl.endswith(".jar") or sig.nazwa_mocna(os.path.basename(sciezka)):
                try:
                    st = os.stat(sciezka)
                except OSError:
                    continue
                if not ocen_plik(sciezka, "Katalog tymczasowy", st) and nl.endswith(".jar") and \
                        not re.search(r"(jna|lwjgl|natives|jansi|sqlite|netty|hsperf)", nl):
                    w.info("   jar w katalogu tymczasowym: %s (%s)" % (sciezka, czas(st.st_mtime)))
        w.mialo_dane = True
        w.info("%s: sprawdzono %d plików" % (t, n))


# ---------------------------------------------------------------------------
# Historia uruchomień i ślady
# ---------------------------------------------------------------------------

POLECENIA_CZYSZCZACE = [
    (r"\bhistory\s+-c\b", "czyszczenie historii powłoki (history -c)"),
    (r"\bunset\s+HISTFILE\b|HISTFILE=/dev/null|HISTSIZE=0", "wyłączanie historii powłoki"),
    (r"\bshred\b", "trwałe niszczenie plików (shred)"),
    (r"\bsrm\b|\bwipe\b|bleachbit", "narzędzie do trwałego usuwania plików"),
    (r"rm\s+.*\.minecraft/(logs|mods)", "usuwanie logów/modów Minecrafta"),
    (r"rm\s+(-\w+\s+)*\S*\.jar\b", "usuwanie pliku .jar"),
    (r"(trash-empty|rm\s+-rf?\s+\S*\.local/share/Trash|rm\s+-rf?\s+\S*\.Trash)", "opróżnianie kosza z terminala"),
    (r"(wget|curl)\s+.*\.jar\b", "pobieranie pliku .jar z terminala"),
    (r"(recently-used\.xbel|QuarantineEvents|sharedfilelist)", "grzebanie w plikach śladów systemu"),
]


def sprawdz_historie(ctx, w):
    sig = ctx["sig"]
    ctx["historia"] = {}

    # 1. Historia powłoki
    pliki_hist = [HOME / ".bash_history", HOME / ".zsh_history", HOME / ".zhistory",
                  HOME / ".local" / "share" / "fish" / "fish_history", HOME / ".sh_history",
                  HOME / ".python_history"]
    if os.environ.get("HISTFILE"):
        pliki_hist.insert(0, Path(os.environ["HISTFILE"]))
    if IS_MAC:
        sesje = HOME / ".zsh_sessions"
        if sesje.is_dir():
            pliki_hist += sorted(sesje.glob("*.history*"))[-30:]
    for ph in pliki_hist:
        if not ph.is_file():
            continue
        tekst = czytaj_tekst(ph, 32 * 1024 * 1024)
        if tekst is None:
            w.brak("Brak dostępu do " + skroc(ph))
            continue
        w.mialo_dane = True
        linie = tekst.splitlines()
        mt = mtime(ph)
        ctx["historia"][str(ph)] = (len(linie), mt)
        w.info("%s: %d wpisów, zmieniony %s" % (skroc(ph), len(linie), czas(mt)))
        for i, linia in enumerate(linie):
            czysta = re.sub(r"^: \d+:\d+;", "", linia)  # zsh extended
            czysta = re.sub(r"^- cmd: ", "", czysta)    # fish
            kont = bool(re.search(r"(\.jar|minecraft|/mods|client|inject|java\s)", czysta, re.I))
            t = sig.nazwa_mocna(czysta, kontekst_mc=kont)
            if t:
                w.znalezisko(MOCNE, "%s, linia %d: „%s” (pasuje do „%s”)" % (skroc(ph), i + 1, czysta.strip()[:200], t))
                continue
            for rx, opis in POLECENIA_CZYSZCZACE:
                if re.search(rx, czysta):
                    poziom = SLABE
                    w.znalezisko(poziom, "%s, linia %d: %s — „%s”" % (skroc(ph), i + 1, opis, czysta.strip()[:200]))
                    break

    if IS_WIN:
        ps_hist = APPDATA / "Microsoft" / "Windows" / "PowerShell" / "PSReadLine" / "ConsoleHost_history.txt"
        if ps_hist.is_file():
            tekst = czytaj_tekst(ps_hist, 32 * 1024 * 1024) or ""
            w.mialo_dane = True
            linie = tekst.splitlines()
            ctx["historia"][str(ps_hist)] = (len(linie), mtime(ps_hist))
            w.info("Historia PowerShell: %d wpisów, zmieniona %s" % (len(linie), czas(mtime(ps_hist) or 0)))
            for i, linia in enumerate(linie):
                kont = bool(re.search(r"(\.jar|minecraft|\\mods|client|inject|java)", linia, re.I))
                t = sig.nazwa_mocna(linia, kontekst_mc=kont)
                if t:
                    w.znalezisko(MOCNE, "Historia PowerShell, linia %d: „%s” (pasuje do „%s”)" % (i + 1, linia.strip()[:200], t))
                elif re.search(r"(Clear-History|Remove-Item.*(ConsoleHost_history|Prefetch|\.jar|Recent)|Clear-RecycleBin|"
                               r"sdelete|cipher\s+/w|wevtutil\s+cl)", linia, re.I):
                    w.znalezisko(SLABE, "Historia PowerShell, linia %d: czyszczenie śladów — „%s”" % (i + 1, linia.strip()[:200]))
        # Ostatnie elementy (skróty .lnk — nazwa skrótu = nazwa otwieranego pliku)
        recent = APPDATA / "Microsoft" / "Windows" / "Recent"
        try:
            lnk = [e for e in os.scandir(recent) if e.name.lower().endswith(".lnk")]
            w.mialo_dane = True
            ctx["historia"][str(recent)] = (len(lnk), mtime(recent))
            w.info("Ostatnie elementy (Recent): %d skrótów" % len(lnk))
            for e in lnk:
                nazwa = e.name[:-4]
                try:
                    st = e.stat()
                except OSError:
                    continue
                kont = nazwa.lower().endswith(ROZSZERZENIA_PODEJRZANE)
                t = sig.nazwa_mocna(nazwa, kontekst_mc=kont)
                if t:
                    w.znalezisko(MOCNE, "Ostatnio otwierany plik „%s” pasuje do „%s” (%s)" % (nazwa, t, czas(st.st_mtime)))
                elif nazwa.lower().endswith(".jar"):
                    w.info("   ostatnio otwierany .jar: %s (%s)" % (nazwa, czas(st.st_mtime)))
                    # ścieżkę docelową wyciągamy z surowej treści skrótu
                    try:
                        dane = open(e.path, "rb").read(65536)
                        m = re.search(rb"([A-Za-z]:\\[\x20-\x7e]{3,240}?\.jar)", dane)
                        if m:
                            cel = m.group(1).decode("latin-1")
                            if not os.path.exists(cel):
                                w.znalezisko(SLABE, "Ostatnio otwierany plik .jar już nie istnieje: %s (%s)" % (cel, czas(st.st_mtime)))
                    except OSError:
                        pass
        except OSError:
            w.brak("Nie udało się odczytać folderu Ostatnie elementy.")
        # Prefetch — ślady uruchomionych programów (zwykle wymaga administratora)
        prefetch = Path(os.environ.get("SystemRoot", "C:\\Windows")) / "Prefetch"
        try:
            pf = [e for e in os.scandir(prefetch) if e.name.lower().endswith(".pf")]
            w.mialo_dane = True
            ctx["prefetch"] = (len(pf), mtime(prefetch))
            w.info("Prefetch: %d wpisów (uruchomione programy)" % len(pf))
            for e in pf:
                nazwa = e.name.rsplit("-", 1)[0]
                t = sig.proces(nazwa)
                if t:
                    try:
                        st = e.stat()
                        kiedy = czas(st.st_mtime)
                    except OSError:
                        kiedy = "?"
                    w.znalezisko(MOCNE, "Prefetch: uruchamiano program %s (pasuje do „%s”, ostatnio %s)" % (nazwa, t, kiedy))
        except PermissionError:
            w.brak("Prefetch (lista uruchomionych programów) wymaga uruchomienia jako administrator.")
        except OSError:
            pass

    if IS_WIN:
        sprawdz_windows_slady(ctx, w)

    # 2. Ostatnio używane pliki
    if IS_LINUX:
        xbel = Path(os.environ.get("XDG_DATA_HOME", HOME / ".local" / "share")) / "recently-used.xbel"
        if xbel.is_file():
            w.mialo_dane = True
            try:
                drzewo = ET.parse(str(xbel))
                zakladki = drzewo.getroot().findall("bookmark")
            except (ET.ParseError, OSError):
                zakladki = []
                w.znalezisko(SLABE, "Plik recently-used.xbel jest uszkodzony lub był ręcznie edytowany.")
            ctx["historia"][str(xbel)] = (len(zakladki), mtime(xbel))
            w.info("%s: %d ostatnio używanych plików, zmieniony %s" % (skroc(xbel), len(zakladki), czas(mtime(xbel))))
            from urllib.parse import unquote
            for b in zakladki:
                href = unquote(b.get("href", ""))
                kiedy = b.get("modified") or b.get("visited") or ""
                sciezka = href[7:] if href.startswith("file://") else href
                nazwa = os.path.basename(sciezka)
                kont = nazwa.lower().endswith(ROZSZERZENIA_PODEJRZANE) or "minecraft" in sciezka.lower()
                t = sig.nazwa_mocna(sciezka, kontekst_mc=kont)
                istnieje = os.path.exists(sciezka) if sciezka.startswith("/") else None
                if t:
                    w.znalezisko(MOCNE, "Ostatnio otwierany plik %s pasuje do „%s” (%s)%s" % (
                        sciezka, t, kiedy, "" if istnieje else " — PLIKU JUŻ NIE MA"))
                elif nazwa.lower().endswith(".jar"):
                    if istnieje is False:
                        w.znalezisko(SLABE, "Ostatnio otwierany plik .jar już nie istnieje: %s (%s)" % (sciezka, kiedy))
                    else:
                        w.info("   ostatnio otwierany .jar: %s (%s)" % (sciezka, kiedy))
        else:
            w.info("Brak pliku recently-used.xbel (część środowisk go nie prowadzi).")

    if IS_MAC:
        # Ostatnie elementy (sharedfilelist) — pliki binarne, szukamy nazw w surowych bajtach
        sfl = HOME / "Library" / "Application Support" / "com.apple.sharedfilelist"
        try:
            pliki_sfl = list(sfl.rglob("*.sfl*"))
            w.mialo_dane = True
            w.info("%s: %d plików list ostatnich elementów" % (skroc(sfl), len(pliki_sfl)))
            for p in pliki_sfl:
                try:
                    dane = p.read_bytes()
                except OSError:
                    continue
                tekst = dane.decode("latin-1")
                for m in re.finditer(r"[\w\-. +]{2,80}\.(jar|app|dmg|zip)", tekst, re.I):
                    nazwa = m.group(0)
                    t = sig.nazwa_mocna(nazwa, kontekst_mc=True)
                    if t:
                        w.znalezisko(MOCNE, "Ostatnie elementy (%s): „%s” pasuje do „%s”" % (p.name, nazwa, t))
                    elif nazwa.lower().endswith(".jar"):
                        w.info("   ostatnio używany .jar (%s): %s" % (p.name, nazwa))
        except PermissionError:
            w.brak("macOS blokuje odczyt listy ostatnich elementów — nadaj Terminalowi „Pełny dostęp do dysku”.")
        except OSError:
            pass

        # Quarantine DB — co i skąd zostało pobrane
        qdb = HOME / "Library" / "Preferences" / "com.apple.LaunchServices.QuarantineEventsV2"
        if qdb.is_file():
            try:
                con = sqlite3.connect("file:%s?mode=ro" % qdb, uri=True)
                wiersze = con.execute(
                    "SELECT LSQuarantineTimeStamp, LSQuarantineAgentName, LSQuarantineDataURLString, "
                    "LSQuarantineOriginURLString FROM LSQuarantineEvent ORDER BY LSQuarantineTimeStamp DESC LIMIT 5000"
                ).fetchall()
                con.close()
                w.mialo_dane = True
                ctx["historia"][str(qdb)] = (len(wiersze), mtime(qdb))
                w.info("Baza kwarantanny (pobrane pliki): %d wpisów" % len(wiersze))
                for ts, agent, url, origin in wiersze:
                    kiedy = czas((ts or 0) + 978307200)
                    tekst = "%s %s" % (url or "", origin or "")
                    t = sig.nazwa_mocna(tekst, kontekst_mc=bool(re.search(r"\.(jar|zip|dmg)|minecraft|client", tekst, re.I)))
                    if t:
                        w.znalezisko(MOCNE, "Pobrano (%s, %s): %s — pasuje do „%s”" % (kiedy, agent, (url or origin)[:200], t))
                    elif url and re.search(r"\.jar(\?|$)", url, re.I):
                        w.info("   pobrany .jar (%s): %s" % (kiedy, url[:200]))
                if not wiersze:
                    w.znalezisko(SLABE, "Baza kwarantanny macOS jest pusta — mogła zostać wyczyszczona.")
            except sqlite3.Error as e:
                w.brak("Nie udało się odczytać bazy kwarantanny: %s" % e)

    # 3. Logi gry i launcherów
    for opis, kat in katalogi_gry():
        logi = []
        for sciezka in chodz(kat, max_glebokosc=5, limit=40000):
            nl = ukosniki(sciezka).lower()
            if "/logs/" in nl and (nl.endswith(".log") or nl.endswith(".log.gz")) or nl.endswith("launcher_log.txt") \
                    or nl.endswith("launcher.log") or nl.endswith("tlauncher.log"):
                logi.append(sciezka)
        if not logi:
            continue
        w.mialo_dane = True
        logi.sort(key=lambda s: mtime(s) or 0, reverse=True)
        w.info("")
        w.info("── Logi %s (%s): %d plików, sprawdzam 25 najnowszych" % (opis, skroc(kat), len(logi)))
        for lp in logi[:25]:
            try:
                if lp.endswith(".gz"):
                    with gzip.open(lp, "rb") as f:
                        tekst = f.read(16 * 1024 * 1024).decode("utf-8", "replace")
                else:
                    tekst = czytaj_tekst(lp, 16 * 1024 * 1024) or ""
            except (OSError, EOFError, gzip.BadGzipFile if hasattr(gzip, "BadGzipFile") else OSError):
                continue
            w.info("   %s (%s, %d linii)" % (skroc(lp), czas(mtime(lp) or 0), tekst.count("\n")))
            if os.path.basename(lp) == "latest.log":
                ctx.setdefault("latest_logi", []).append(lp)
            licznik = 0
            widziane = ctx.setdefault("widziane_logi", set())
            wejscia = 0
            for linia in tekst.splitlines():
                m_wej = re.search(r"^\[?([\d:\-T. ]+)\]?.*Connecting to ([^,\s]+), (\d+)", linia)
                if m_wej and wejscia < 15:
                    wejscia += 1
                    w.info("      wejście na serwer: %s%s (%s, %s)" % (m_wej.group(2), (":" + m_wej.group(3)) if m_wej.group(3) else "",
                                                                    os.path.basename(lp), m_wej.group(1).strip()))
                if re.search(r"(ClassNotFoundException|was not found|Error loading class|Could not find|missing)", linia):
                    continue
                klucz = re.sub(r"^\s*(\[[^\]]*\]\s*)+", "", linia)[:300]
                if klucz in widziane:
                    continue
                # mody wypisywane przy starcie (Fabric/Forge), nazwy klientów, wejścia na serwery
                if len(linia) > 600:
                    linia = linia[:600]
                t = sig.nazwa_mocna(linia, kontekst_mc=bool(re.search(r"(mod|loading|client|\.jar|- )", linia, re.I)))
                if (t or (re.search(r"(mod|loading|\.jar)", linia, re.I) and sig.nazwa_slaba(linia))) and "[CHAT]" not in linia:
                    widziane.add(klucz)
                if t and "[CHAT]" not in linia:
                    w.znalezisko(MOCNE, "%s: „%s” (pasuje do „%s”)" % (os.path.basename(lp), linia.strip()[:220], t))
                    licznik += 1
                elif "[CHAT]" not in linia:
                    s = sig.nazwa_slaba(linia) if re.search(r"(mod|loading|\.jar)", linia, re.I) else None
                    if s:
                        w.znalezisko(SLABE, "%s: „%s” (pasuje do „%s”)" % (os.path.basename(lp), linia.strip()[:220], s))
                        licznik += 1
                if licznik > 40:
                    w.info("      … (więcej trafień w tym pliku pominięto)")
                    break


# ---------------------------------------------------------------------------
# Czas działania systemu i czyszczenie śladów
# ---------------------------------------------------------------------------

def czas_dzialania():
    if IS_WIN:
        try:
            import ctypes
            f = ctypes.windll.kernel32.GetTickCount64
            f.restype = ctypes.c_ulonglong
            return f() / 1000.0
        except (AttributeError, OSError):
            return None
    if IS_LINUX:
        try:
            return float(open("/proc/uptime").read().split()[0])
        except (OSError, ValueError, IndexError):
            return None
    wyj = uruchom(["sysctl", "-n", "kern.boottime"], timeout=5)
    if wyj:
        m = re.search(r"sec\s*=\s*(\d+)", wyj)
        if m:
            return teraz() - int(m.group(1))
    return None


def sprawdz_czyszczenie(ctx, w):
    up = czas_dzialania()
    if up is None:
        w.brak("Nie udało się odczytać czasu działania systemu.")
    else:
        w.mialo_dane = True
        w.info("System działa od: %s (uruchomiony %s)" % (dlugosc(up), czas(teraz() - up)))
        if up < 10 * 60:
            w.znalezisko(MOCNE, "Komputer został uruchomiony zaledwie %s temu — restart tuż przed sprawdzaniem czyści pamięć i część śladów." % dlugosc(up))
        elif up < 30 * 60:
            w.znalezisko(SLABE, "Komputer działa dopiero %s — zapytaj, dlaczego był restartowany." % dlugosc(up))

    for p in ctx.get("klienci", []) or []:
        if p.start:
            w.info("Klient Minecrafta PID %d działa od %s (%s)" % (p.pid, czas(p.start), ile_temu(p.start)))
            if teraz() - p.start < 3 * 60:
                w.znalezisko(SLABE, "Gra (PID %d) została uruchomiona mniej niż 3 minuty temu — mogła zostać zrestartowana przed sprawdzaniem." % p.pid)

    # Historia powłoki: pusta / brak / świeżo zmieniona
    hist = ctx.get("historia")
    if hist is None:
        hist = {}
    powloka = os.path.basename(os.environ.get("SHELL", ""))
    glowna = {"bash": HOME / ".bash_history", "zsh": HOME / ".zsh_history",
              "fish": HOME / ".local" / "share" / "fish" / "fish_history"}.get(powloka)
    if glowna is not None:
        w.mialo_dane = True
        if not glowna.exists():
            if not (IS_MAC and (HOME / ".zsh_sessions").is_dir()):
                w.znalezisko(SLABE, "Brak pliku historii powłoki %s (%s) — mogła zostać usunięta albo nigdy nie używano terminala." % (skroc(glowna), powloka))
        else:
            try:
                st = glowna.stat()
                if st.st_size == 0:
                    w.znalezisko(MOCNE, "Historia powłoki %s jest PUSTA (zmieniona %s) — wygląda na wyczyszczoną." % (skroc(glowna), czas(st.st_mtime)))
                elif st.st_size < 200:
                    w.znalezisko(SLABE, "Historia powłoki %s jest prawie pusta (%d bajtów)." % (skroc(glowna), st.st_size))
                w.info("Historia %s: %d bajtów, zmieniona %s" % (skroc(glowna), st.st_size, czas(st.st_mtime)))
            except OSError:
                pass
    if Path("/dev/null").exists():
        for p in (HOME / ".bash_history", HOME / ".zsh_history"):
            try:
                if p.is_symlink() and os.readlink(str(p)) == "/dev/null":
                    w.znalezisko(MOCNE, "%s jest przekierowany do /dev/null — historia celowo wyłączona." % skroc(p))
            except OSError:
                pass

    # Ostatnio używane (Linux)
    if IS_LINUX:
        xbel = Path(os.environ.get("XDG_DATA_HOME", HOME / ".local" / "share")) / "recently-used.xbel"
        if xbel.exists():
            w.mialo_dane = True
            st = xbel.stat()
            if st.st_size < 150:
                w.znalezisko(SLABE, "Lista ostatnio używanych plików (recently-used.xbel) jest pusta — mogła zostać wyczyszczona (%s)." % czas(st.st_mtime))

    # Kosz świeżo opróżniony
    if IS_LINUX:
        kosz = Path(os.environ.get("XDG_DATA_HOME", HOME / ".local" / "share")) / "Trash"
        pliki = kosz / "files"
        if pliki.is_dir():
            w.mialo_dane = True
            try:
                pusty = not any(os.scandir(pliki))
                mt = mtime(pliki) or 0
                if pusty and teraz() - mt < 2 * 3600:
                    w.znalezisko(SLABE, "Kosz jest pusty i był opróżniany %s (%s)." % (ile_temu(mt), czas(mt)))
                elif pusty:
                    w.info("Kosz pusty (ostatnia zmiana %s)." % czas(mt))
            except OSError:
                pass

    if IS_WIN:
        w.info("Uwaga: na Windowsie czas działania nie zeruje się przy „Zamknij” z szybkim uruchamianiem — tylko przy „Uruchom ponownie”.")
        ps_hist = APPDATA / "Microsoft" / "Windows" / "PowerShell" / "PSReadLine" / "ConsoleHost_history.txt"
        if ps_hist.parent.is_dir():
            w.mialo_dane = True
            if not ps_hist.exists():
                w.znalezisko(SLABE, "Brak historii PowerShell, choć folder PSReadLine istnieje — mogła zostać usunięta.")
            elif ps_hist.stat().st_size == 0:
                w.znalezisko(MOCNE, "Historia PowerShell jest PUSTA (zmieniona %s) — wygląda na wyczyszczoną." % czas(mtime(ps_hist) or 0))
        recent = APPDATA / "Microsoft" / "Windows" / "Recent"
        try:
            n = sum(1 for e in os.scandir(recent) if e.name.lower().endswith(".lnk"))
            w.mialo_dane = True
            if n < 5:
                w.znalezisko(SLABE, "Folder Ostatnie elementy ma tylko %d wpisów — mógł zostać wyczyszczony (%s)." % (n, czas(mtime(recent) or 0)))
        except OSError:
            pass
        pf = ctx.get("prefetch")
        if pf and pf[0] < 20:
            w.znalezisko(MOCNE, "Prefetch ma tylko %d wpisów — wygląda na wyczyszczony." % pf[0])
        kosz = kosz_windows()
        if not kosz:
            w.info("Kosz Windows jest pusty (albo brak dostępu).")

    # Logi Minecrafta: świeżo zmienione / brak / skasowane starsze
    for opis, kat in katalogi_gry():
        for logs in [kat / "logs"] + list(kat.glob("instances/*/.minecraft/logs")) + list(kat.glob("instances/*/minecraft/logs")) \
                + list(kat.glob("profiles/*/logs")) + list(kat.glob("Instances/*/logs")):
            if not logs.is_dir():
                continue
            w.mialo_dane = True
            try:
                wpisy = [e for e in os.scandir(logs) if e.is_file()]
            except OSError:
                continue
            gz = [e for e in wpisy if e.name.endswith(".log.gz")]
            latest = logs / "latest.log"
            mt_kat = mtime(logs) or 0
            w.info("Logi %s: %d plików (.gz: %d), folder zmieniony %s" % (skroc(logs), len(wpisy), len(gz), czas(mt_kat)))
            if not latest.exists() and gz:
                w.znalezisko(SLABE, "Brak latest.log w %s, choć są starsze logi — mógł zostać usunięty." % skroc(logs))
            if latest.exists():
                try:
                    st = latest.stat()
                    if st.st_size < 500:
                        w.znalezisko(SLABE, "%s jest prawie pusty (%d bajtów)." % (skroc(latest), st.st_size))
                except OSError:
                    pass
            # folder zmieniony później niż jakikolwiek plik => coś usunięto
            najnowszy = max([e.stat().st_mtime for e in wpisy] or [0])
            if mt_kat > najnowszy + 120 and teraz() - mt_kat < DOBA:
                w.znalezisko(SLABE, "Z folderu %s coś usunięto %s (%s)." % (skroc(logs), ile_temu(mt_kat), czas(mt_kat)))

    # macOS: Unified Log / historia zainstalowanych
    if IS_MAC:
        w.info("macOS: nie sprawdzono dziennika systemowego (log show) — wymaga uprawnień administratora i trwa długo.")


# ---------------------------------------------------------------------------
# Windows: BAM, dziennik NTFS (USN), zrzuty awarii, WER, Oracle .oracle_jre_usage
# ---------------------------------------------------------------------------

def jest_admin():
    if IS_WIN:
        try:
            import ctypes
            return bool(ctypes.windll.shell32.IsUserAnAdmin())
        except (AttributeError, OSError):
            return False
    return hasattr(os, "geteuid") and os.geteuid() == 0


def filetime(ft):
    return ft / 1e7 - 11644473600


def mapa_urzadzen():
    """\\Device\\HarddiskVolumeN -> C: (do ścieżek z BAM)."""
    mapa = {}
    try:
        import ctypes
        bufor = ctypes.create_unicode_buffer(1024)
        for litera in "CDEFGHIJ":
            if ctypes.windll.kernel32.QueryDosDeviceW(litera + ":", bufor, 1024):
                mapa[bufor.value.lower()] = litera + ":"
    except (AttributeError, OSError):
        pass
    return mapa


def wpisy_bam():
    """Lista (ścieżka, czas_ostatniego_uruchomienia) z rejestru BAM. None = brak dostępu."""
    import winreg
    import struct
    wynik, dostep = [], False
    mapa = mapa_urzadzen()
    for klucz in (r"SYSTEM\CurrentControlSet\Services\bam\State\UserSettings",
                  r"SYSTEM\CurrentControlSet\Services\bam\UserSettings"):
        try:
            k = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, klucz)
        except OSError:
            continue
        dostep = True
        i = 0
        while True:
            try:
                sid = winreg.EnumKey(k, i)
            except OSError:
                break
            i += 1
            try:
                ks = winreg.OpenKey(k, sid)
            except OSError:
                continue
            j = 0
            while True:
                try:
                    nazwa, dane, typ = winreg.EnumValue(ks, j)
                except OSError:
                    break
                j += 1
                if typ != winreg.REG_BINARY or not isinstance(dane, bytes) or len(dane) < 8:
                    continue
                sciezka = nazwa
                for dev, lit in mapa.items():
                    if sciezka.lower().startswith(dev + "\\"):
                        sciezka = lit + sciezka[len(dev):]
                        break
                wynik.append((sciezka, filetime(struct.unpack_from("<q", dane, 0)[0])))
    return wynik if dostep else None


def sprawdz_windows_slady(ctx, w):
    """Dopisywane do „Historia uruchomień i logi” na Windowsie."""
    sig = ctx["sig"]
    tmp_rx = TYMCZASOWE_RX % re.escape(ukosniki(HOME).lower())

    # BAM — programy uruchamiane przez użytkownika (ścieżka + czas)
    try:
        bam = wpisy_bam()
    except ImportError:
        bam = None
    if bam is None:
        w.brak("BAM (rejestr uruchomionych programów) wymaga uruchomienia jako administrator.")
    else:
        w.mialo_dane = True
        w.info("")
        w.info("BAM: %d uruchomionych programów" % len(bam))
        for sciezka, kiedy in sorted(bam, key=lambda x: -x[1]):
            nazwa = os.path.basename(sciezka.replace("\\", "/"))
            t = sig.proces(nazwa) or sig.nazwa_mocna(nazwa, kontekst_mc=nazwa.lower().endswith((".exe", ".jar")))
            istnieje = os.path.exists(sciezka) if re.match(r"^[A-Za-z]:\\", sciezka) else None
            if t:
                w.znalezisko(MOCNE, "BAM: uruchamiano %s (pasuje do „%s”, %s)%s" % (
                    sciezka, t, czas(kiedy), "" if istnieje is not False else " — PLIKU JUŻ NIE MA"))
            elif teraz() - kiedy < 3 * DOBA:
                if istnieje is False and nazwa.lower().endswith(".exe"):
                    w.znalezisko(SLABE, "BAM: niedawno uruchomiony program, którego już nie ma: %s (%s)" % (sciezka, czas(kiedy)))
                elif re.match(tmp_rx, ukosniki(sciezka).lower()):
                    w.info("   uruchomiony z Pobranych/Temp: %s (%s)" % (sciezka, czas(kiedy)))

    # Zrzuty awarii i raporty WER (wstrzyknięty cheat często wywala javaw.exe)
    miejsca = [LOCALAPPDATA / "CrashDumps",
               Path(os.environ.get("ProgramData", "C:\\ProgramData")) / "Microsoft" / "Windows" / "WER" / "ReportArchive",
               Path(os.environ.get("ProgramData", "C:\\ProgramData")) / "Microsoft" / "Windows" / "WER" / "ReportQueue",
               LOCALAPPDATA / "Microsoft" / "Windows" / "WER" / "ReportArchive"]
    for m in miejsca:
        try:
            wpisy = list(os.scandir(m))
        except OSError:
            continue
        w.mialo_dane = True
        w.info("%s: %d wpisów" % (m, len(wpisy)))
        for e in wpisy:
            try:
                kiedy = e.stat().st_mtime
            except OSError:
                continue
            nl = e.name.lower()
            t = sig.proces(e.name) or sig.nazwa_mocna(e.name, kontekst_mc=True)
            if t:
                w.znalezisko(MOCNE, "Raport awarii %s pasuje do „%s” (%s)" % (e.name, t, czas(kiedy)))
            elif ("javaw" in nl or "java.exe" in nl or "minecraft" in nl) and teraz() - kiedy < 7 * DOBA:
                w.znalezisko(SLABE, "Awaria gry (Javy) %s — %s. Wstrzyknięte cheaty często wywołują crash; zapytaj gracza." % (e.name, czas(kiedy)))

    # Oracle Java: .oracle_jre_usage — które Javy uruchamiano i kiedy
    oracle = Path(os.environ.get("ProgramData", "C:\\ProgramData")) / "Oracle" / "Java" / ".oracle_jre_usage"
    try:
        pliki = list(os.scandir(oracle))
        w.mialo_dane = True
        w.info("%s: %d wpisów" % (oracle, len(pliki)))
        for e in pliki:
            tekst = czytaj_tekst(e.path, 4096) or ""
            sciezka = tekst.splitlines()[0].strip() if tekst.strip() else e.name
            try:
                kiedy = czas(e.stat().st_mtime)
            except OSError:
                kiedy = "?"
            w.info("   Java: %s (ostatnio %s)" % (sciezka, kiedy))
            if re.match(tmp_rx, ukosniki(sciezka).lower()):
                w.znalezisko(SLABE, "Java uruchamiana z Pobranych/Temp: %s (%s)" % (sciezka, kiedy))
    except OSError:
        pass


def sprawdz_usn(ctx, w):
    """Windows: dziennik zmian NTFS (USN) — usunięte/przemianowane .jar, .exe, .pf itd. Wymaga administratora."""
    sig = ctx["sig"]
    if not jest_admin():
        w.brak("Dziennik NTFS (USN) wymaga uruchomienia jako administrator.")
        return
    dysk = (os.environ.get("SystemDrive") or "C:").rstrip("\\")
    try:
        proc = subprocess.Popen(["fsutil", "usn", "readjournal", dysk, "csv"], stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, creationflags=0x08000000)
    except OSError as e:
        w.brak("Nie udało się uruchomić fsutil: %s" % e)
        return
    import csv
    import io
    start = teraz()
    linie = 0
    usuniete_jar, usuniete_pf, przemianowane = [], 0, []
    rozsz = (".jar", ".exe", ".dll", ".zip", ".rar", ".7z", ".config", ".version", ".timestamp")
    czytnik = csv.reader(io.TextIOWrapper(proc.stdout, encoding="utf-8", errors="replace"))
    przerwano = False
    try:
        for wiersz in czytnik:
            linie += 1
            if linie % 50000 == 0 and teraz() - start > 240:
                przerwano = True
                break
            if len(wiersz) < 6:
                continue
            nazwa = wiersz[1].strip()
            nl = nazwa.lower()
            try:
                powod = int(wiersz[3].strip(), 16)
            except ValueError:
                continue  # nagłówek
            kiedy = wiersz[5].strip()
            usuniecie = bool(powod & 0x200)
            zmiana_nazwy = bool(powod & 0x3000)
            if not (nl.endswith(rozsz) or nl.endswith(".pf") or "fabric" in nl):
                t = sig.nazwa_mocna(nazwa) if (usuniecie or zmiana_nazwy) else None
                if t:
                    w.znalezisko(MOCNE, "Dziennik NTFS: %s „%s” (pasuje do „%s”, %s)" % (
                        "usunięto" if usuniecie else "zmiana nazwy", nazwa, t, kiedy))
                continue
            t = sig.nazwa_mocna(nazwa, kontekst_mc=True)
            if t:
                w.znalezisko(MOCNE, "Dziennik NTFS: %s „%s” (pasuje do „%s”, %s)" % (
                    "usunięto" if usuniecie else ("zmiana nazwy" if zmiana_nazwy else "zmiana"), nazwa, t, kiedy))
            elif usuniecie and nl.endswith(".pf"):
                usuniete_pf += 1
            elif usuniecie and nl.endswith(".jar"):
                usuniete_jar.append((nazwa, kiedy))
            elif zmiana_nazwy and nl.endswith((".jar", ".exe")):
                przemianowane.append((nazwa, kiedy))
    finally:
        try:
            proc.kill()
        except OSError:
            pass
    if linie == 0:
        w.brak("fsutil nie zwrócił dziennika NTFS (brak uprawnień albo dziennik wyłączony).")
        if not w.znaleziska:
            w.znalezisko(SLABE, "Nie da się odczytać dziennika NTFS na %s — mógł zostać usunięty (fsutil usn deletejournal)." % dysk)
        return
    w.mialo_dane = True
    w.info("Dziennik NTFS %s: przeczytano %d wpisów%s" % (dysk, linie, " (przerwano: limit czasu)" if przerwano else ""))
    if linie < 5000 and not przerwano:
        w.znalezisko(SLABE, "Dziennik NTFS jest bardzo krótki (%d wpisów) — mógł zostać niedawno wyczyszczony." % linie)
    if usuniete_pf > 20:
        w.znalezisko(MOCNE, "Dziennik NTFS: usunięto %d plików Prefetch (.pf) — czyszczenie śladów uruchomień." % usuniete_pf)
    elif usuniete_pf:
        w.info("Usunięte pliki .pf: %d (Windows sam czyści stare wpisy — kilka to normalne)" % usuniete_pf)
    for nazwa, kiedy in usuniete_jar[-30:]:
        w.znalezisko(SLABE, "Dziennik NTFS: usunięto plik .jar „%s” (%s)" % (nazwa, kiedy))
    if len(usuniete_jar) > 30:
        w.info("… oraz %d starszych usuniętych .jar" % (len(usuniete_jar) - 30))
    for nazwa, kiedy in przemianowane[-20:]:
        w.info("   zmiana nazwy: %s (%s)" % (nazwa, kiedy))


# ---------------------------------------------------------------------------
# Skan całości
# ---------------------------------------------------------------------------

SPRAWDZENIA = [
    ("procesy", "Procesy Javy / Minecrafta",
     "Działające procesy Javy i ich argumenty (-javaagent, nietypowe .jar), wstrzykiwane biblioteki "
     "(LD_PRELOAD / DYLD_INSERT_LIBRARIES), pliki załadowane przez grę, autoclickery i edytory pamięci.",
     sprawdz_procesy),
    ("pamiec", "Pamięć gry (doomsday strings)",
     "Przeszukanie pamięci procesu Minecrafta pod kątem ciągów znaków zostawianych przez znane cheaty.",
     sprawdz_pamiec),
    ("minecraft", "Folder .minecraft i launchery",
     "Mody, wersje gry i paczki zasobów w .minecraft oraz w launcherach (Prism, MultiMC, TLauncher, Lunar, "
     "Feather, Badlion, CurseForge, Modrinth…): nazwy, zawartość i hashe plików, ostatnio zmienione/usunięte jary.",
     sprawdz_minecraft),
    ("pliki", "Pobrane, Kosz, pliki tymczasowe",
     "Pliki cheatów w Pobranych, na Pulpicie, w Koszu i katalogach tymczasowych, niedawno usunięte pliki .jar.",
     sprawdz_pliki),
    ("historia", "Historia uruchomień i logi",
     "Historia poleceń w terminalu, ostatnio używane pliki, (macOS) ostatnie elementy i baza pobranych plików, "
     "logi gry i launcherów.",
     sprawdz_historie),
    ("czyszczenie", "Czas działania i czyszczenie śladów",
     "Czas od uruchomienia komputera i gry oraz oznaki świeżego czyszczenia: pusta historia, opróżniony kosz, "
     "skasowane logi.",
     sprawdz_czyszczenie),
]


def suma_programu():
    try:
        plik = sys.executable if getattr(sys, "frozen", False) else __file__
        return hashlib.sha256(Path(plik).read_bytes()).hexdigest()[:16]
    except OSError:
        return "?"


def info_systemu():
    if IS_MAC:
        system = "macOS " + platform.mac_ver()[0]
    elif IS_WIN:
        system = "Windows %s (%s)" % (platform.release(), platform.version())
    else:
        system = platform.platform()
        try:
            for linia in open("/etc/os-release"):
                if linia.startswith("PRETTY_NAME="):
                    system = linia.split("=", 1)[1].strip().strip('"') + " (" + platform.release() + ")"
        except OSError:
            pass
    try:
        user = getpass.getuser()
    except Exception:
        user = "?"
    return {
        "system": system,
        "komputer": socket.gethostname(),
        "uzytkownik": user,
        "root": hasattr(os, "geteuid") and os.geteuid() == 0,
        "python": platform.python_version(),
    }


class Skan:
    def __init__(self):
        self.wyniki = []
        self.start = None
        self.koniec = None
        self.sig = None
        self.system = info_systemu()

    def wykonaj(self, postep=None):
        self.start = teraz()
        self.sig = Sygnatury()
        ctx = {"sig": self.sig}
        self.wyniki = []
        for ident, nazwa, opis, funkcja in SPRAWDZENIA:
            w = Wynik(ident, nazwa, opis)
            if postep:
                postep(nazwa, w)
            t0 = teraz()
            try:
                funkcja(ctx, w)
            except Exception as e:  # sprawdzenie nie może wywrócić całego skanu
                w.brak("Błąd wewnętrzny sprawdzenia: %s: %s" % (e.__class__.__name__, e))
            w.czas = teraz() - t0
            w.zakoncz()
            self.wyniki.append(w)
            if postep:
                postep(None, w)
        self.koniec = teraz()
        return self

    def licz(self):
        c = {OK: 0, PODEJRZANE: 0, BRAK: 0}
        for w in self.wyniki:
            c[w.status] += 1
        mocne = sum(1 for w in self.wyniki for p, _ in w.znaleziska if p == MOCNE)
        slabe = sum(1 for w in self.wyniki for p, _ in w.znaleziska if p == SLABE)
        return c, mocne, slabe

    def werdykt(self):
        c, mocne, slabe = self.licz()
        if mocne:
            return "PODEJRZANE — %d mocnych znalezisk, %d do sprawdzenia" % (mocne, slabe)
        if slabe:
            return "DO SPRAWDZENIA — %d znalezisk wymaga oceny admina" % slabe
        if c[BRAK]:
            return "BRAK ZNALEZISK — ale %d sprawdzeń nie miało danych" % c[BRAK]
        return "CZYSTO — nic podejrzanego nie znaleziono"

    def naglowek(self):
        s = self.system
        up = czas_dzialania()
        return [
            "%s %s — raport ze sprawdzania" % (NAZWA, WERSJA),
            "Data skanu:      %s (trwał %.1f s)" % (czas(self.start), (self.koniec or teraz()) - self.start),
            "Komputer:        %s, użytkownik %s%s" % (s["komputer"], s["uzytkownik"], " (root)" if s["root"] else ""),
            "System:          %s, Python %s" % (s["system"], s["python"]),
            "Czas działania:  %s" % (dlugosc(up) if up is not None else "?"),
            "Suma programu:   %s   sygnatury: %s (%s)" % (suma_programu(), self.sig.suma if self.sig else "?",
                                                         "plik" if self.sig and self.sig.zrodlo != "wbudowane" else "wbudowane"),
        ]

    def tekst(self):
        linie = self.naglowek()
        linie += ["", "WYNIK: " + self.werdykt(), ""]
        for w in self.wyniki:
            linie.append("[%-11s] %s" % (w.status, w.nazwa))
        for w in self.wyniki:
            linie += ["", "=" * 78, "%s — %s" % (w.nazwa, w.status), "=" * 78, w.opis, w.podsumowanie, ""]
            if w.znaleziska:
                linie.append("ZNALEZISKA:")
                for p, t in w.znaleziska:
                    linie.append("  [%s] %s" % (p.upper(), t))
                linie.append("")
            if w.brak_danych:
                linie.append("NIE SPRAWDZONO:")
                for t in w.brak_danych:
                    linie.append("  - " + t)
                linie.append("")
            if w.szczegoly:
                linie.append("SZCZEGÓŁY:")
                linie += ["  " + t if t else "" for t in w.szczegoly]
        linie += ["", "-" * 78, UWAGI_KONCOWE]
        return "\n".join(linie) + "\n"

    def json(self):
        c, mocne, slabe = self.licz()
        return json.dumps({
            "narzedzie": NAZWA, "wersja": WERSJA, "suma_programu": suma_programu(),
            "sygnatury": {"suma": self.sig.suma, "zrodlo": self.sig.zrodlo},
            "data": czas(self.start), "czas_skanu_s": round((self.koniec or teraz()) - self.start, 1),
            "system": self.system, "czas_dzialania_s": czas_dzialania(),
            "werdykt": self.werdykt(), "mocne": mocne, "do_sprawdzenia": slabe,
            "sprawdzenia": [w.jako_slownik() for w in self.wyniki],
        }, ensure_ascii=False, indent=2)

    def zapisz(self, sciezka):
        sciezka = str(sciezka)
        dane = self.json() if sciezka.lower().endswith(".json") else self.tekst()
        with open(sciezka, "w", encoding="utf-8") as f:
            f.write(dane)


UWAGI_KONCOWE = (
    "Ważne: wynik jest wskazówką dla administracji, a nie wyrokiem. Brak znalezisk NIE oznacza, że\n"
    "komputer jest czysty (nowe/nieznane cheaty, przemianowane pliki, inne konto systemowe, maszyna\n"
    "wirtualna, drugi komputer). Pojedyncze trafienie „do sprawdzenia” może być fałszywym alarmem —\n"
    "zawsze obejrzyj plik/ścieżkę razem z graczem."
)

INFO_DLA_GRACZA = """Ten program pomaga administracji MiloSMP sprawdzić, czy na Twoim komputerze nie ma cheatów do Minecrafta.

Co zostanie sprawdzone:
  1. Działające programy Javy/Minecrafta i ich ustawienia uruchomienia (np. wstrzykiwane biblioteki, agenci Javy), autoclickery.
  2. Pamięć działającej gry — szukanie napisów zostawianych przez znane cheaty (Linux/Windows; na Linuksie może zapytać o hasło sudo).
  3. Folder .minecraft i launchery (Prism, MultiMC, TLauncher, Lunar, Feather, Badlion, CurseForge, Modrinth…): mody, wersje, paczki zasobów.
  4. Pobrane, Pulpit, Kosz i katalogi tymczasowe — tylko nazwy plików i zawartość plików .jar.
  5. Historia poleceń terminala/PowerShell, lista ostatnio otwieranych plików, (Windows) Prefetch i logi gry — pod kątem nazw cheatów.
  6. Czas działania komputera i oznaki świeżego czyszczenia śladów.

Czego program NIE robi:
  • niczego nie usuwa ani nie zmienia,
  • niczego nie wysyła przez internet (działa bez sieci),
  • nie czyta haseł, wiadomości ani zdjęć — tylko nazwy plików, mody i logi gry.

Wynik zobaczysz na ekranie razem z administratorem. Raport do pliku zapiszesz tylko, jeśli klikniesz „Zapisz raport”.
Uruchomienie programu jest dobrowolne. Możesz w każdej chwili go zamknąć."""


# ---------------------------------------------------------------------------
# Tryb tekstowy
# ---------------------------------------------------------------------------

def tryb_tekstowy(sciezka_raportu=None):
    print(NAZWA, WERSJA)
    print()
    print(INFO_DLA_GRACZA)
    print()

    def postep(nazwa, w):
        if nazwa:
            print("… %s" % nazwa, flush=True)
        else:
            print("   [%s] %s (%.1f s)" % (w.status, w.podsumowanie, w.czas), flush=True)

    skan = Skan().wykonaj(postep)
    print()
    print(skan.tekst())
    if sciezka_raportu:
        skan.zapisz(sciezka_raportu)
        print("Raport zapisano: %s" % sciezka_raportu)
    return skan


# ---------------------------------------------------------------------------
# Okienko (Tkinter)
# ---------------------------------------------------------------------------

KOLORY = {
    "tlo": "#0a0f1f", "panel": "#111a33", "panel2": "#18234a", "akcent": "#55e6ff",
    "tekst": "#eef3ff", "szary": "#8c98bd", "ok": "#4ade80", "podejrzane": "#ff5c7a",
    "brak": "#ffd166", "zaznaczenie": "#1f3a66",
}
KOLOR_STATUSU = {OK: "ok", PODEJRZANE: "podejrzane", BRAK: "brak"}
IKONA_STATUSU = {OK: "✔", PODEJRZANE: "✖", BRAK: "?"}


def tryb_okienkowy():
    import tkinter as tk
    from tkinter import filedialog, font as tkfont, messagebox

    root = tk.Tk()
    root.title("%s %s" % (NAZWA, WERSJA))
    root.configure(bg=KOLORY["tlo"])
    root.geometry("1180x760")
    root.minsize(900, 560)

    rodzina = "Helvetica" if IS_MAC else ("Segoe UI" if IS_WIN else tkfont.nametofont("TkDefaultFont").actual("family"))
    mono = tkfont.nametofont("TkFixedFont").actual("family")
    F = lambda r, b=False: (rodzina, r, "bold" if b else "normal")
    FM = (mono, 10 if not IS_MAC else 12)

    logo = None
    try:
        logo = tk.PhotoImage(file=str(TU / "logo.png"))
        root.iconphoto(True, logo)
    except Exception:
        logo = None

    stan = {"skan": None, "watek": None, "kolejka": [], "wybrany": 0}

    # Nagłówek
    gora = tk.Frame(root, bg=KOLORY["tlo"])
    gora.pack(fill="x", padx=16, pady=(14, 6))
    if logo is not None:
        tk.Label(gora, image=logo, bg=KOLORY["tlo"]).pack(side="left", padx=(0, 12))
    tytul = tk.Frame(gora, bg=KOLORY["tlo"])
    tytul.pack(side="left", fill="x", expand=True)
    tk.Label(tytul, text="Sprawdzarka MiloSMP", font=F(20, True), fg=KOLORY["akcent"],
             bg=KOLORY["tlo"]).pack(anchor="w")
    podtytul = tk.Label(tytul, text="Sprawdzanie gracza — Linux / macOS / Windows • tylko odczyt, bez internetu",
                        font=F(10), fg=KOLORY["szary"], bg=KOLORY["tlo"])
    podtytul.pack(anchor="w")

    podsum = tk.Frame(root, bg=KOLORY["panel"], highlightthickness=1, highlightbackground=KOLORY["panel2"])
    podsum.pack(fill="x", padx=16, pady=(4, 8))
    werdykt = tk.Label(podsum, text="Skan jeszcze nie został uruchomiony.", font=F(14, True),
                       fg=KOLORY["tekst"], bg=KOLORY["panel"], anchor="w", justify="left")
    werdykt.pack(fill="x", padx=14, pady=(10, 2))
    meta = tk.Label(podsum, text="", font=F(9), fg=KOLORY["szary"], bg=KOLORY["panel"], anchor="w", justify="left")
    meta.pack(fill="x", padx=14, pady=(0, 10))

    # Ekran startowy
    start = tk.Frame(root, bg=KOLORY["tlo"])
    txt_info = tk.Text(start, wrap="word", bg=KOLORY["panel"], fg=KOLORY["tekst"], font=F(11),
                       relief="flat", padx=18, pady=14, highlightthickness=0, height=20)
    txt_info.insert("1.0", INFO_DLA_GRACZA)
    txt_info.configure(state="disabled")
    txt_info.pack(fill="both", expand=True, padx=16, pady=(0, 10))

    def przycisk(rodzic, tekst, cmd, glowny=False):
        b = tk.Button(rodzic, text=tekst, command=cmd, font=F(11, True),
                      bg=KOLORY["akcent"] if glowny else KOLORY["panel2"],
                      fg=KOLORY["tlo"] if glowny else KOLORY["tekst"],
                      activebackground="#9ff1ff" if glowny else KOLORY["zaznaczenie"],
                      activeforeground=KOLORY["tlo"] if glowny else KOLORY["tekst"],
                      relief="flat", bd=0, padx=18, pady=8, cursor="hand2",
                      highlightthickness=0, disabledforeground=KOLORY["szary"])
        return b

    przyc_start = tk.Frame(start, bg=KOLORY["tlo"])
    przyc_start.pack(fill="x", padx=16, pady=(0, 14))

    # Główny widok
    glowny = tk.Frame(root, bg=KOLORY["tlo"])
    lewa = tk.Frame(glowny, bg=KOLORY["panel"], width=330)
    lewa.pack(side="left", fill="y", padx=(16, 8), pady=(0, 8))
    lewa.pack_propagate(False)
    tk.Label(lewa, text="SPRAWDZENIA", font=F(9, True), fg=KOLORY["szary"], bg=KOLORY["panel"]).pack(anchor="w", padx=12, pady=(10, 4))
    lista = tk.Listbox(lewa, bg=KOLORY["panel"], fg=KOLORY["tekst"], font=F(11), relief="flat",
                       highlightthickness=0, selectbackground=KOLORY["zaznaczenie"],
                       selectforeground=KOLORY["tekst"], activestyle="none", bd=0, exportselection=False)
    lista.pack(fill="both", expand=True, padx=6, pady=(0, 8))

    prawa = tk.Frame(glowny, bg=KOLORY["panel"])
    prawa.pack(side="left", fill="both", expand=True, padx=(8, 16), pady=(0, 8))
    szczeg = tk.Text(prawa, wrap="word", bg=KOLORY["panel"], fg=KOLORY["tekst"], font=FM, relief="flat",
                     padx=14, pady=12, highlightthickness=0, insertbackground=KOLORY["akcent"])
    pasek = tk.Scrollbar(prawa, command=szczeg.yview, bg=KOLORY["panel2"], troughcolor=KOLORY["panel"],
                         relief="flat", bd=0, highlightthickness=0)
    szczeg.configure(yscrollcommand=pasek.set)
    pasek.pack(side="right", fill="y")
    szczeg.pack(side="left", fill="both", expand=True)
    szczeg.tag_configure("tytul", font=F(15, True), foreground=KOLORY["akcent"], spacing3=4)
    szczeg.tag_configure("opis", font=F(10), foreground=KOLORY["szary"], spacing3=8)
    szczeg.tag_configure("naglowek", font=F(11, True), foreground=KOLORY["tekst"], spacing1=10, spacing3=4)
    szczeg.tag_configure("ok", foreground=KOLORY["ok"], font=F(12, True))
    szczeg.tag_configure("podejrzane", foreground=KOLORY["podejrzane"], font=F(12, True))
    szczeg.tag_configure("brak", foreground=KOLORY["brak"], font=F(12, True))
    szczeg.tag_configure("mocne", foreground=KOLORY["podejrzane"], lmargin2=24)
    szczeg.tag_configure("slabe", foreground=KOLORY["brak"], lmargin2=24)
    szczeg.tag_configure("bd", foreground=KOLORY["brak"], lmargin2=24)
    szczeg.tag_configure("info", foreground=KOLORY["tekst"])
    szczeg.tag_configure("szary", foreground=KOLORY["szary"])

    dol = tk.Frame(root, bg=KOLORY["tlo"])
    status = tk.Label(dol, text="", font=F(10), fg=KOLORY["szary"], bg=KOLORY["tlo"], anchor="w")

    def pokaz(idx):
        skan = stan["skan"]
        szczeg.configure(state="normal")
        szczeg.delete("1.0", "end")
        if not skan or idx >= len(skan.wyniki):
            # podgląd trwającego skanu
            szczeg.insert("end", "Trwa skanowanie…\n", "tytul")
            szczeg.insert("end", "To może potrwać do kilku minut (pamięć gry, duże foldery modów).\n", "opis")
            szczeg.configure(state="disabled")
            return
        w = skan.wyniki[idx]
        szczeg.insert("end", w.nazwa + "\n", "tytul")
        szczeg.insert("end", w.opis + "\n", "opis")
        szczeg.insert("end", "%s  %s\n" % (IKONA_STATUSU[w.status], w.status), KOLOR_STATUSU[w.status])
        szczeg.insert("end", w.podsumowanie + "  (%.1f s)\n" % w.czas, "szary")
        if w.znaleziska:
            szczeg.insert("end", "Znaleziska\n", "naglowek")
            for p, t in w.znaleziska:
                znak = "✖ MOCNE" if p == MOCNE else "▲ DO SPRAWDZENIA"
                szczeg.insert("end", "%s  %s\n" % (znak, t), "mocne" if p == MOCNE else "slabe")
        if w.brak_danych:
            szczeg.insert("end", "Nie sprawdzono\n", "naglowek")
            for t in w.brak_danych:
                szczeg.insert("end", "?  " + t + "\n", "bd")
        if w.szczegoly:
            szczeg.insert("end", "Szczegóły\n", "naglowek")
            for t in w.szczegoly:
                szczeg.insert("end", t + "\n", "info")
        szczeg.configure(state="disabled")

    def odswiez_liste():
        skan = stan["skan"]
        lista.delete(0, "end")
        if not skan:
            return
        gotowe = {w.ident: w for w in skan.wyniki}
        for i, (ident, nazwa, _, _) in enumerate(SPRAWDZENIA):
            w = gotowe.get(ident)
            if w:
                lista.insert("end", "  %s  %s" % (IKONA_STATUSU[w.status], nazwa))
                lista.itemconfig(i, foreground=KOLORY[KOLOR_STATUSU[w.status]])
            else:
                lista.insert("end", "  …  %s" % nazwa)
                lista.itemconfig(i, foreground=KOLORY["szary"])
        idx = min(stan["wybrany"], lista.size() - 1)
        lista.selection_clear(0, "end")
        lista.selection_set(idx)

    def wybor(_e=None):
        sel = lista.curselection()
        if sel:
            stan["wybrany"] = sel[0]
            pokaz(sel[0])

    lista.bind("<<ListboxSelect>>", wybor)

    def odswiez_naglowek():
        skan = stan["skan"]
        if not skan or skan.koniec is None:
            return
        c, mocne, slabe = skan.licz()
        kolor = KOLORY["podejrzane"] if mocne else (KOLORY["brak"] if slabe or c[BRAK] else KOLORY["ok"])
        werdykt.configure(text=skan.werdykt(), fg=kolor)
        h = skan.naglowek()
        meta.configure(text="OK: %d   •   PODEJRZANE: %d   •   BRAK DANYCH: %d\n%s\n%s\n%s" % (
            c[OK], c[PODEJRZANE], c[BRAK], h[2], h[4] + "   •   " + h[1].strip(), h[5]))

    def skanuj():
        if stan["watek"] and stan["watek"].is_alive():
            return
        start.pack_forget()
        if not glowny.winfo_ismapped():
            dol.pack(fill="x", padx=16, pady=(0, 14), side="bottom")
            glowny.pack(fill="both", expand=True)
        b_ponownie.configure(state="disabled")
        b_zapisz.configure(state="disabled")
        werdykt.configure(text="Trwa skanowanie…", fg=KOLORY["akcent"])
        meta.configure(text="Nie zamykaj gry. Program tylko czyta dane.")
        skan = Skan()
        stan["skan"] = skan
        odswiez_liste()
        pokaz(len(SPRAWDZENIA))

        def postep(nazwa, w):
            stan["kolejka"].append((nazwa, w))

        def praca():
            try:
                skan.wykonaj(postep)
            except Exception as e:
                stan["kolejka"].append(("BŁĄD", str(e)))
            stan["kolejka"].append(("KONIEC", None))

        stan["watek"] = threading.Thread(target=praca, daemon=True)
        stan["watek"].start()
        root.after(150, pilnuj)

    def pilnuj():
        koniec = False
        while stan["kolejka"]:
            nazwa, w = stan["kolejka"].pop(0)
            if nazwa == "KONIEC":
                koniec = True
            elif nazwa == "BŁĄD":
                status.configure(text="Błąd skanu: %s" % w)
            elif nazwa:
                status.configure(text="Sprawdzam: %s…" % nazwa)
            else:
                odswiez_liste()
                if stan["wybrany"] < len(stan["skan"].wyniki):
                    pokaz(stan["wybrany"])
        if koniec:
            odswiez_liste()
            # pokaż pierwsze podejrzane
            skan = stan["skan"]
            idx = next((i for i, w in enumerate(skan.wyniki) if w.status == PODEJRZANE), 0)
            stan["wybrany"] = idx
            odswiez_liste()
            pokaz(idx)
            odswiez_naglowek()
            status.configure(text="Skan zakończony %s." % czas(skan.koniec))
            b_ponownie.configure(state="normal")
            b_zapisz.configure(state="normal")
        else:
            root.after(150, pilnuj)

    def zapisz():
        skan = stan["skan"]
        if not skan or skan.koniec is None:
            return
        nazwa = "sprawdzarka-%s-%s.txt" % (re.sub(r"[^\w-]", "_", skan.system["uzytkownik"]),
                                          datetime.datetime.fromtimestamp(skan.start).strftime("%Y%m%d-%H%M"))
        sciezka = filedialog.asksaveasfilename(
            parent=root, title="Zapisz raport", initialdir=str(HOME), initialfile=nazwa,
            defaultextension=".txt", filetypes=[("Raport tekstowy", "*.txt"), ("JSON", "*.json")])
        if not sciezka:
            return
        try:
            skan.zapisz(sciezka)
            status.configure(text="Raport zapisano: %s" % sciezka)
            messagebox.showinfo("Zapisano", "Raport zapisano:\n%s\n\nPokaż go administratorowi." % sciezka, parent=root)
        except OSError as e:
            messagebox.showerror("Błąd", "Nie udało się zapisać raportu:\n%s" % e, parent=root)

    b_rozpocznij = przycisk(przyc_start, "Rozpocznij skan", skanuj, glowny=True)
    b_rozpocznij.pack(side="left")
    przycisk(przyc_start, "Zamknij", root.destroy).pack(side="left", padx=10)
    tk.Label(przyc_start, text="Sygnatury: " + ("sygnatury.txt" if (TU / "sygnatury.txt").is_file() else "wbudowane"),
             font=F(9), fg=KOLORY["szary"], bg=KOLORY["tlo"]).pack(side="right")

    b_ponownie = przycisk(dol, "Skanuj ponownie", skanuj, glowny=True)
    b_zapisz = przycisk(dol, "Zapisz raport", zapisz)
    b_ponownie.pack(side="left")
    b_zapisz.pack(side="left", padx=10)
    status.pack(side="left", fill="x", expand=True, padx=10)
    przycisk(dol, "Zamknij", root.destroy).pack(side="right")

    start.pack(fill="both", expand=True)
    root.mainloop()


# ---------------------------------------------------------------------------

def main():
    import multiprocessing
    multiprocessing.freeze_support()
    args = sys.argv[1:]
    if "-h" in args or "--help" in args or "--pomoc" in args:
        print(__doc__)
        return 0
    if "--pamiec" in args:
        tryb_pamiec(int(args[args.index("--pamiec") + 1]))
        return 0
    raport = None
    if "--raport" in args:
        i = args.index("--raport")
        if i + 1 < len(args):
            raport = args[i + 1]
    if IS_WIN:
        try:  # polskie znaki w konsoli Windows
            sys.stdout.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    bez_okna = "--bez-okna" in args or "--nogui" in args
    if not bez_okna:
        if IS_LINUX and not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
            print("Brak środowiska graficznego — przełączam na tryb tekstowy.\n")
            bez_okna = True
        else:
            try:
                import tkinter  # noqa: F401
            except ImportError:
                print("Brak modułu Tkinter (okienka) — przełączam na tryb tekstowy.\n"
                      "Linux: sudo apt install python3-tk  •  macOS: Python z python.org\n")
                bez_okna = True
    if bez_okna:
        tryb_tekstowy(raport)
        return 0
    try:
        tryb_okienkowy()
    except Exception as e:  # np. TclError — brak ekranu
        print("Nie udało się otworzyć okienka (%s). Tryb tekstowy:\n" % e)
        tryb_tekstowy(raport)
    return 0


if __name__ == "__main__":
    sys.exit(main())
