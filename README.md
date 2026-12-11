# Lab Scheduler – Plánovač zkušebny

Desktopová aplikace pro plánování testů a rezervace zkušebních zařízení. Nahrazuje sdílený Excel: Ganttův diagram, kontrola kapacit, historie změn a souběžná práce více uživatelů nad sdílenou síťovou složkou, bez serveru.

Stav: ve vývoji, zatím bez spustitelné verze.

## Vývoj

Požadavky: [uv](https://docs.astral.sh/uv/), Windows.

```powershell
uv sync          # stáhne Python 3.12 a závislosti
uv run pytest    # testy
```

Specifikace: [`docs/specs/lab-scheduler.md`](docs/specs/lab-scheduler.md).
