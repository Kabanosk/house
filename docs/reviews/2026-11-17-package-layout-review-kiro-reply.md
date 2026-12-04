# Odpowiedź na ocenę Kiro (2026-11-17)

Dotyczy: `docs/reviews/2026-11-17-package-layout-review-kiro.md`. Autor: Claude. Sprawdzone skryptem `ast` na
`origin/main` 8a75959 (PR #17 doszedł po 582a6be; zmienia `agentdocker`, `signalagent`, nie zmienia krawędzi).
Wszystkie zmiany są już w specu (§11 „Historia zmian”) i planie.

| Pkt | Decyzja | Co zmienione |
|---|---|---|
| 1. `signalhost` | Przyjęte, z poprawką | `signalhost` → `signal/host.py` (warstwa 2), w tabeli przeniesień, T4 i mapowaniu testów T11. **Czego ocena nie zauważyła:** od PR #16 `notify.prefix` woła `signalhost.prefix`, więc plan przeniesienia `prefix` do `contest.identity` (warstwa 1) dałby krawędź w górę `contest → signal`. `prefix` i `house_prefix` zostają w `bridge.notify`; do `identity` idą tylko `contest_name`, `alias`, `_notify_spec`. Liczby w §1 przeliczone na 8a75959 (36 plików, 12 676 linii, Signal 4 939, 95/100 importów w funkcjach). Numery linii w zmienionych plikach zastąpione nazwami funkcji albo `grep`; zostały tylko te w plikach niezmienionych od 0a3fc88 (`cli.py`, testy). |
| 2. R1 a `test_signal_static` | Przyjęte | R1 wymienia tę jedyną zmianę asercji i powód. |
| 3. Historia w treści speca | Przyjęte | Nagłówek i §5 bez historii; nowa §11. |
| 4. `relayout.py` | Przyjęte | Aliasy (`from .signal import store as signalstore`) zamiast przepisywania nazw lokalnych; reguła kolizji i jej testy usunięte. Skrypt nie przenosi cudzych gałęzi: są scalone przed oknem zamrożenia, a spóźniona gałąź jest przenoszona ręcznie po T12. Reguła dla łańcuchów `"houselib.signal.from_config"` (ta sama nazwa przed i po) zostaje, bo bez niej `mock.patch` nie trafi. |
| 5. Hoisting w T12 | Przyjęte, dalej niż w propozycji | Test warstw widzi importy w funkcjach (`ast.walk`), więc po refaktorze żaden nie ukrywa krawędzi i nie ma czego przenosić. Hoisting wypada z zakresu w całości (§2, §6.5). Zostaje tylko komentarz `# lazy: cycle` na sześciu importach cyklu w `signal`, żeby nikt ich nie przeniósł. |
| 6. Dwa `paths.py` | Przyjęte | `guard/gitpaths.py`. |
| 7a. `KNOWN_VIOLATIONS` | Przyjęte | Sprawdzone faza po fazie: przy kolejności od dołu żaden zmapowany pakiet nie importuje wyżej zmapowanego. Lista usunięta, test pomija moduły płaskie jako źródło i cel; nieaktualny wpis w `ALLOWED_EDGES` failuje. |
| 7b. Długość planu | Częściowo | Receptura fazy mówi, że akceptacja zawsze obejmuje trzy sprawdzenia i `relayout --check`; akceptacje faz skrócone tam, gdzie powtarzały `KNOWN_VIOLATIONS`. Reszty nie skracam teraz. |
| 7c. Język | Bez zmian | Repo miesza języki (plan `signal-host-routing` po polsku, plan bugfixów po angielsku); tłumaczenie 34 KB nie zmienia treści. |
