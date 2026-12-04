# Układ pakietów i warstwy zależności w `houselib` (2026-11-17)

_Stan: **szkic do akceptacji przez Wojtka**. Dotyczy tylko struktury kodu, zachowanie systemu się nie zmienia.
Pomiary z `origin/main` 6380b40 (2026-11-17), gdzie są już hooki git (PR #15, `houselib/githook.py`,
`bin/house-githook`), śledzenie leaderboardu (PR #14, `houselib/leaderboard.py`), host w wiadomościach Signala
(PR #16, `houselib/signalhost.py`), epiki (PR #22, `houselib/epic.py`, `houselib/repo_settings.py`) i poprawki guarda
(PR #23, B1–B9). Ten spec tylko je przenosi (§4, §8). Historia zmian dokumentu: §11.
Plan wykonania: `docs/plans/2026-11-17-package-layout.md`._

## 1. Po co

Pomiar z 2026-11-17 (skrypt `ast` po `houselib/*.py` na `origin/main` 6380b40, 38 plików razem z `__init__.py`,
13 072 linii):

- Płaski katalog miesza trzy systemy: orkiestrę konkursów (`checks`, `merge`, `exp`, `night`, `review`, …),
  Signal (`signal*`, `notify`, `inbox`; 4 958 linii, 38% kodu) i agenta z Signala w Dockerze (`signalagent`,
  `agentdocker`, `agentproxy`). Przedrostek `signal*` jest pakietem bez katalogu.
- **Brak cykli importów na poziomie modułu, ale 95 instrukcji `from … import` wewnątrz funkcji** (100 razem
  z `import …`; `signalagent` 31, `cli` 9, `signalcli` 9, `signalstore` 9, `hook` 7, `night` 7, `signalread` 7,
  `doctor` 6, `leaderboard` 6, …). Takie importy ukrywają zależności
  w przeciwną stronę, które naprawdę istnieją. Po podziale na proponowane pakiety pomiar wykazał krawędzie w górę
  z `contest` i `signal` (tabela w §5). Sama reguła kierunku nie wystarczy, trzeba też poprawić kod,
  dlatego spec wymienia te poprawki.
- Źródłem większości krawędzi są dwa moduły-worki: `notify` (ścieżka danych, nazwa i alias konkursu, cache grup,
  wysyłanie, pytania) i `signalcli` (komendy CLI wiszące w warstwie transportu).
- Guard (893 linii, hooki git to osobne 211 linii w `githook`) łączy cztery rzeczy: tokenizer powłoki, reguły
  konkursu, reguły Signala i kontrolę diffu.
- `CODE_ROOT` jest zdefiniowany dwa razy (`agentdocker`, `signalagent`) przez `Path(__file__).parents[1]`,
  więc przeniesienie plików do podkatalogu zmieniłoby go po cichu.

## 2. Zakres

**W zakresie:** podział `houselib/` na pakiety; przeniesienie funkcji między modułami tam, gdzie to konieczne
do jednokierunkowych zależności; test pilnujący kierunku importów; `pyproject.toml`; lustrzany układ `tests/`;
aktualizacja dokumentów, które podają ścieżki.

**Poza zakresem:** zmiana zachowania komend, formatów plików (`.house/`, store Signala, `contests.yaml`),
nazw komend i kodów wyjścia; zmiana działania hooków git (tylko przeniesienie `githook`); poprawki błędów z planu `2026-11-17-bugfix-guard-proxy-hook.md` (idą
**przed** tym refactorem); dzielenie wielkich plików wewnątrz pakietu (`store`, `jobs`, `exp`) poza guardem
i `cli.py`; przenoszenie importów z funkcji na górę pliku (§6.5); nowe funkcje.

## 3. Wymagania

Każde wymaganie ma sposób sprawdzenia; plan przypisuje je do zadań.

| Id | Wymaganie | Sprawdzenie |
|---|---|---|
| R1 | Zachowanie bez zmian: wszystkie dotychczasowe testy przechodzą bez zmiany asercji. Zmieniają się tylko ścieżki importów, cele `mock.patch` i łańcuchy z nazwą modułu (np. `"houselib.agentproxy"` w asercji komendy Dockera w `test_agentdocker`). Jedyna zmiana asercji: `test_signal_static` oczekuje `{"signal/store.py"}` zamiast `{"signalstore.py"}`, bo sprawdza położenie pliku, które ten spec zmienia (§7). Żaden test nie znika. | Każdy test z T0 (lista identyfikatorów `module.Class.test`, zapisana w T0 i mapowana przez tabelę przeniesień) jest wykrywany i przechodzi, skipy tych testów bez zmian. Testy dodane przez plan (warstwy, ścieżki, proxy, migawka CLI) i usunięte (`test_relayout`) liczy się osobno. |
| R2 | Wyjście CLI bez zmian: `house --help` i `--help` każdej komendy i podkomendy jest identyczne bajt w bajt. | Migawka z T0 porównana na końcu każdej fazy (`tests/test_cli_surface.py`). |
| R3 | Układ plików zgodny z §4. W `houselib/` zostają tylko `__init__.py`, `hook.py`, `yc.py` i pakiety. | Test `tests/test_layers.py` (lista dozwolonych plików). |
| R4 | Importy idą tylko w dół warstw z §5, także te wewnątrz funkcji. Jedyny wyjątek to jawna krawędź `agent.jobs → workflow.leaderboard` (§5). Listy znanych naruszeń nie ma: fazy idą od dołu warstw, a moduły jeszcze płaskie test pomija do końca przejścia. | `tests/test_layers.py` (przechodzi po wszystkich `Import` i `ImportFrom`, `ast.walk`). |
| R5 | Brak plików zastępczych (shimów) po starych ścieżkach: stary import ma zawieść głośno. Jedyny wyjątek: `guard/__init__.py` eksportuje publiczne API guarda (§6.3). | Test: import każdej wycofanej nazwy (`houselib.signalstore`, `houselib.notify`, …) rzuca `ModuleNotFoundError`. Nazwy użyte ponownie jako pakiety (`signal`, `guard`, `cli`) importują się, ale nie mają starego API (np. `houselib.signal` nie ma `from_config`, `houselib.cli` nie ma `contest_dir`). |
| R6 | Jedna stała `HOUSE_ROOT`; `CODE_ROOT` znika. Żadna ścieżka nie zależy od głębokości pliku (`parents[n]`) poza `houselib/__init__.py`. | `grep -rn "parents\[" houselib` zwraca tylko `__init__.py`; test `tests/test_paths.py`. |
| R7 | Punkty wejścia bez zmian: `bin/house`, `bin/house-hook`, `bin/house-githook`, `bin/codex-task`, jednostki systemd (`bin/house signal pull …`), ustawienia Claude Code i skrypty hooków git zapisane przez `house adapt` (wołają `<root>/bin/house-githook`, nie ścieżkę modułu, więc już zainstalowane działają dalej). W `bin/house-githook` zmienia się tylko import. | Testy `test_adapt`, `test_setup_adopt`, `test_signal_hook`, `test_githook` bez zmian. |
| R8 | Proxy Dockera startuje z nowej ścieżki modułu (`houselib.agent.proxy`), a już działający kontener ze starą komendą jest odtwarzany. | Test `agentdocker.ensure_proxy` (nowy): kontener z inną komendą jest usuwany i tworzony od nowa. |
| R9 | Każdy commit jest zielony (testy i ruff) i jest jedną fazą lub jej częścią; pliki przenoszone przez `git mv`, żeby `git log --follow` działał. | Przegląd historii; `git bisect` ma sens. |
| R10 | `tests/` odzwierciedla pakiety, polecenie uruchomienia jest zapisane w `pyproject.toml` i `CLAUDE.md`. | `python3 -m unittest discover -s tests -t . -q` z korzenia repo. |
| R11 | `pyproject.toml` zawiera konfigurację ruff równoważną dzisiejszej (przechwyconej z `ruff check --show-settings`) i nie zmienia liczby uwag (`ruff check houselib bin tests`; liczba z T0: 30 na `origin/main` 6380b40, ruff 0.17.5 z ustawieniami domyślnymi, bo repo nie ma pliku konfiguracji). | Porównanie liczby uwag przed i po. |
| R12 | Dokumentacja podaje nowe ścieżki: README, `docs/SPEC.md` §3, `docs/README.md`, `docs/modules/*.md` (szczególnie tabela modułów w `architecture.md`), docstringi `bin/*`, `CLAUDE.md`. Dokumentów historycznych (`docs/plans/*`, `docs/specs/*` sprzed tej zmiany) nie edytujemy. | `grep` po starych nazwach modułów poza `docs/plans`, `docs/specs`, `docs/research`: brak trafień. |

## 4. Docelowy układ

```
houselib/
├── __init__.py            # HOUSE_ROOT (jedyna stała ścieżki)
├── hook.py                # wejście Claude Code (pre-tool, session-start); warstwa 6
├── yc.py                  # katalog YC; samodzielny, bez zależności od reszty
├── common/                # warstwa 0
│   ├── fm.py              #   dawniej fm.py
│   ├── gitutil.py         #   dawniej gitutil.py
│   ├── secrets.py         #   NOWY: SECRET_RES, has_secret (z export.py)
│   └── paths.py           #   NOWY: data_dir() (z notify.py)
├── contest/               # warstwa 1: model konkursu (pliki w .house/)
│   ├── spec.py  manifest.py
│   ├── registry.py        #   + running, all_running, _end_of (z inbox.py)
│   ├── questions.py       #   + _next_decision_id (z checks.py)
│   └── identity.py        #   NOWY: contest_name, alias, _notify_spec (z notify.py)
├── signal/                # warstwa 2: transport, magazyn, dozwolone czaty
│   ├── client.py          #   dawniej signal.py
│   ├── store.py           #   dawniej signalstore.py
│   ├── parse.py           #   dawniej signalparse.py
│   ├── read.py            #   dawniej signalread.py (bez reader_name)
│   ├── chats.py           #   dawniej signalchats.py; + resolve_group (z notify.py)
│   └── host.py            #   dawniej signalhost.py: host, agent_host, prefiks `🤖 [alias@host]`
├── guard/                 # warstwa 2
│   ├── __init__.py        #   publiczne API (§6.3)
│   ├── shell.py           #   tokenizer, segmenty, _unwrap (z planu poprawek), _written_paths
│   ├── gitpaths.py        #   _git, contest_root, repo_relative, _status
│   ├── rules.py           #   protected_paths, scorer_files, protected_violation, check_edit, check_bash, push
│   ├── signal_rules.py    #   check_signal, check_job
│   ├── diff.py            #   frozen_tampering, diff_violations
│   └── githook.py         #   dawniej githook.py (hooki git pre-commit, pre-push)
├── bridge/                # warstwa 3: łączy Signal z konkursami
│   ├── notify.py          #   send, ask, ask_new, question_message, prefix, house_prefix
│   ├── inbox.py           #   dawniej inbox.py (bez running/all_running)
│   └── reader.py          #   NOWY: reader_name (z signalread.py)
├── workflow/              # warstwa 4: praca nad konkursem
│   └── checks.py  merge.py  review.py  exp.py  night.py  export.py  leaderboard.py  epic.py
├── agent/                 # warstwa 4: zadania z Signala w Dockerze
│   ├── jobs.py            #   dawniej signalagent.py
│   ├── docker.py          #   dawniej agentdocker.py
│   └── proxy.py           #   dawniej agentproxy.py
├── toolchain/             # warstwa 5: ta maszyna i narzędzia na niej
│   └── doctor.py  setup.py  adapters.py  scaffold.py  context.py  repo_settings.py
└── cli/                   # warstwa 6: parser i komendy
    ├── __init__.py        #   build_parser() (jedna uporządkowana lista add_<komenda>(sub)), main()
    ├── base.py            #   contest_dir(), _all_contests(), jedyne miejsce, gdzie CLI czyta HOUSE_ROOT
    ├── contest_cmds.py    #   new, adopt, sync, adapt, export, yc, repo-settings
    ├── work_cmds.py       #   check, merge, review, exp, guard, night, lb, epic
    ├── chat_cmds.py       #   notify, ask, inbox, deadlines
    ├── machine_cmds.py    #   doctor, setup
    └── signal_cmds.py     #   dawniej signalcli.py
```

Tabela przeniesień (stary moduł → nowy): `fm`→`common.fm`, `gitutil`→`common.gitutil`, `spec`/`registry`/
`questions`/`manifest`→`contest.*`, `signal`→`signal.client`, `signalstore`→`signal.store`, `signalparse`→
`signal.parse`, `signalread`→`signal.read`, `signalchats`→`signal.chats`, `signalhost`→`signal.host`, `notify`→`bridge.notify`,
`inbox`→`bridge.inbox`, `checks`/`merge`/`review`/`exp`/`night`/`export`/`leaderboard`/`epic`→`workflow.*`,
`signalagent`→`agent.jobs`,
`agentdocker`→`agent.docker`, `agentproxy`→`agent.proxy`, `doctor`/`setup`/`adapters`/`scaffold`/`context`/`repo_settings`→
`toolchain.*`, `signalcli`→`cli.signal_cmds`, `guard`→`guard.*` (podział w §6.3), `githook`→`guard.githook`,
`cli`→`cli.*`.

Funkcje, które zmieniają moduł (przenoszone dosłownie, poza odwołaniami do modułu, z którego wyszły; np.
`all_running` w `contest.registry` woła `running(contests())` zamiast `running(registry.contests())`):

| Skąd | Dokąd | Wołający poza starym modułem |
|---|---|---|
| `notify.data_dir` | `common.paths` | `signalstore` ×4, `signalchats`, `inbox`; testy (`test_notify`, `test_inbox`, `test_signalstore`, `test_signalchats`, `test_signal_cli`) |
| `export.SECRET_RES`, `export.has_secret` | `common.secrets` | `guard`, `signalagent` ×2; `test_review_fixes` |
| `notify.contest_name`, `alias`, `_notify_spec` | `contest.identity` | `inbox`, `signalchats`, `signalread`, `signalagent`, `signalcli`, `doctor`, testy |
| `inbox.running`, `all_running`, `_end_of` | `contest.registry` | `signalchats`, `doctor`, `night`, `hook`, `cli`; `mock.patch("houselib.inbox.all_running")` ×2 w `test_signalchats` |
| `checks._next_decision_id` | `contest.questions` | `checks`, `merge` |
| `notify.resolve_group` | `signal.chats` | `notify.send`, `signalchats._group_id` |
| `signalread.reader_name` | `bridge.reader` | `hook`, `cli`, `signalcli`; `test_signalread`, `test_signal_hook` |

`notify.prefix` i `notify.house_prefix` zostają w `bridge.notify`: wołają `signalhost.prefix` (`signal`, warstwa 2),
więc w `contest.identity` (warstwa 1) byłyby krawędzią w górę. Ich wołający (`inbox`, `signalagent`, `signalcli`)
leżą w warstwie 3 lub wyżej.

## 5. Warstwy i krawędzie do naprawy

Reguła: moduł z warstwy N importuje tylko z warstw ≤ N (w obrębie jednej warstwy dozwolony jest import między
pakietami tylko tam, gdzie wymienia go test warstw; domyślnie żaden). Dotyczy też importów w funkcjach.

| Warstwa | Pakiety | Może importować |
|---|---|---|
| 0 | `common` | tylko bibliotekę standardową (i `HOUSE_ROOT` z `houselib/__init__.py`) |
| 1 | `contest` | `common` |
| 2 | `signal`, `guard` | warstwy 0–1 |
| 3 | `bridge` | warstwy 0–2 |
| 4 | `workflow`, `agent` | warstwy 0–3 |
| 5 | `toolchain` | warstwy 0–4 |
| 6 | `cli`, `hook` | wszystko |

Dlaczego `signal` jest nad `contest`, a nie obok niego: zbiór dozwolonych czatów (`signalchats.allowed`) to grupy
trwających konkursów, a magazyn (`signalstore`: `allowed`, `alias_of`, `load_config`, 5 importów) i czytnik
(`signalread._new`) filtrują wiadomości po tym zbiorze. Gdyby `chats` leżało wyżej niż reszta Signala (np.
w `bridge`), `signal.store` i `signal.read` importowałyby z wyższej warstwy, a tych krawędzi nie da się usunąć
bez zmiany sygnatur. `contest` nie importuje niczego
z Signala, więc `signal` może bezpiecznie leżeć nad nim.

Krawędzie z pomiaru, które łamią tę regułę, i jak je usunąć (skrypt `ast`, wszystkie `ImportFrom` łącznie
z importami w funkcjach; po tych naprawach zostaje tylko jawny wyjątek `agent.jobs → workflow.leaderboard`):

| Krawędź (obecna) | Przyczyna | Naprawa |
|---|---|---|
| `signalstore→notify`, `signalchats→notify` | `notify.data_dir()` | `common.paths.data_dir` |
| `signalchats→notify` | `resolve_group` (cache `groups.json` + `sig.list_groups()`) | `resolve_group`→`signal.chats` |
| `signalchats→notify` | `alias`, `contest_name` | `contest.identity` |
| `notify→signalhost`, `signalchats→signalhost` | prefiks z hostem, ścieżka `signal.toml` | dozwolone (`signalhost`→`signal.host`: w dół albo w pakiecie); dlatego `notify.prefix` nie idzie do `contest` |
| `signalchats→inbox` | `running`, `all_running` (koniec konkursu z `timeline.end`) | →`contest.registry` |
| `signalstore→signalchats` ×5, `signalread→signalchats` | filtr dozwolonych czatów | `chats` w pakiecie `signal` (krawędź wewnątrz pakietu) |
| `signalread→notify`, `signalread→guard` | `reader_name` (nazwa konkursu z `guard.contest_root`) | `reader_name`→`bridge.reader` |
| `questions→checks` | `_next_decision_id` (`contest` → `workflow`) | →`contest.questions` |
| `guard→export` | `SECRET_RES` | `common.secrets` |
| `signalagent→export` ×2 | `SECRET_RES`, `has_secret` | `common.secrets` |
| `githook→guard`, `githook→spec` | hooki git używają reguł guarda | `githook`→`guard.githook` (wewnątrz pakietu; `contest` niżej) |
| `guard→spec` | wczytanie spec konkursu | dozwolone (warstwa 1 < 2) |
| `notify→questions/registry/spec`, `notify→signal` | pytania i wysyłka | dozwolone (`bridge` 3) |
| `signalcli→agentdocker/signalagent/setup/notify/guard` | komendy CLI w warstwie transportu | `signalcli`→`cli.signal_cmds` (warstwa 6) |
| `scaffold→doctor` | wykrywanie narzędzi przy `house new` | oba w `toolchain` |
| `epic→fm` | frontmatter zadania (jedyny import `epic`; `merge` nie importuje `epic`, woła go `cli.cmd_merge` przez `epic.target_for`) | dozwolone (`workflow` 4 > `common` 0); `epic` nie zależy od `checks` ani `merge` |
| `repo_settings` | `gh api` przez `subprocess`, bez importów z `houselib` | brak krawędzi; woła go `cli`, a `scaffold` dostaje go jako argument (`repo_settings=repo_settings.apply`), więc `scaffold` go nie importuje |
| `adapters→githook` | `house adapt` instaluje hooki | dozwolone (`toolchain` 5 > `guard` 2) |
| `doctor→signalagent/inbox/notify/signal*` | raport stanu maszyny | dozwolone (warstwa 5) |
| `night→inbox/notify/signal*/guard` | nocny dispatcher wysyła powiadomienia | dozwolone (`workflow` 4) |
| `leaderboard→signalstore/signalread/spec` | `replace_durably`, `parse_iso` (ogólne narzędzia, które leżą w modułach Signala) | dozwolone (`workflow` 4 > `signal` 2); przeniesienie ich do `common` to osobna praca |
| `signalagent→leaderboard` | odpowiedź `/lb` | dozwolone przez wyjątek, patrz niżej |

Uwaga do ostatniego wiersza: `agent.jobs` importuje `workflow.leaderboard` (funkcja `_leaderboard`, odpowiedź na `/lb`;
`exp` nie importuje). Oba są w warstwie 4, a reguła domyślnie zabrania importów między pakietami tej samej warstwy.
Test warstw dostaje jawny wyjątek na jedną krawędź modułów `agent.jobs → workflow.leaderboard` (z komentarzem),
a nie ogólne luzowanie reguły dla całych pakietów.

## 6. Decyzje

**6.1 Bez shimów zgodności (R5).** Stare ścieżki przestają istnieć, bo shimy ukrywałyby, które importy trzeba
poprawić, i zdublowałyby cele `mock.patch` (patch na shimie nie działa na kod, który zaimportował moduł
docelowy). Zamiast tego jedna tabela przeniesień i skrypt `tools/relayout.py`, który przepisuje importy,
łańcuchy `"houselib.x.y"` w testach i ścieżki w komentarzach (§plan T1). Skrypt jest usuwany po zakończeniu
przejścia. Gałęzi w toku nie przenosi: są scalone przed oknem zamrożenia (§8).

Trzy rzeczy, które skrypt musi robić poprawnie, bo inaczej psuje kod po cichu albo przy drugim uruchomieniu:

- **Nazwa lokalna modułu się nie zmienia.** Gdy ostatni człon nowej ścieżki różni się od starej nazwy, import
  dostaje alias: `from . import signalstore` → `from .signal import store as signalstore`. Użycia w pliku
  (`signalstore.pull()`, `mock.patch.object(signalstore, …)`) zostają, więc skrypt nie przepisuje nazw i nie ma
  kolizji z nazwami lokalnymi (`read`, `parse`, `client`, `store`). Zdjęcie aliasów to ewentualnie osobny,
  kosmetyczny commit po zakończeniu przejścia.
- **Importy bezwzględne.** Testy i `bin/*` importują przez `from houselib import signalchats` (18 razy),
  `from houselib.signalchats import Chat`, `from houselib.fm import …`. Te formy podlegają tym samym regułom co
  importy względne.
- **Ta sama nazwa przed i po.** `signal` → `signal.client` i `guard` → `guard.*`: stary moduł i nowy pakiet mają
  tę samą nazwę. Łańcuch `"houselib.signal.from_config"` zmienia się w `"houselib.signal.client.from_config"`,
  ale `"houselib.signal.client.from_config"` przy drugim przebiegu już nie. Reguła: przepisuje się tylko wtedy,
  gdy następny segment nie jest podmodułem nowego pakietu. Dopasowanie `houselib.<stary>` wymaga po nazwie `.`
  albo końca łańcucha, żeby `houselib.signal` nie łapał `houselib.signalstore`.

**6.2 Nazwa pakietu `signal`.** Pięć modułów (`checks`, `exp`, `review`, `night`, `signalstore`) robi bezwzględne
`import signal` (stdlib, obsługa SIGTERM). Zostaje ono stdlibem, dopóki `houselib/` nie trafi na `sys.path`
(wtedy `houselib/signal/` zasłoni bibliotekę). Dzisiaj istnieje już `houselib/signal.py` z tym samym skutkiem,
więc ryzyko się nie zmienia; test warstw dodatkowo sprawdza, że `import signal` w tych modułach daje moduł stdlib
(`signal.SIGTERM` istnieje). Alternatywa `chat/` odrzucona: komenda dla użytkownika to `house signal`, nazwa
pakietu ma się z nią zgadzać.

**6.3 Podział guarda.** Funkcje publiczne używane z zewnątrz (`contest_root`, `repo_relative`, `check_edit`,
`check_bash`, `check_signal`, `check_job`, `diff_violations`, `frozen_tampering`, `protected_paths`,
`scorer_files`, `protected_violation`, `looks_secret`) są re-eksportowane w `guard/__init__.py`, bo używa ich
7 modułów (`signalcli`, `night`, `merge`, `exp`, `hook`, `signalread`, `githook`) i wiele testów
(`guard.check_bash` 39 razy). To jedyny shim, z uzasadnieniem: to publiczny interfejs reguł, a nie lokalizacja
kodu. Prywatne funkcje (`_tokens`, `_segments`, `_written_paths`, `_status`, `_secret_file`, …) nie są
eksportowane. `guard.githook` i testy, które ich używają, importują je z modułu, w którym leżą. Wołający spoza
pakietu dalej piszą `guard.check_job(…)` (atrybut pakietu), więc `mock.patch("houselib.guard.check_job")`
w `test_signal_hook` działa bez zmian.

**6.4 `signalstore` (989 linii) i `signalagent` (1289) nie są dzielone.** To osobne, większe prace; ten spec
zmienia tylko ich miejsce. `exp` (795) i `night` (657) też zostają.

**6.5 Importy w funkcjach zostają.** Test warstw sprawdza też importy wewnątrz funkcji, więc po refaktorze żaden
z nich nie ukrywa krawędzi w górę. Przenoszenie ich na górę pliku nic nie daje dla R1–R12, a zmienia kolejność
ładowania modułów (ryzyko cyklu w czasie importu), więc jest poza zakresem. Jeden wyjątek dokumentacyjny: cykl
wewnątrz pakietu `signal.client → signal.store → signal.read → signal.client` (`Signal.send` → `store`;
`_archive_chat`, `_inactive_chats`, `compact`, `_transcript` → `read.parse_iso`; `read.maybe_pull` → `client`,
`store`). Te sześć importów dostaje komentarz `# lazy: cycle`, żeby nikt ich później nie przeniósł na górę.
Rozbicie cyklu to osobna praca. Test warstw wypisuje liczbę importów w funkcjach (bez limitu).

**6.6 Testy lustrzane (R10).** Podkatalogi `tests/` muszą być pakietami (`__init__.py`), a uruchomienie ma
postać `unittest discover -s tests -t .`. Bez `-t .` moduł z `tests/signal/` zostałby zaimportowany jako
`signal.test_x` i zasłonił bibliotekę standardową.

**6.7 Importy względne.** Zostają (konwencja repo). Skrypt `relayout.py` produkuje `from ..common import fm`
i `from . import x`.

## 7. Ryzyka

| Ryzyko | Skutek | Zabezpieczenie |
|---|---|---|
| `parents[1]` w `agentdocker` i `signalagent` | po przeniesieniu wskazuje na `houselib/` zamiast korzenia repo: złe montowanie Dockera, brak szablonów promptu | R6, T2 zastępuje `CODE_ROOT` przez `HOUSE_ROOT` **przed** przenoszeniem |
| Kontener `house-agent-proxy` ma `--restart unless-stopped` i komendę `python3 -m houselib.agentproxy`; `ensure_proxy` wraca wcześnie, gdy kontener działa | po restarcie maszyny proxy nie startuje (moduł nie istnieje), joby nie mają dostępu do API | R8; `ensure_proxy` porównuje komendę kontenera z oczekiwaną; notatka migracyjna: `docker rm -f house-agent-proxy` |
| ~60 łańcuchów `mock.patch("houselib.…")` w testach | patch trafia w nieistniejący moduł (błąd) albo, gorzej, w stary alias (cichy brak efektu) | `relayout.py` przepisuje je z tabeli; R5 sprawia, że stary cel nie istnieje i patch rzuca `ModuleNotFoundError` |
| `test_signal_static` szuka `.receive(` w `houselib/*.py` (dziś oczekuje dokładnie `{"signalstore.py"}`) | po przeniesieniu nie widzi plików w podkatalogach i pada (zbiór pusty ≠ oczekiwany), a gdyby ktoś „naprawił” oczekiwanie, przeszedłby na pusto | T4 zmienia na `rglob`, porównuje ścieżki względem `houselib/` (nazwy plików powtarzają się między pakietami) i oczekuje `{"signal/store.py"}` |
| Gałęzie i prace w toku (2026-11-17: `feat/agno-short-context`) | konflikty przy scalaniu; nowe moduły ze starymi importami | scalone przed oknem zamrożenia (§8); gałąź, która nie zdąży, autor przenosi ręcznie po T12 według tabeli przeniesień z §4 |
| Zadania nocne (`house night`) i joby Signala uruchomione w trakcie przenoszenia | proces ładuje pół-przeniesiony kod | refaktor tylko, gdy `house night` i `signal agent` są wyłączone (T0 sprawdza `systemctl --user`, `house signal agent status`) |
| Działający system używa osobnego checkoutu: `house-signal-pull` woła `~/.local/share/house-runtime/bin/house`, proxy montuje `~/.local/share/house-runtime` (odłączony worktree, przesuwany ręcznie na `origin/main`) | refactor w `~/house` niczego nie psuje, dopóki ktoś nie przesunie `house-runtime` na nowy commit; wtedy proxy ze starą komendą i ewentualne inne wywołania modułów po ścieżce przestają działać | T0 nie usuwa tego worktree; T8 opisuje krok po aktualizacji `house-runtime` (`docker rm -f house-agent-proxy`, restart timerów, sprawdzenie `systemctl --user cat 'house-*'`) |
| Kopie `houselib` w `.worktrees/` | testy widzą dwa kody | worktree w `.worktrees/` (2026-11-17: `signal-agent`, `git-hooks`, `signal-groups`, `signal-host`, wszystkie już scalone) przed startem scalone lub usunięte (T0) |

## 8. Kolejność względem innych prac

1. Plan poprawek błędów (`2026-11-17-bugfix-guard-proxy-hook.md`, B1–B9) jest scalony (PR #23), bo zmienia `guard.py`,
   który ten refactor dzieli; PR #22 (epiki) też. Lokalny `main` jest zrównany z `origin/main`, a niezacommitowane kopie modułów w drzewie
   roboczym głównego checkoutu są usunięte.
2. **Nie przed Collabothonem (20–22.11).** Żywy test Signala i nocne zadania z roadmapy mają pierwszeństwo.
3. Okno zamrożenia: w trakcie faz T2–T10 nic innego nie wchodzi do `houselib/` ani `tests/`. Prace w toku są scalone wcześniej
   albo przenoszone ręcznie po T12.
4. Hooki git trafiają do `guard/githook.py` w fazie T5 razem z podziałem guarda. Dalsze zmiany w hookach
   (pytania z §10) czekają do końca T5.

## 9. Definicja ukończenia

- R1–R12 spełnione, każde z podanym sprawdzeniem.
- `tests/test_layers.py` ma jeden wyjątek: jawną krawędź `agent.jobs → workflow.leaderboard`.
- `tools/relayout.py` usunięty; w historii jest commit, który go dodał, i commit, który go usunął.
- W `docs/SPEC.md` §3 i README nowy układ; w `CLAUDE.md` polecenie uruchomienia testów.

## 10. Pytania otwarte

Do tego speca: brak. Do hooków git (już zaimplementowanych, opis w `docs/modules/guard.md`): sześć pytań
zadanych 2026-11-17 w rozmowie (zakres reguł, miejsce instalacji, tryb porażki, blokada `--no-verify`, co
z parserem w `check_bash`, skaner sekretów). Odpowiedzi mogą zmienić zachowanie hooków, ale nie ich miejsce
w układzie.

## 11. Historia zmian

- 2026-11-17, Kiro: pierwsza wersja (pomiar na lokalnym `main`, 16 commitów za `origin/main`).
- 2026-11-17, Claude: pomiar na `origin/main`; `signal` nad `contest`, `chats` w `signal`; przeniesienia
  `_next_decision_id`, `reader_name`, `running`; `githook` i `leaderboard` w układzie; CLI z `add_<komenda>`.
- 2026-11-17, przegląd Codexa: test R5 bez nazw użytych ponownie, wyjątek tylko dla `agent.jobs →
  workflow.leaderboard`, R1 po identyfikatorach testów, cykl w `signal`.
- 2026-11-17, przegląd Kiro (`docs/reviews/2026-11-17-package-layout-review-kiro.md`): `signalhost` →
  `signal.host` (a `prefix` zostaje w `notify`), pomiar na 8a75959, wyjątek R1 dla `test_signal_static`,
  aliasy zamiast przepisywania nazw lokalnych, bez przenoszenia gałęzi skryptem, bez przenoszenia importów
  z funkcji, bez listy znanych naruszeń, `guard/gitpaths.py`.
