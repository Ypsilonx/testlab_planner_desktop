# Changelog

Všechny podstatné změny projektu. Formát podle [Keep a Changelog](https://keepachangelog.com/cs/1.1.0/),
verze podle [Semantic Versioning](https://semver.org/lang/cs/) (`HLAVNÍ.VEDLEJŠÍ.OPRAVA`; před 1.0 se může měnit cokoli).

## [Nevydáno]

## [0.1.0] – 2026-12-13

První veřejná verze – funkční prototyp před pilotním provozem. Spouští se ze zdrojáků (hotový `.exe` zatím není).

### Přidáno

- Ganttův plán zařízení po dnech: test s více rezervacemi, tažení a změna délky, kontrola kapacity a přetížení,
  karta s detaily, svátky a víkendy, zoom.
- Souběžná práce více uživatelů nad sdílenou složkou (SMB) bez serveru: atomický zápis, zámky, verze a slučování
  souběžných změn, audit log, Zpět / Znovu, režim offline při výpadku sítě.
- Nedostupnost zařízení (dovolená, kalibrace, servis) a stavy zařízení.
- Rozvrh dne po čtvrthodinách pro zařízení „Po hodinách“ (tažení, nový test s časem, souběh v čase).
- Statistiky za období s exportem do Excelu a PDF.
- TV režim pro televizi ve zkušebně (jen pro čtení, přiblížení, automatické obnovování).
- Rozhraní česky, anglicky a německy; svátky podle země laboratoře (CZ, DE, SK).
- Nastavení číselníků (zařízení, projekty, stavy, účely, osoby, druhy nedostupnosti), nápověda F1, legenda.

[Nevydáno]: https://github.com/Ypsilonx/testlab_planner_desktop/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/Ypsilonx/testlab_planner_desktop/releases/tag/v0.1.0
