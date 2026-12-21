# LWKM | Broncontrole vóór verwerking

Python 3.12, alleen standaardbibliotheek. Voer de opdrachten uit vanaf de hoofdmap met protocol/. Er start geen model.

1. Controleer het overdrachtspakket v10 met `python protocol/preflight.py --kit .`. Het manifest in 04_Balans hoort bij tools/waterbalance/packages.json in Git. Houd de twee oorspronkelijke Frank-archieven in 03_Frank. Voor de bestaande Git-pakketbouwer moeten alle elf ZIP-bestanden samen in één aparte bronmap staan. De bouwer past patch01 op WEL toe.
2. Kopieer run.json naar een eigen configuratie. Controleer de namen van de zes runmappen tegen de feitelijke run en wijzig de kalender. Neem per dagelijkse reeks het relatieve pad met {date} voor YYYYMMDD op. Neem alleen statische bestanden op die gelijk moeten zijn. Laat perioden met afwijkende invoer apart beoordelen.
3. Gebruik `python protocol/preflight.py --config eigen.json --root "D:/runs_LWKM" > bronrapport.json`. Een ontbrekend of leeg dagbestand, ontbrekend statisch bestand of verschil in SHA256 geeft exitcode 2. Inspecteer verschillen op veldniveau. Bij een programmafout is het rapport niet geldig.
4. Draai `python -m unittest discover -s protocol -p test_preflight.py` voor vijf synthetische proeven.

De voorbeeldconfiguratie controleert alleen de aanwezigheid en niet-lege omvang van de dagelijkse laag-1-heads en vergelijkt twee MetaSWAP-bestanden. De namen zijn voorbeelden voor 4.3.3. De overige producten staan ter beoordeling. De test leest geen rasterwaarden en controleert geen duplicaten buiten het opgegeven padpatroon. production_approved blijft altijd false. Afzonderlijke producenten gebruiken nog hun eigen configuraties. Lees voor productie docs/waterbalance/REPRODUCEERBAARHEID.md in de repository.

## Geordende pakketten (v10)

`keten.json` legt de 32 beschreven stappen vast, met afhankelijkheden, archieven, oorspronkelijke starters, producten, reviewpunten, versiegebonden onderdelen en externe invoer. De route begint bij de vastgelegde bron, en kent twee eindproducten: analyse (export) en runmappen (assemblage). De Soil205-startproef is apart. De MET08-build is een alternatief, geen bewezen opvolger van MET07.

Vanaf de hoofdmap van het overdrachtspakket:

```
python protocol/workflow.py plan --target export --target assemblage > plan.json
python protocol/workflow.py verify --target export --target assemblage > controle.json
python protocol/workflow.py prepare --target export --target proef --target msw_hru --target met08_build --out NieuwePakketmap
```

De laatste opdracht verifieert de originele archiefhashes, pakt de benodigde pakketten één keer uit in een nieuwe map en past de vastgelegde WEL-overlay toe. Het resultaat is een lokale distributie. plan.json daarin geeft de relatieve locatie van iedere starter. De mappenstructuur van de server kan afwijken; pas brongebonden configuraties afzonderlijk aan en installeer op de gedocumenteerde locaties. De officiële Git-pakketbouwer controleert aanvullend de repositorybytes. De planner start geen batchbestanden, neemt geen oude productiedata over en geeft geen productiegoedkeuring. De afhankelijkheidsgraaf beschrijft tevens externe bronnen; deze zijn niet automatisch beschikbaar. Zie met name de bestaande MET-kandidaat-runmappen die voor MET07 nodig zijn en de GHB/FLF-bronproducten.

## Eén profiel voor argumentbinding

Gebruik een kopie van run.json met expliciet gekozen runmap, resultatenmap, runlokale AREA, uitvoermap, jaren, IBOUND, koppeltabelmap en Python-interpreter. Bijvoorbeeld:

```
python protocol/bindings.py --config protocol/run.json --stage msw
python protocol/bindings.py --config protocol/run.json --stage dra
python protocol/bindings.py --config protocol/run.json --stage integrated
```

