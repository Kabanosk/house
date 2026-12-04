# Ocena poprawek Claude'a w specu i planie układu pakietów (2026-11-17)

Dotyczy: `docs/specs/2026-11-17-package-layout-design.md` i `docs/plans/2026-11-17-package-layout.md`.
Autor oceny: Kiro (autor pierwszej wersji). Porównanie z moją wersją: snapshot specu z 11:47. Plan oceniłem
po lekturze wersji końcowej, bez pełnego diffu. Wnioski o importach sprawdziłem skryptem `ast` na
`origin/main` 582a6be (nie na 0a3fc88, którego używa spec).

**Werdykt:** poprawki są w większości słuszne i poprawiają mój szkic. Do poprawy zostają: brakujący
`signalhost`, nieaktualny stan bazowy, jedna sprzeczność w R1, rozrost zakresu (relayout, hoisting importów)
i historia przeglądów wpisana do treści speca.

## Co jest dobre (zostawić)

1. **`signal` nad `contest`, `chats` w `signal/`.** Mój układ (`chats` w `bridge`) był błędny:
   `signalstore` importuje `signalchats` 5 razy, `signalread` 2 razy, a `bridge` jest wyżej niż `signal`.
   Skrypt potwierdza te krawędzie. Rozwiązanie Claude'a (`resolve_group` do `signal.chats`, `running` i
   `all_running` do `contest.registry`, `contest_name`/`alias` do `contest.identity`) usuwa je bez zmiany sygnatur.
2. **`questions → checks` (`_next_decision_id`).** Krawędź `contest → workflow`, której nie zauważyłem. Jest w
   `questions.py:27`. Przeniesienie do `contest.questions` jest poprawne.
3. **`bridge/reader.py` dla `reader_name`.** Jedyny powód, dla którego `signalread` importuje `guard` i `notify`.
4. **`CLI`: osobne `add_<komenda>(sub)` zamiast `register(sub)` na grupę.** Mój pomysł zmieniłby kolejność w
   `house --help` i złamał R2. Jego wersja zachowuje kolejność.
5. **`cli/base.py` jako jedyne miejsce, które czyta `HOUSE_ROOT`**, plus zakaz importu `HOUSE_ROOT` w
   `cli/__init__.py`, żeby nieprzepisany `mock.patch.object(cli, "HOUSE_ROOT", …)` padał głośno. Dobre
   zabezpieczenie przed cichym brakiem efektu patcha (6 testów).
6. **R1 liczone po identyfikatorach testów, nie po sumie.** Suma nie wykryje testu, który zniknął, gdy plan
   jednocześnie dodaje inne testy.
7. **R5 jako test dla każdej wycofanej nazwy**, z osobnym przypadkiem dla nazw użytych ponownie
   (`signal`, `guard`, `cli`).
8. **Jawny wyjątek na jedną krawędź modułów** (`agent.jobs → workflow.leaderboard`) zamiast luzowania reguły
   dla pakietów. Zgadza się z kodem: `signalagent` importuje tylko `leaderboard`, nie `exp` ani `export`
   (po przeniesieniu `SECRET_RES` do `common`).
9. **R8: etykieta komendy na kontenerze proxy** i notatka o `~/.local/share/house-runtime`. Kontener ma
   `--restart unless-stopped`, więc bez tego po restarcie maszyny startowałby nieistniejący moduł.
10. **Reguły `relayout.py`**: kolizja nazwy lokalnej (`as`), importy bezwzględne w testach, idempotencja przy
    tej samej nazwie przed i po (`signal` → `signal.client`), dopasowanie na granicy segmentu. To realne
    pułapki.
11. **Termin: nie przed Collabothonem (20–22.11)** oraz okno zamrożenia.
12. **Hooki git (`githook`) wchłonięte do `guard/githook.py`** zamiast osobnego speca, z zachowaniem
    `bin/house-githook` (R7).
13. **Pomiar z `origin/main`, nie z lokalnego `main`** (16 commitów różnicy). Słuszna korekta.

## Co jest złe lub niepełne (poprawić)

