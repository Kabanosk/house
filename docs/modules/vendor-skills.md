# Skille zewnętrzne (`vendor/skills/`)

Skopiowane bez zmian, z licencją i `ATTRIBUTION.md`. Agenci czytają je po ścieżce z `vendor/skills/` (profile
w `core/agents/` wskazują plik); `house adapt` nie kopiuje ich do konkursów, żeby ich opisy nie zajmowały kontekstu
każdej sesji (stare kopie identyczne z `vendor/` usuwa).

| Skill | Źródło | Kto używa |
|---|---|---|
| `codebase-design` | Matt Pocock (MIT) | coordinator przy planowaniu modułów, judge przy review struktury |
| `frontend-design` | Anthropic (Apache-2.0) | coder przy zadaniach z UI |
| `webapp-testing` | Anthropic (Apache-2.0) | judge: Playwright, zrzuty ekranu, błędy konsoli w demo |
| `no-ai-slop` | Peter Yang (MIT) | pitch: skrypt, slajdy, README bez „AI slop” |
| `second-opinion` | Jens van Bellen (MIT) | podstawa `house review`; interaktywnie: niezależna opinia innego modelu |
| `video-director` | win4r (MIT) | pitch: reżyseria filmiku (hak w 3 s, `timeline.json`, kontrola `qa_video.py`) |
| `ui-ux-pro-max` | Next Level Builder (MIT) | coder przy UI: style, palety, zasady UX, dostępność (skrypty w Pythonie, bez zależności) |
| `design-system` | ClaudeKit, z repo `ui-ux-pro-max-skill` (MIT) | pitch: tokeny i wygląd slajdów |
| `slides` | ClaudeKit, z repo `ui-ux-pro-max-skill` (MIT) | pitch: struktura slajdów (korzysta z `../design-system`, więc oba muszą leżeć obok siebie) |
| `product-marketing` | Corey Haines, `marketingskills` (MIT) | pitch: kontekst produktu (ICP, pozycjonowanie, konkurencja) |
| `copywriting` | Corey Haines, `marketingskills` (MIT) | pitch: skrypt, wstęp README, tekst slajdów |
| `launch` | Corey Haines, `marketingskills` (MIT) | pitch: zdanie ogłaszające projekt |
| `copy-editing` | Corey Haines, `marketingskills` (MIT) | pitch: redakcja tekstów po `no-ai-slop` |
| `humanizer` | Siqi Chen / blader (MIT) | pitch: ostatnie przejście po tekstach, usuwa ślady AI |

Aktualizacja: sklonuj źródło na nowo i podmień folder (nie edytuj w miejscu).

`remotion-best-practices` (oficjalny skill Remotion, budowanie filmiku w kodzie) **nie** jest w `vendor/`, bo jego
repo nie ma licencji pozwalającej na kopiowanie. `house setup` pobiera go na każdej maszynie z
[remotion-dev/skills](https://github.com/remotion-dev/skills) do `~/.claude/skills/` (cache w `~/.cache/house/`,
offline zostaje poprzednia kopia). Remotion jest darmowy dla osób prywatnych i firm do 3 osób. Zasady filmiku
i nadpisania obu skilli: [`core/protocols/demo-video.md`](../../core/protocols/demo-video.md).

`taste-skill` ([Leonxlnx/taste-skill](https://github.com/Leonxlnx/taste-skill), coder przy nowych stronach
firmowych i landingach) też **nie** jest w `vendor/`. Kod ma na MIT, ale 38 z jego 40 MB to zasoby, w tym 413
zdjęć stockowych na licencji Unsplash i licencjach Wikimedia Commons, których MIT nie obejmuje (Unsplash zabrania
ich zbierania i rozpowszechniania jako kolekcji). `house setup` pobiera go jak Remotion: do `~/.claude/skills/`,
cache w `~/.cache/house/taste-skill`.
