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

## Configureerbare overdracht met behoud van de referentie (v11)

De oorspronkelijke pakketten en hun historische hashes blijven de reproductieautoriteit.
Voor vier producenten is daarnaast een padgebonden variant beschikbaar. Deze wijzigt
uitsluitend de parser, de bron- en uitvoerpadbinding en (bij export) de controle van
de werkelijk aangewezen eindcontrolerapportage. QDR04 en Final schrijven door de gewijzigde
broncode een nieuwe productidentiteit. De oude opvolgers accepteren die identiteit
dus niet automatisch. Verander de bevroren verwachte identiteiten niet bij wijze van
routine: een nieuwe referentie vereist inhoudelijke kwalificatie en nieuwe bewijsstukken.

```
python protocol/release.py --config eigen.json --target export --path-bound --out NieuwePakketmap
```

De map NieuwePakketmap bevat de oorspronkelijke pakketten en afzonderlijk
`path_bound/qdr04`, `path_bound/final`, `path_bound/audit` en `path_bound/export`.
De nieuwe release_plan.json bevat opdrachtargumenten, werkmappen en de oude en nieuwe
bronhashes. De gewone starters zijn NIET aangepast; gebruik voor deze varianten
de expliciete command-lijst in het plan. Pakketvoorbereiding is geen uitvoering.

De optionele sleutel `handoff_inputs` in eigen.json bindt eerder geproduceerde,
gekwalificeerde mappen. Toegestane sleutels zijn integrated, qdr02, qdr03, qdr04,
final en audit. Zonder override wordt output_root/stage verwacht. Gebruik voor
exact hergebruik bij voorkeur de originele, nog aanwezige productie-uitvoer.
Bijvoorbeeld (controleer de daadwerkelijke serverpaden):

```json
"handoff_inputs": {
  "integrated": "G:/.../LWKM_rebuilds/WB_Integrated_v01_20261202",
  "qdr02": "G:/.../LWKM_rebuilds/QDR_v02p02_20261204",
  "qdr03": "G:/.../LWKM_rebuilds/QDR_v03_20261204",
  "qdr04": "G:/.../LWKM_rebuilds/QDR_v04_20261204",
  "final": "G:/.../LWKM_rebuilds/WB_Final_v01_20261208"
}
```

Vóór uitvoering van een overgedragen stap:
```
python protocol/handoff.py --config eigen.json --stage final --variants NieuwePakketmap/path_bound > overdracht_final.json
```
Dezelfde controle is beschikbaar voor qdr04, audit en export. Exitcode 2 betekent
afwijkende/onvolledige overdracht. Een match controleert de aangewezen referentierapporten
en aanwezigheid van de benodigde caches en tabellen; geen hashcontrole op alle grote
caches of hydrologische validatie. De oorspronkelijke producent controleert die
als onderdeel van de werkelijke verwerking. Het blijft een bevroren referentietoets.
Een nieuwe uitvoeridentiteit mag pas worden toegelaten na afzonderlijk vastgelegde
kwalificatie, niet door automatische actualisering van de verwachte hashes.

De auditvariant kan de drie vastgelegde koppeltabellen expliciet uit membership_dir
lezen. De exportvariant vereist bij de centrale argumentbinding een controlemap
met status.json, table_checks.json en impact_42.csv, en vergelijkt die inhoudelijk
met de bevroren audit. De uitvoer van de padgebonden eindcontrole van exact dezelfde
Final-productie kan zo expliciet worden doorgegeven. De 118/65-kolomprojectie en
donor- en HRU-controles zijn onveranderd.

### SWAP-assemblage

Maak een afzonderlijke assembly-specificatie met source_directories (swp, bbc, dra,
met), receipts (swp09, swp_old_bbc, met07; ieder file en sha256), output_directory
en report_directory. Geef de werkelijke absolute Windows-paden op; de BBC-, SWP-
en MET-paden moeten exact overeenkomen met de bronpaden in de respectieve receipts.
De bestaande frozen hashes voor BBC10 en MET07 blijven verplicht. Gebruik de
oorspronkelijke assembly_config.json uit het uitgepakte assemblagepakket als template:

```
python protocol/assembly_binding.py --template <oorspronkelijke-config.json> --spec <eigen-spec.json> --out <nieuwe-config.json>
python assemble_received_hrus.py --config <nieuwe-config.json> --hrus <gekozen-proef-HRU>
```

De tweede opdracht is een daadwerkelijke, afzonderlijk te plannen assemblage, geen
SWAP-modelrun. Voor de bevroren kandidaat blijft de ontvangende software de drie
receipts en de individuele assets toetsen; er is geen vierde ontvangstbewijs voor
DRA toegevoegd aan deze specifieke assembler. De configgenerator voert zelf geen
receipt- of HRU-bestandscontrole uit. Gebruik niet automatisch de landelijke
variant. Een volgende LHM-release en nieuwe BBC/MET-receipts vragen vrijgave van
de aangepaste assemblage.

