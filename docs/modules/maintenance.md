# Utrzymanie systemu

## Aktualizacja systemu

Zmiany w `core/` albo `adapters/` (np. poprawiony playbook) przenosisz do konkursu przez `house adapt <nazwa>`.
Nadpisuje to wygenerowane pliki (`AGENTS.md`, `CLAUDE.md`, agenci i skille `house-*` w `.claude/`,
`.house/playbooks/`, `.house/protocols/`), ale nigdy specyfikacji, decyzji, pytań, zadań ani raportów.
Co wygenerował, zapisuje w `.house/generated.json` i rusza tylko te pliki: cudze pliki w `.claude/` (np. agenci
drużyny) zostają i nie trafiają do commita. Wygenerowany plik zmieniony ręcznie oraz własny `AGENTS.md`/`CLAUDE.md`
z repo konkursu zostają zachowane jako `*.orig` (z ostrzeżeniem). `house doctor <nazwa>` pokazuje, które
wygenerowane pliki ktoś zmienił.

Ile stałego kontekstu niesie sesja w konkursie (AGENTS.md, opisy skilli i agentów, duplikaty skilli):
`house doctor --context <nazwa>`. Pomiary: [`docs/context-budget.md`](../context-budget.md).
Plan: [`docs/superpowers/plans/2026-11-13-context-and-manifest.md`](../superpowers/plans/2026-11-13-context-and-manifest.md).

## Gdy coś nie działa

| Objaw | Co zrobić |
|---|---|
| `coder-codex` nie istnieje albo kończy się kodem 3 | `house doctor`: brak Codex CLI → `npm i -g @openai/codex && codex login`, potem `house adapt` |
| Agent pisze „$HOUSE_DIR” zamiast ścieżki | `house adapt <nazwa>` (stare wygenerowane pliki) |
| `house export` zatrzymuje się na „possible secrets” | usuń klucz z pliku (i z historii, jeśli trzeba); `--force` tylko przy fałszywym alarmie |
| Agent wraca do sprawdzonego pomysłu | sprawdź, czy `ideas.md` jest uzupełniane; ideator musi je czytać |
| Briefing nie pokazuje zmian | `.house/state.json` → `last_briefing` ustaw na `null`, żeby zebrać wszystko od początku |

## Po zmianie układu pakietów: `~/.local/share/house-runtime`

Opis kroku, nie polecenia do wykonania z automatu. Jednostki systemd (`house-signal-pull.service`) wołają
`~/.local/share/house-runtime/bin/house`, a kontener `house-agent-proxy` montuje ten sam checkout i startuje z komendą
uruchamiającą stary moduł proxy (`python -m` ze starą nazwą modułu). Dopóki `house-runtime` stoi na starym commicie,
nic się nie zmienia. Po przesunięciu go na commit z nowym układem (`houselib/agent/proxy.py`):

1. `docker rm -f house-agent-proxy` albo zostawić odtworzenie kontenera `ensure_proxy`: porównuje komendę kontenera
   z oczekiwaną i tworzy go od nowa (bez tego `--restart unless-stopped` uruchamia nieistniejący moduł).
2. `systemctl --user restart house-signal-pull.timer`.
3. `systemctl --user cat 'house-*'`: w `ExecStart` ma być `.../bin/house …`, bez ścieżek modułów.

## Zasady

- Repo konkursu jest zawsze prywatne. Publicznie tylko przez `bin/house export <nazwa> <katalog>`
  (bez `.house/`, configów agentów i sekretów, ze skanem kluczy API).
- Nazwy konkursów: małe litery i cyfry rozdzielone pojedynczym myślnikiem, np. `techarena-finland-2026`.
- Git: tożsamość ustawiana lokalnie w każdym repo (kopiowana z repo systemu), nigdy globalnie.
- Zmiana narzędzia (np. z Claude Code na inne) = nowa nakładka w `adapters/`, rdzeń zostaje.

## Testy

```bash
python3 -m unittest discover -s tests -t . -v
```

Z korzenia repo i z `-t .`: testy leżą w podkatalogach lustrzanych do pakietów `houselib/`, a bez `-t .` pakiet
`tests/signal/` zasłoniłby bibliotekę standardową `signal`. Jeden moduł: `python3 -m unittest tests.signal.test_signalstore -v`.
Ten sam opis jest w komentarzu `pyproject.toml`.
