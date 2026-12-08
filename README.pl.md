# JBL Quantum 400 — sterownik kółka Game/Chat na Linux

Headset ma dwa kółka:

* **master volume** — działa sprzętowo przez USB Audio, nie wymaga sterownika;
* **game/chat balance** — wysyła prywatny raport HID `ID 0x10`, 1 bajt
  `0x00..0x10` (17 pozycji, środek `0x08`), nie klawisze `VOL_UP/DOWN`.

Karta JBL w profilu **`pro-audio`** udostępnia **dwa natywne sinki**
(`hw:0,0` i `hw:0,1`) — to sprzętowe kanały Game i Chat. Daemon przełącza
kartę w ten profil i steruje bezpośrednio głośnością tych sinków. Nie ma
wirtualnych mikserów ani loopbacków, więc nie pojawia się dodatkowe
tłumienie „z zewnątrz” przy wyciszaniu jednego kanału.

Mapowanie: `0x00` → Game wyciszony / Chat 0 dB, `0x08` → oba 0 dB,
`0x10` → Game 0 dB / Chat wyciszony.

Wyciszanie odbywa się **sprzętowymi kontrolkami ALSA `PCM,0` i `PCM,1`**
(wewnątrz słuchawek), więc suwaki głośności w systemie pozostają na 100%
i nic się na ekranie nie zmienia — tak samo jak w JBL Quantum Engine na
Windowsie. Krzywa jest kwadratowa w dB (`-50 dB` w skrajnej pozycji), dzięki
czemu pierwsze kliknięcia zmieniają głośność łagodnie, a ostatnie mocno
wyciszają.

## Instalacja

```bash
cd ~/Projects/jbl-quantum-400-driver
./install.sh
```

Reguła udev daje grupie `audio` dostęp do `hidraw`; instalacja nie wymaga
odłączania słuchawek. Serwis to `systemd --user`.

## Sprawdzenie

```bash
journalctl --user -u jbl400-driver.service -f
pactl list short sinks | grep JBL
```

Po obrocie kółka: `balance +100 -> Game 100%, Chat 0%` itd.

## Konfiguracja

| Opcja | Znaczenie |
| --- | --- |
| `driver.master_volume_percent` | Stała wartość suwaków w systemie (100). |
| `driver.fade_min_db` | Wyciszenie w skrajnej pozycji (-50 dB). |
| `driver.fade_curve` | `quadratic` (łagodniejsza) lub `linear`. |
| `driver.invert_wheel` | Odwrócenie kierunku kółka. |
| `driver.swap_channels` | Zamiana `pro-output-0`/`1` (jeśli gra i czat są odwrotne). |
| `apps.chat` / `apps.game` | Podciągi `application.name` do przypisania. |

Pozycja kółka zapamiętuje się w `~/.local/state/jbl400-driver/balance`.

## Użycie

1. Gra → `JBL-Game` (kanał `pro-output-0`), Discord → `JBL-Chat`
   (`pro-output-1`) — albo pozwól daemonowi przekierować strumienie.
2. Kółkiem balansu wycisz w razie potrzeby jeden kanał; drugi zostaje
   w pełnej głośności.
3. Jeśli kanały są zamienione — `swap_channels = true`, restart serwisu.
4. Jeśli kierunek kółka jest odwrotny — `invert_wheel = true`, restart.

## Diagnostyka

```bash
sudo python3 tools/capture_hidraw.py     # surowe raporty 0x10
```

## Pliki

`jbl400_driver.py`, `config.toml`, `99-jbl-quantum-400.rules`,
`jbl400-driver.service`, `install.sh`, `tools/`.
