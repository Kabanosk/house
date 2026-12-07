# Signal: pytania i odpowiedzi z telefonu

Konto: `signal-cli` jako urządzenie połączone z Twoim numerem (`~/.config/house/notify.env`:
`HOUSE_NOTIFY_CHANNEL=signal`, `HOUSE_SIGNAL_ACCOUNT=+48…`). W `spec.yaml` konkursu: `notify.alias` (np. `fr`) i
`notify.signal_group` (nazwa grupy drużyny). Każde nowe pytanie z `QUESTIONS.md` idzie jako osobna wiadomość
`🤖 [fr] Q-007 …` do Twojej „Notatki do siebie” i do grupy. **Odpowiedź: przeciągnij wiadomość w prawo i napisz
decyzję** (np. `B`). Odpowiadać może każdy z grupy; liczy się pierwsza odpowiedź, `house` potwierdza
`✓ [fr] Q-007: B (Kuba)` i zapisuje ją w `QUESTIONS.md` + `DECISIONS.md`. Bez cytatu: `Q-007: B` albo
`fr Q-007: B`. Pytania krytyczne mają `Termin` i `Domyślnie`: przypomnienie w połowie czasu, po terminie
judge przyjmuje domyślną odpowiedź (z powiadomieniem). House zapisuje tylko „Notatkę do siebie” i grupy
konkursów; inne rozmowy odrzuca bez zapisu.

Plany i specyfikacje: [`signal-notify`](../superpowers/plans/2026-11-13-signal-notify.md),
[`signal-groups` (spec)](../specs/2026-11-16-signal-groups-design.md),
[`signal-groups` (plan)](../plans/2026-11-16-signal-groups.md).

## Powiadomienia i pytania

| Komenda | Co robi |
|---|---|
| `house notify <konkurs> "tekst"` | wiadomość do Ciebie i grupy |
| `house ask <konkurs> [Q-###]` | wyślij nowe otwarte pytania (albo jedno ponownie) |
| `house inbox [konkurs]` | odbierz odpowiedzi (robi to też start każdej sesji) |
| `house deadlines [konkurs]` | przypomnienia i domyślne odpowiedzi po terminie |

Odpowiedzią jest też **reakcja** pod pytaniem: 👍 / 👎 = tak / nie (tylko pytanie bez opcji A/B/C), każde serce =
„leć z domyślną odpowiedzią”. Cofnięcie reakcji przed zapisaniem ją anuluje.

## Rozmowy drużyny (`house signal`)

Każdy odbiór i każda wysyłka trafia do jednego magazynu (`~/.local/share/house/signal/messages.jsonl`, tylko
dozwolone rozmowy, pliki 0600). Czytanie idzie zawsze z magazynu, więc nic nie ginie, nawet gdy odbiór zostanie
przerwany. Dozwolone rozmowy to „Notatka do siebie”, grupy trwających konkursów i grupy z
`~/.config/house/signal.toml`. Prywatne rozmowy (DM) są odrzucane przed zapisem.

| Komenda | Co robi |
|---|---|
| `house signal read [czat] [-n 20] [--since 2h] [--from Kuba] [--grep x] [--thread TS]` | historia rozmowy (z tekstem cytatów i ścieżkami plików) |
| `house signal unread [czat] [--peek]` | nowe od ostatniego odczytu w tym projekcie |
| `house signal show TS` | jedna wiadomość w całości: cytat, reakcje, odpowiedzi |
| `house signal send <czat> "tekst" [--reply-to TS] [--file plik]` | wiadomość z prefiksem 🤖, zapisana w historii |
| `house signal groups [--all]` | dozwolone rozmowy, liczba wiadomości |
| `house signal allow "<nazwa grupy>" --alias krotka` / `deny krotka` | **tylko człowiek w terminalu**: dopisz / usuń grupę |
| `house signal pull` / `status` / `migrate` | odbierz teraz / stan odbioru i magazynu / przenieś stare pliki |
| `house signal compact` / `reparse` | sprzątanie: usunięte, znikające, starsze niż `retention_days`; ponowne parsowanie |
| `house signal archive [czat] [--summarize]` | archiwa (zip + streszczenie dla agentów); grupa bez wiadomości od 180 dni trafia tam sama |
| `house setup --signal-timer` | timer systemd: odbiór co 5 min bez sesji, raz dziennie `compact`, odpowiedzi na `/lb` i `/status` |
| `house signal tick` | odpowiedz teraz na `/lb` i `/status` (robi to timer po każdym odbiorze) |