### Testen zonder server

```
python -B -m unittest discover -s protocol -p "test_*.py"
python protocol/verify_variants.py --out variant_test_nieuw.txt
python protocol/report_probe.py --out reportprobe_nieuw.json
```

24 protocoltests, de 34 oorspronkelijke pakketsuitegevallen, vier CLI-helpcontroles,
een afzonderlijk drietal fixture-SVATs/twee HRUs met alle acht uitgebreide/compacte
tabellen op verplaatste locaties (gebaseerd op de originele exportfixtures), weigering
bij gewijzigde auditinhoud en bij gewijzigde auditdatabinding. De ontvangen
rapportarchieven zijn afzonderlijk tegen de frozen handoff getoetst, zonder te doen
alsof ze de landelijke cache- en tabelbestanden bevatten. Zie report_probe_result.json.

## Kwalificatie van een volgende LHM-release (v12)

Kopieer run.json en series_reference.json; leg modelbuild, runperioden, bronpaden
en gewijzigde outputrollen vast. Gebruik een nieuwe uitvoermap. Behoud de exacte
drie bevroren koppeltabellen. Een andere gzip-serialisatie is ook niet toegelaten
door de historische producenten; herstel dan de oorspronkelijke bestanden.

```
python protocol/qualify_release.py baseline --out referentie_nieuw.json
python protocol/qualify_release.py candidate --config eigen.json --series eigen_reeksen.json --scan-series --wel eigen_wel_manifest.csv --roles eigen_bronrollen.csv --evidence-root Bewijs --out kandidaat.json
```

De baseline herleest vier originele archieven met vastgelegde hashes. De
427.656 SVATs, 10.242 HRUs en 20.934 verdachte SVATs worden gecontroleerd.
Voor alle 10.242 HRUs komt het actuele oppervlak uit de bewaarde H-tabel
exact overeen met de som van de actuele A-oppervlakken per frozen HRU.
Zeven SVAT-oppervlakken verschillen van het historische oppervlak in de
koppeltabel; samen +3.374.323 m2. Behoud beide grondslagen. De actuele A-tabel,
niet het historische oppervlak, is de vergelijkingsbasis voor een nieuwe run.
De oorspronkelijke landelijke AREA-invoer is niet lokaal aanwezig.

De kandidaat vergelijkt de drie bevroren bestanden op bytes (bij afwijking
ook op records), alle runlokale AREA-tabellen op geselecteerde identiteit,
coördinaten en actuele oppervlakken, mod2svat op onderlinge bytegelijkheid,
IBOUND op de historische hash, reeksconfiguraties op kalender en padpatronen
en optioneel de reeksdekking, de dagelijkse WEL-selectie en de verklaringen
voor de bronrollen. Een veranderd actueel oppervlak vraagt review, een
verplaatste of ontbrekende geselecteerde SVAT blokkeert ongewijzigd hergebruik.
Een andere mod2svat- of IBOUND-hash vraagt inhoudelijke beoordeling. Nooit
op basis van deze toets automatisch herclusteren of donoren vervangen.

Kopieer source_roles_candidate_template.csv naar eigen_bronrollen.csv.
Vul per rol de grootheid, eenheid, teken, temporele en ruimtelijke grondslag
in op basis van de nieuwe modeldocumentatie en runbestanden. Verwijs naar een
bewijsbestand onder Bewijs met SHA256. Vergelijk met source_roles_reference.csv.
De semantiek van Qsimcorrmf is in de referentie niet afdoende vastgesteld.
Een overeenkomende verklaring en hash bewijzen niet de juistheid van de
verklaring. De WEL-CSV bevat date (YYYYMMDD), source_type (NATIVE of
RECONSTRUCTED_CANDIDATE), path. In 1970-2022 telt de oorspronkelijke manifest
7.304 native en 12.054 gereconstrueerde kandidaatdagen; geen gelijkwaardige
fysische kwalificatie. De historische volledige manifest gaat t/m 2025.

Exitcode 2: blokkade, 3: beoordeling nodig (ook als alle structurele controles
slagen). Nooit automatische productieacceptatie. Zonder optionele scans zijn
de betreffende toetsen NOT_RUN; zonder bewijs geen vrijgave. De toets leest
geen rasterwaarden of -headers, controleert niet alle statische bronnen en
verifieert geen native WEL-prioriteit. Voor geometrie, volumebalans, teken,
klimatologische grondslag, Qdr-verdeling, donorimpact, SWAP-bestanden en
nieuwe productidentiteiten is aparte review nodig. Gebruik hiervoor het
review_register_template.csv, afgeleid van de 32 ketenstappen. Vul per stap
ook versie, bewijsbestand met hash, beoordelaar, datum en besluit in. Dit
register vervangt de bestaande productkwalificaties niet.
