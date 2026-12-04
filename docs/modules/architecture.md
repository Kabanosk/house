# Architektura

## Układ repozytorium

```text
core/            neutralny rdzeń (Markdown/YAML): agenci, playbooki, zasady, szablon .house/
adapters/        nakładki: claude-code (skille), codex (AGENTS.md)
bin/house        CLI: setup, doctor, new, adopt, adapt, sync, export, yc
bin/codex-task   uruchamia zadanie przez Codex CLI
houselib/        kod CLI i logiki (Python 3.11+, tylko biblioteka standardowa)
tests/           testy (unittest), podkatalogi lustrzane do pakietów
vendor/skills/   skille zewnętrzne, skopiowane z licencją
contests/        repozytoria konkursów (każde osobne, poza gitem systemu)
contests.yaml    spis konkursów → `bin/house sync` odtwarza je na nowej maszynie
```

Stan jednego konkursu żyje w `contests/<nazwa>/.house/` (tabela plików w
[Konkurs krok po kroku](contest-workflow.md#stan-konkursu-contestsnazwahouse)).

Zmiana narzędzia (np. z Claude Code na inne) to nowa nakładka w `adapters/`, rdzeń zostaje.

## Pakiety `houselib/`

Moduł importuje tylko z własnej warstwy (w tym samym pakiecie) i z warstw niższych. Pilnuje tego
`tests/test_layers.py` (także importy wewnątrz funkcji). Jedyny wyjątek to krawędź `agent.jobs → workflow.leaderboard`
(odpowiedź na `/lb`).

| Warstwa | Pakiet | Zawartość | Opis |
|---|---|---|---|
| 0 | `common` | `fm`, `gitutil`, `secrets`, `paths` | frontmatter, git, wzorce sekretów, katalog danych |
| 1 | `contest` | `spec`, `manifest`, `registry`, `questions`, `identity` | pliki `.house/`, spis konkursów, nazwa i alias konkursu |
| 2 | `signal` | `client`, `store`, `parse`, `read`, `chats`, `host` | [transport, magazyn, dozwolone czaty](signal.md) |
| 2 | `guard` | `shell`, `gitpaths`, `rules`, `signal_rules`, `diff`, `githook` | [guard i hooki git](guard.md) |
| 3 | `bridge` | `notify`, `inbox`, `reader` | łączy Signal z konkursami: pytania, odpowiedzi |
| 4 | `workflow` | `checks`, `merge`, `review`, `exp`, `night`, `export`, `leaderboard`, `epic` | [bramka](checks-and-merge.md), [recenzja](review.md), [eksperymenty](experiments.md), [noc](night.md), [epiki](epics.md) |
| 4 | `agent` | `jobs`, `docker`, `proxy` | [`@claude` w Dockerze](signal-agent.md) |
| 5 | `toolchain` | `doctor`, `setup`, `adapters`, `scaffold`, `context`, `repo_settings` | ta maszyna i narzędzia na niej: [utrzymanie](maintenance.md) |
| 6 | `cli` | `base`, `contest_cmds`, `work_cmds`, `chat_cmds`, `machine_cmds`, `signal_cmds` | parser i komendy `house` |
| 6 | (płaskie) | `hook`, `yc` | wejście Claude Code (`bin/house-hook`), katalog YC |

`houselib/__init__.py` definiuje `HOUSE_ROOT`, jedyną stałą ścieżki (żadna ścieżka nie zależy od głębokości pliku).
W `cli` tylko `cli/base.py` czyta `HOUSE_ROOT`. Stare ścieżki modułów (płaskie `signalstore`, `notify`, …)
nie istnieją i nie ma po nich aliasów.

Testy leżą w `tests/<pakiet>/` (poza `tests/content/` i `tests/integration/`); polecenie uruchomienia jest w
[utrzymaniu](maintenance.md#testy).

Historia zmiany układu: spec [`2026-11-17-package-layout-design.md`](../specs/2026-11-17-package-layout-design.md),
plan [`2026-11-17-package-layout.md`](../plans/2026-11-17-package-layout.md).