## Komendy w czacie: `/lb`, `/status`

W każdej dozwolonej rozmowie house odpowiada bez modelu na dwie komendy (pierwsze słowo wiadomości):

- `/lb`: zmiany w oficjalnym rankingu od poprzedniego `/lb` w tej rozmowie (niżej).
- `/status`: który komputer odpowiada, kiedy był ostatni odbiór i jakie konkursy ma ta rozmowa (raz na 30 s).

Odpowiada timer odbioru: `house-signal-pull.service` po każdym `house signal pull` uruchamia `house signal tick`,
który czyta nowe wiadomości z magazynu i odpowiada na komendy. Stan (kursor, co która rozmowa widziała w `/lb`) leży
w `~/.local/share/house/signal/commands/state.json`.

### Kilka komputerów na jednym koncie Signal

Każde połączone urządzenie dostaje wszystkie wiadomości, więc każda wiadomość house'a ma w prefiksie komputer
(`🤖 [fr@dom]`), a na komendę odpowiada dokładnie jeden. Kolejność: jawny host (`/lb@praca`, `/status@praca`),
potem host cytowanej wiadomości house'a, w pozostałych przypadkach `agent_host`. Na początku
`~/.config/house/signal.toml` (przed `[groups…]`, inaczej klucze trafią do ostatniej grupy) na każdym komputerze:

```toml
host = "dom"          # inna nazwa na każdym komputerze; bez tego nazwa z hostname
agent_host = "dom"    # ta sama wartość wszędzie
```

Bez `agent_host` każdy komputer odpowiada na komendy bez wskazanego hosta (`house doctor` ostrzega, gdy widzi drugi
komputer). Zła nazwa albo klucze wewnątrz `[groups…]` wstrzymują komendy na tym komputerze z alarmem w Notatce do
siebie, aż do poprawki. Na nazwę hosta, który nie pisał od 30 dni, odpowiada `agent_host`.

### Ranking (`/lb`)

Timer `house-lb` (`house setup --lb-timer`) co 5 min uruchamia `house lb poll`, który dla konkursów z
`leaderboard.cmd` w `.house/spec.yaml` (co `leaderboard.every`, domyślnie 15min) pobiera oficjalny ranking i dopisuje
zmiany do `.house/leaderboard.jsonl`. Sam nic nie wysyła. `/lb` niczego nie pobiera: odpowiada, co się zmieniło od
poprzedniego `/lb` w tej rozmowie (cytując je), albo tabelą `miejsce | team | wynik` (top 10 + my) przy pierwszym
pytaniu, > 3 zmianach lub po > 8 h. Komenda ma wypisać JSON `[{"team", "score"}]` w kolejności rankingu, i to z pełną
ścieżką do programów (PATH timera jest minimalny). Dla Agorize (techareny) gotowe jest
`house lb agorize <url strony leaderboardu> [--sort max|min]`:

```yaml
leaderboard:
  cmd: "/ścieżka/do/house/bin/house lb agorize https://huawei.agorize.com/en/challenges/<konkurs>/pages/leaderboard?lang=en --sort max"
  every: 15min
  team: UwUr2
```

`house lb show <konkurs>` pokazuje tabelę w terminalu, `house lb poll --force [konkurs]` pobiera od razu.
Spec: [`leaderboard-tracking`](../specs/2026-11-17-leaderboard-tracking-design.md).
