# Epiki i Linear

Jeden epic to jedno issue w Linearze, jedna gałąź i **jeden PR** scalany do `main` jako squash. Zadania (`T###`)
są krokami wewnątrz epica. Dzięki temu historia `main` ma jeden czytelny commit na temat, a nie PR na zadanie.
Specyfikacja: [`docs/specs/2026-11-25-linear-epics-design.md`](../specs/2026-11-25-linear-epics-design.md).
Protokół dla agentów: `core/protocols/epics.md`. Włącza się przez `linear.team` w `.house/spec.yaml`; bez tego
wszystko działa jak dotąd.

## Przepływ

1. Plan (`/house-plan`): koordynator grupuje zadania tematycznie w epiki, zakłada je w Linearze (parent issue w Projekcie
   konkursu, zadania jako lista w opisie, nie osobne issues) i wpisuje `epic: KAB-12` w plikach zadań.
2. `house epic start <konkurs> KAB-12 <slug>`: gałąź `kab-12-<slug>` i worktree `.worktrees/epic-kab-12`.
3. Praca: worktree zadania startuje z gałęzi epica. `house merge <konkurs> T###` scala zadanie **do gałęzi epica**
   (te same sprawdzenia, ta sama bramka); `main` się nie zmienia. Zadania bez `epic` scalają się jak dotąd.
4. `house epic ship <konkurs> KAB-12 "KAB-12 tytuł"`: gdy wszystkie zadania są `merged`/`done`, pushuje gałąź i otwiera
   jeden PR. Scalanie: `gh pr merge --squash`.

## Komendy

| Komenda | Co robi |
|---|---|
| `house epic start <konkurs> KAB-12 <slug>` | tworzy gałąź i worktree epica |
| `house epic status <konkurs> KAB-12` | zadania epica i ich statusy |
| `house epic ship <konkurs> KAB-12 [tytuł]` | push i PR; odmawia, gdy któreś zadanie nie jest `merged`/`done` |
| `house repo-settings <konkurs>` | GitHub: tylko squash, usuwanie gałęzi po scaleniu (robi to też `house new`/`adopt`) |

## Ustawienia repo

`house new` i `house adopt` ustawiają przez `gh api`: `allow_squash_merge=true`, `allow_merge_commit=false`,
`allow_rebase_merge=false`, `delete_branch_on_merge=true`, tytuł i opis squasha z PR-a. Bez `gh`, bez remote'a na GitHubie
albo bez uprawnień admina tworzenie repo się udaje, a komunikat podaje komendę do ręcznego uruchomienia. Istniejących repo
nie zmieniamy automatycznie. Guard odmawia `gh pr merge` bez `--squash`.

## Linear (MCP)

Oficjalny serwer `https://mcp.linear.app/mcp`, OAuth robi człowiek raz. `house adapt` przy ustawionym `linear.team` wypisuje
komendy: Claude Code `claude mcp add --transport http linear-server https://mcp.linear.app/mcp` i `/mcp`; Codex
`codex mcp add linear --url https://mcp.linear.app/mcp` (z `experimental_use_rmcp_client = true`). House nie zapisuje tokenów.
Plan Free: 250 issues na workspace, 2 teamy, MCP w cenie. Jeden team na wszystkie konkursy, Project na konkurs.

## Ograniczenia

- Statusy zadań epica żyją w gałęzi epica do czasu scalenia PR-a, więc `house night` i briefing czytające `main` ich nie widzą
  (`house epic status` pokazuje stan).
- Konkursy optymalizacyjne (`house exp`) nie używają epików.