Dit genereert de expliciete argumenten (JSON-lijsten) voor zes bestaande producenten vanuit hun pakketmap; geen shell- of modeluitvoering. De msw-route levert ook de broncontrole met --check-only. De DRA-bronregisters en de Integrated-identiteit blijven pakketgebonden. Uitvoerpad en opvolgende bronbindings moeten bewust aan elkaar worden gekoppeld. De voorbeeldpaden en periode dienen als 4.3.3-referentie. Vaste bronsemantiek en perioden in de producenten, ontbrekende brondata, en een gewijzigde LHM-release vragen afzonderlijke kwalificatie.

Regressie: `python -B -m unittest discover -s protocol -p "test_*.py"`. De releasecontrole, graaf, padbinding en archiefextractie worden synthetisch getest. De lokale prepare-proef gebruikt de daadwerkelijk geleverde archieven.

## Gecombineerde ingang

`python protocol/release.py --config protocol/run.json --target export --target assemblage --out NieuwePakketmap`

Dit combineert de pakketcontrole, de afhankelijke pakketten, de zes argumentbindings en het profiel tot release_plan.json. Laat --out weg voor alleen het plan. Met --scan-sources wordt de bestaande broncontrole op de opgegeven runs_root toegevoegd. Bij ontbrekende/afwijkende bronnen meldt de opdracht exitcode 2 (het diagnostische pakket kan wel zijn klaargezet). Zonder --scan-sources is source_check NOT_RUN. Een andere release-aanduiding of een gelijk label verleent geen vrijgave. review_required en de product-specifieke controles blijven in het plan zichtbaar.

## Uitgebreide reeksinventaris en overdracht (v10)

De 44 rollen in series_reference.json komen uit het Integrated-manifest (2010-2019; 21 MetaSWAP- en 15 MODFLOW-rollen), de vijf dagelijkse BBC-fluxreeksen (1970-2022) en drie head-kalenders. De kalenders zijn productgebonden, geen uniforme periode-eis. Controleer en actualiseer de registratie voor een nieuwe run. De _2-mappen voor FRF, FFF, GHB en WEL in Integrated zijn niet zonder meer uitwisselbaar met de oudere BBC-bronmappen. De oorspronkelijke WEL-manifestselectie per datum wordt niet vervangen door deze inventaris.

```
python protocol/series_inventory.py --root "G:/.../LWKM_run_resultaten_totaal" --registry protocol/series_reference.json --out Inventaris
python protocol/release.py --config eigen.json --target export --target assemblage --series-registry protocol/series_reference.json
```

De eerste opdracht schrijft coverage.json en files.csv (alle gevonden bestanden binnen de kalender, ook duplicaten en lege bestanden). De tweede rapporteert de reeksdekking in het plan. Exitcode 2 bij ontbrekende, lege of dubbele dag/dekadebestanden. Andere datumlabels worden gemeld, niet afgekeurd. De inventaris leest geen rasterinhoud, eenheden of teken. Bij --series-registry wordt het resultatenpad uit het profiel gebruikt. Laat dit argument weg als de broninventaris nog niet is aangepast; de status blijft NOT_RUN.

Extra argumentbindings: mf (inclusief verwijzing naar de msw-basistabel), qdr02 en qdr03. De bronkalenders en pakketinterne identiteitscontroles blijven van toepassing. De QDR04- en Final-starters, audit/export en assemblage hebben nog handmatig te controleren koppelingen; release.py toont deze onder handoff_issues. Voer een plan niet blind uit: bestaande bronpaden kunnen nog naar historische data wijzen. Geen oude serveruitvoer overschrijven.

De wetenschappelijke kruisanalyse kan onafhankelijk van de modelserver worden herhaald:
```
python 06_Controle/kwaliteit/analyse.py --out NieuweAnalyse
```
De drie originele archieven met bronhashes, jaarlijkse rapportage, Qdr-referentie en geselecteerde SVAT-tabellen vormen de invoer. De scriptcontroles verifiëren de tellingen, kalender, koppelsleutels, oppervlakken en coördinaten. De uitkomst is diagnostisch, geen nieuwe hydrologische berekening en geen fysische sluiting.