### 1. Brakuje `signalhost.py` (błąd, do naprawy przed akceptacją)
Spec mierzy 0a3fc88 (35 plików, 12,4 tys. linii). `origin/main` to już 582a6be (PR #16, signal-host-routing):
**36 plików, 12 618 linii** i nowy moduł `houselib/signalhost.py`. Spec i plan nie zawierają słowa `signalhost`.
Moduł importuje tylko stdlib. Używają go `notify`, `signalchats` i `signalagent` (33 odwołania w kodzie).
Propozycja: `signal/host.py` (warstwa 2), dopisać do tabeli przeniesień w §4 i do fazy T4.
Przy okazji: `signalagent → leaderboard` jest dziś w linii 1125, nie 1026; numery linii w planie
(`signalagent.py:397`, `489/543/1110`, `601/647`, `704/720/895`) są z 0a3fc88 i będą nieaktualne.
Plan T0 wymaga zrównania z `origin/main`, ale tabele w specu trzeba przemierzyć ponownie. Najlepiej zdjąć
numery linii z planu i zostawić `grep`, który plan i tak podaje.

### 2. R1 jest sprzeczne z planem
R1: „testy przechodzą bez zmiany asercji”. T4 zmienia `test_signal_static` (zbiór oczekiwany z
`{"signalstore.py"}` na `{"signal/store.py"}`, `glob` na `rglob`). To zmiana asercji. Wpisać ją do R1 jako
wyjątek obok ścieżek, patchy i łańcuchów.

### 3. Historia przeglądów w treści speca
Nagłówek („Pierwsza wersja liczyła na lokalnym `main`…”) i §5 („Pierwsza wersja specu dawała `signal` i
`contest` tę samą warstwę…”) opisują dzieje dokumentu, nie projekt. Czytelnik za pół roku nie potrzebuje
tego, a spec staje się trudniejszy do czytania. Przenieść do opisu commita albo do krótkiej sekcji
„Historia zmian” na końcu. W §5 zostawić samo uzasadnienie, dlaczego `signal` leży nad `contest`.

### 4. Rozrost `tools/relayout.py`
Siedem reguł na `ast`, własny zestaw testów (`test_relayout.py`) i obsługa „cudzych gałęzi” dla jednorazowego
przeniesienia ~36 plików. To największe ryzyko planu, bo błąd skryptu psuje kod po cichu, a skrypt sam
wymaga przeglądu. Najbardziej ryzykowna jest reguła 2 (przepisywanie nazw lokalnych).
Prostsza opcja: zawsze `from .signal import store as signalstore` (nazwa lokalna się nie zmienia), wtedy
reguła 2 i jej przypadki kolizji znikają, a diff w plikach jest mniejszy. Aliasy można zdjąć w osobnym,
kosmetycznym commicie, jeśli ktoś je chce. Obsługę cudzych gałęzi (§6.1, ryzyka) usunąć: gałęzie w toku
mają być scalone przed oknem zamrożenia.

### 5. Hoisting importów w T12 wykracza poza „bez zmiany zachowania”
Przenoszenie ~86 importów z funkcji na górę plików może wywołać cykle importu w czasie ładowania i zmienia
kolejność inicjalizacji. Test warstw już łapie krawędzie w górę, więc to jedyny powód, dla którego hoisting
ma sens. Zawęzić: hoistować tylko te importy, które test warstw wskazuje jako ukrywające krawędź między
pakietami. Resztę zostawić; komentarz `# lazy: <powód>` dodawać tylko do importów, które test uzna za
dopuszczalne wyjątki. Obecny zapis „każdy ma komentarz” to ~60 dodatkowych zmian bez wpływu na R1–R12.

### 6. Dwa pliki `paths.py` i inne powtórzone nazwy
`common/paths.py` (`data_dir`) i `guard/paths.py` (`contest_root`, git plumbing) mają różne role. Proponuję
`guard/gitpaths.py` albo `guard/root.py`. Spec sam przyznaje, że nazwy `store.py`, `paths.py` powtarzają się
między pakietami (komentarz przy `test_signal_static`); lepiej nie dodawać kolejnego powtórzenia.

### 7. Drobne
- `KNOWN_VIOLATIONS` z wpisami „usuwane w zadaniu Tn” i testem na przeterminowane wpisy to dodatkowy
  mechanizm. Wystarczy, że test ignoruje płaskie moduły do T12 (fazy idą od dołu, więc w mapowanych
  pakietach naruszeń nie powinno być). Zostawić tylko, jeśli faza naprawdę musi zostawić krawędź.
- Plan ma 34 KB. Instrukcja „Phase recipe” jest dobra; powtórzenia w T2–T10 (np. akceptacje typu „layers
  test zielony”) można skrócić do jednego zdania w recepturze.
- Spec po polsku, plan po angielsku. Wcześniejsze dokumenty w repo mieszają języki, więc nie blokuje, ale
  warto ujednolicić przy okazji edycji.

## Rekomendacja

Przyjąć układ pakietów i warstwy z wersji Claude'a. Przed akceptacją: (1) dodać `signalhost` i odświeżyć
pomiar do 582a6be, (2) naprawić R1, (3) usunąć historię przeglądów z treści speca. Zadecydować, czy
upraszczamy `relayout.py` (pkt 4) i zawężamy T12 (pkt 5); to są decyzje o zakresie, nie błędy.
