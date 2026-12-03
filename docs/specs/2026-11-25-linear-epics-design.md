# Linear i epiki zamiast PR-a na zadanie

Status: zaimplementowane w tym PR-ze (moduł: [`docs/modules/epics.md`](../modules/epics.md)). Odstępstwa od szkicu: gałąź epica scala zadania w worktree epica (`house merge` dostaje je przez `epic.target_for`), `house adapt` tylko wypisuje komendy MCP, a statusy zadań epica są w gałęzi epica do czasu scalenia PR-a.

## Problem

Na collabothonie dobiliśmy do ok. PR #80: jedno zadanie to jedna gałąź i jeden PR (lub scalenie), więc historia
`main` jest nieczytelna, a PR-y nic nie mówią o tym, po co powstały. Zadania żyją tylko w plikach
`.house/tasks/T###.md`, które widzi wyłącznie agent.

Dziś `house merge` scala gałąź zadania lokalnie (`git merge --no-ff`) do bieżącej gałęzi. PR-y powstają poza `house`
(agent otwiera je sam), więc nic ich nie grupuje.

## Decyzje

- **Jednostką PR-a jest epic**, nie zadanie. Epic to jeden temat (np. "upload zdjęć"), zwykle 2–8 zadań.
- **Linear** (oficjalny MCP, plan Free) trzyma epiki i ich status. Jeden team na wszystkie konkursy, jeden Project
  na konkurs, epic to parent issue w Projekcie, milestone'y Projektu odpowiadają `timeline` ze `spec.yaml`.
- **Zadania nie są osobnymi issues.** Plan Free ma limit 250 issues na workspace. Zadania to lista kontrolna w opisie
  epica. Sub-issue zakładamy tylko wtedy, gdy zadanie ma osobnego właściciela albo blokuje inny epic.
- **Kryteria akceptacji zostają w repo.** `.house/tasks/T###.md` i zamrożone `.house/checks/` pozostają bramką.
  Zadanie dostaje pole `epic` (klucz issue, np. `KAB-12`). Linear dostaje link, status i wynik, nie kryteria.
- **GitHub: tylko squash.** `house new` i `house adopt` ustawiają to w repo przez `gh api`.

## Przepływ

1. Plan (`/house-plan`): koordynator tworzy epiki w Linearze (parent issue w Projekcie konkursu) i przypisuje zadaniom
   `epic:`. Zadania epica są sekwencyjne (zgodnie z regułą "równolegle tylko niezależne").
2. Praca: jeden agent i jeden worktree na epic, gałąź `<klucz>-<slug>` (np. `kab-12-upload-zdjec`), co łączy PR z
   issue w Linearze. Różne epiki mogą iść równolegle, do `limits.max_parallel_agents`.
3. `house merge <konkurs> T###` scala zadanie do **gałęzi epica** (nie do `main`) po tych samych sprawdzeniach co dziś.
4. Epic gotowy (wszystkie zadania `merged`/`done`, sprawdzenia zielone): `house epic ship <konkurs> KAB-12` pushuje gałąź i
   otwiera **jeden PR** z tytułem epica i listą zadań w opisie. Scalanie: squash do `main`.
5. Statusy w Linearze zmienia agent przez MCP: rozpoczęty, w review (PR otwarty), zrobiony (PR scalony).

## Zmiany w repo `house`

| Obszar | Zmiana |
|---|---|
| `core/templates/house/tasks/TEMPLATE.md` | pole `epic` |
| `core/templates/house/spec.yaml` | sekcja `linear: {team, project}` |
| `houselib/merge.py` | cel scalenia to gałąź epica; `main` tylko dla zadań bez epica (zgodność wstecz) |
| `houselib/epic.py`, `house epic` | `ship` (push i PR), `status` |
| `houselib/scaffold.py` (`house new`, `house adopt`) | `gh api` na ustawienia repo (patrz niżej) |
| `houselib/adapters.py` (`house adapt`) | dopisanie serwera MCP Linear dla Claude Code i Codexa |
| `core/agents/coordinator.md`, playbooki, skille `house-plan`, `house-run`, `house-status` | epiki zamiast PR-a na zadanie |
| `houselib/guard.py` | zakaz `gh pr merge` w trybie merge-commit i `--rebase`; zakaz scalania PR-a poza `--squash` |
| testy i `docs/modules/` | nowy moduł `epics.md`, zmiany w `checks-and-merge.md` |

## Ustawienia repo przy inicjalizacji

`house new` i `house adopt` wywołują `gh api -X PATCH repos/<owner>/<repo>` z polami `allow_squash_merge=true`,
`allow_merge_commit=false`, `allow_rebase_merge=false`, `delete_branch_on_merge=true`,
`squash_merge_commit_title=PR_TITLE`, `squash_merge_commit_message=PR_BODY`. Przy braku `gh`, remote'a na GitHubie
albo uprawnień komenda nie przerywa tworzenia repo: wypisuje ostrzeżenie i polecenie do ręcznego uruchomienia.
Istniejących repo nie zmieniamy automatycznie.

## Połączenie z Linearem

- Claude Code: `claude mcp add --transport http linear-server https://mcp.linear.app/mcp`, potem `/mcp` i OAuth.
- Codex: `codex mcp add linear --url https://mcp.linear.app/mcp` (wymaga `experimental_use_rmcp_client = true`
  w `~/.codex/config.toml`). `house adapt` pokazuje te komendy i nie zapisuje tokenów.
- Agenci tylko czytający (judge, researcher) dostają `https://mcp.linear.app/mcp/readonly`.
- OAuth robi człowiek; `house doctor` sprawdza, czy serwer MCP jest skonfigurowany.

## Otwarte pytania

1. Czy `house merge` zadania do gałęzi epica ma robić `--no-ff` (jak dziś), skoro epic i tak idzie squashem?
2. Co z konkursami optymalizacyjnymi: tam jednostką jest eksperyment (`house exp`), więc epiki mogą nie mieć sensu.
   Proponuję zostawić je bez zmian.
3. Zachowanie `house merge` dla zadań bez `epic` zostaje jak dziś, dopóki nie wyłączymy go flagą w `spec.yaml`.
4. Limit 250 issues: czy archiwum się do niego liczy? Dokumentacja Linear tego nie mówi, do sprawdzenia na koncie.
