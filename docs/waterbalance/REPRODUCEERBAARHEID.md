# Reproduceerbaarheidsregister LWKM-waterbalans

Versie 8 december 2026. Beschrijft de bestaande productie en controles op de NHI-server en de lokale verificatie bij afsluiting. De inhoudelijke kwalificatie staat in [kwalificatiematrix.csv](kwalificatiematrix.csv). De operationele route gebruikt bestaande outputs. Gebruik de volledige reconstructieroute uitsluitend voor een geautoriseerde nieuwe productie.

## Bronnen en identiteit

| Bron | Periode en ruimtelijke basis | Vindplaats en binding |
|---|---|---|
| IMODFLOW.ZIP | Oorspronkelijke Fortran voor onderzochte LHM-runs | Projectarchief, SHA-256 `9f50b09908a91cf2459899c128390dbff9bd4aa6f4cf84872a5537488ebb2ad9`. Zie eigenaarbesluit `LWKM-LHM-SOURCE-20261110-01` in commit `5909b182a2a932233d5ade9148a867d6d2db2fdf`. |
| Runlokale MetaSWAP-invoer | `run_1970_1979\metaswap\area_svat.inp`, 645.582 SVATs. Runlokale `mod2svat.inp` en relevante kg-/runparameters voor mappings | Onder LHM433-runs, AREA-hash in Integrated identity en per-run toets in QDR v03. De bronlocatie per run blijft zichtbaar. Gebruik geen svat_border voor deze populatie. |
| IBOUND laag 1/laaggeometrie | 250 m, cel en laag | `E:\LHM_4.3.3\Data\2_Model_Input\modflow\bnd\ibound_l1.idf`; overige geometrie in WEL-pakket `geometry.csv`. |
| WEL-dagbronnen | 1970–2025. Native 1970–1979 en 2010–2019. Gereconstrueerd 1980–2009 en 2020–2025 | Run- en invoerrecords/IPF-tijdreeksen, productie- en geometrie-manifesten in WEL-serverrapport. Integrated bevat de exacte ontvangen `wel_manifest.csv` voor de klimaataggregatie. |
| Dagelijkse MODFLOW IDF's | FLF, faces, oude QLAT, GHB, DRN/RIV en WEL; aanvullende BND-diagnostiek | Onder `LWKM_run_resultaten_totaal\modflow` en aanvullende uitvoerlocatie, exacte rollen per dag in `mf.csv` van Integrated. Day-to-decade: getekende volumeproductie met bestaande ruimtelijke index. |
| Decadische MetaSWAP IDF's | Historische zeven basisposten en aanvullende in 2010–2019 | Exacte paden in Integrated `meta.csv` en QDR v04 `catalog.csv` en `run_source_register.json`. |
| Acht Qdr-partities | Dagelijkse paketten in referentie en 2020–2022, vijf rollen op laag 1 en drie op laag 2 | QDR-pakket `partitions.csv`; partitie-geometrie wordt op bron gecontroleerd. Dagelijkse overlap en historische laagstatus in QDR-rapporten. |
| Frank v07/v08 en populatie | Acht 49-kolomstabellen, 427.656 SVATs, 10.242 HRU's en 20.934 verdachte targets | Originele v07/v08-uitvoer en manifesten. Gebruik bijbehorende drie bevoegde v08-datatabellen uit het pakket, `data/SOURCES.json` en `data/DONOR_SOURCES.json`. De twee benodigde koppelingstabellen zijn hashgebonden in Integrated en Final. |
| Oude referentieanalyses | WB09-, WB24- en WB28-proeven en Frank-analyse van 27 november 2026 | Projectarchief, geen invoer voor vrijgave van fysische termen. WB24/28-besluiten in commits 6a3fdd6 en 99c2ec3. |
| Eindoutput | 1.908 decaden, 53 jaren, acht uitgebreide en acht compacte tabellen | Identiteit in Final/CSV Export, `frank_manifest.json`, `decade_source_index.csv`, `annual_output_hashes.csv`, `export_manifest.json` en `UPLOAD_INDEX.csv`. |

Het [archiefregister](archieven_sha256.csv) bindt ieder geraadpleegd pakket en rapport op bestandsniveau. `tools/waterbalance/packages.json` bevat tevens alle bronbestandschecksums per geïmporteerd uitvoerbaar pakket, inclusief bindingsbestanden buiten Git. De oorzaak van een mogelijke versiebreuk is daarmee te lokaliseren tot archief, pakketbestand, bronmanifest of uitvoer. Een pad/omvang/mtime-signatuur van ruwe IDF's is geen onafhankelijke SHA-256 van iedere IDF. De oorspronkelijke ruimtelijke index had in het eerdere eindcontrolerapport geen afzonderlijke hash. De CSV-export registreert zijn eigen indexhash en toetst populatie, profielbron en oppervlakten.

## Fortran en algoritmen

- `IMODFLOW/modmsw/msw1/msw1postfm.for:121–135`: de Qmodf-tak gebruikt grondwaterstandsverschil, SC1, wbmfct, lokale fluxen en onverzadigde bergingsverandering. Geen substitutie door uitsluitend een som van MODFLOW-stressen.
- `IMODFLOW/modmsw/simgro/printdb.for:1690–1757,1989–1998`: brontekens voor componenten van ET, Qdr, Qdrrdi, Qspgw, Qmodf, native VCR, Qsim, Qsimcorrmf en berging. VCR gebruikt `cuwbgwct`; Qsimcorrmf gebruikt `cuwbmfct`.
- `rdrs_main.for` (`assign_layer`, `rdrs_rddata_ipf`), `imod_utl.f90` (IPF-time series) en `gwf2wel7.f` (`GWF2WEL7BD`): WEL-laagweging, tijdreeksen en budgetboeking.
- `run.py`: bruto Frank-veldwaarden, WEL-dagaggregatie, target-areaalgewichten, conservatieve pakketdekking, actieve face-verschillen, twee QLAT/GHB-diagnoses en de native VCR-vergelijking.
- `qdr.py`, `partition_idf.py` en `mapping_v03.py`: referentie, dag-op-decade, overlays, runlokale SVAT–celmapping en deler 625/62.500 m²-regel. `production_v04.py` bewaart drie historische bronstatussen en laat de strenge lokale poort ongemoeid.
- `final.py`: voert acht-termensom en Qmodf + Qdr opnieuw als controle uit. Verifieert 1.908 gewaarmerkte historische en 360 referentiecheckpoints, annualiseert 53 jaren, rolt afzonderlijke profiel- en targetkwaliteit op en voegt 69 velden toe.
- `audit.py`: onafhankelijke controle op eerdere identiteiten, jaaruitvoer, oude/uitgebreide CSV-velden, ruimtelijke koppeling en kwaliteitskolommen. `export_csv.py`: alleen-lezen selectie van 65 velden, distributies, categorieën en veldstringverschillen tegenover A. Veldstringverschillen kunnen puur formattering zijn.

## Pakketten klaarzetten

Server root `G:\Projecten\2025\Release_LHM433\modelruns\runs_LWKM`. De pakketmap staat onder `LWKM_tools`. Het repo-pad `tools/waterbalance` bevat de broncode, testfixtures in code, uitvoerbare Windows-starters en per release de oorspronkelijke instructies. Vaste invoerbestanden, bronlijsten en gzip-tabellen komen uit de originele geregistreerde pakketarchieven.

```text
python tools/waterbalance/prepare_packages.py <map-met-archieven> <nieuwe-pakketmap>
```

Dit commando controleert archief-SHA-256 en de bytes van iedere geïmporteerde bron. Het maakt per stadium een nieuwe map en past de gecontroleerde WEL-patch toe. Bestaande doelmappen worden geweigerd. Door de runtime-identiteitsbinding is voor een herhaalproductie een wijziging in Python- of C#-bron een versiebreuk. De bytegebonden oorspronkelijke pakketten blijven daarom als eigen versies staan, inclusief de eerder uitgeleverde exemplaren van gedeelde Pythonmodules.

## Serverprocedure per stadium

| Stadium / pakketmap | Commando vanuit de pakketmap | Bronnen, uitvoer en herstel |
|---|---|---|
| v07 en v08 | `CONTROLEER_BRONNEN.cmd`, vervolgens resp. `START_FRANK_LWKM_HRU.cmd` en `START_FRANK_VERDACHT.cmd` bij geplande herproductie | Gebruik bestaande volledige FRANK basis en bevroren membership/schema/donorbestanden. Zie eigen broninstructies. Bestaande 49-veldentabellen zijn uitgangspunt voor Integrated. |
| WEL v02 + patch01 | `VERWERK.cmd`, Windows PowerShell 5.1/.NET; optioneel `-InputRoot`, `-ResultRoot`, `-OutputRoot` | Nieuw leeg uitvoerpad. Bewaar het succesvolle WEL-manifest en referentieperioden. Voor ontbrekende dagrasters circa 77 GB. De dagelijkse WEL-invoer wordt voor de geïntegreerde analyse niet opnieuw gereconstrueerd. |
| Integrated v01 | `VERWERK.cmd` of `VERWERK.cmd --phase frank` / `--phase diagnostics` | Output `LWKM_rebuilds\WB_Integrated_v01_20261202`. NHI Deltaforge Python + NumPy; `--base`, `--out`, `--area`, `--mask`, `--data` voor expliciete binding. Rekenen vanuit de bron is omvangrijk en vraagt circa 100 GB beschikbare opslag. Dag-/decadereceipts gebruiken signaturen en outputhash. |
| QDR v02p02, v03 en v04 | `VERWERK.cmd` in deze volgorde indien de voorgangers ontbreken | Behoud Integrated, `QDR_v02p02_20261204` en `QDR_v03_20261204`. De eindhistorie ligt in `QDR_v04_20261204\historical_available`. De status `REFERENCE_COMPLETE_PRODUCTION_BLOCKED` bij v03 is verwacht en verklaart de afzonderlijke kandidaatroute. Reserveer voor v04 ten minste 120 GB vrije ruimte. |
| Final v01 | `VERWERK.cmd` | Leest alleen bestaande QDR/Integrated-checkpoints, statische AREA/IBOUND en vaste Frank-tabellen. Schrijft `WB_Final_v01_20261208` met `frank_extended`, `annual`, `hru_decades` en indexen. Reserveer 20 GB; bij onderbreking wordt naverwerking opnieuw uitgevoerd met dezelfde identiteit. |
| Eindcontrole v01 | `CONTROLEER.cmd` | Leest Final-tabellen en eerdere identiteiten. Bewaar de drie bestanden uit WB_Eindcontrole_report, inclusief auditstatus. |
| CSV Export v01 | `TEST_PAKKET.cmd`, daarna `VERWERK.cmd` | Projectie en statistiek zonder oorspronkelijke dag-IDF's. Maakt eigen timestamp-uitvoer; circa 5 GB werkruimte. Volledige bronhashes voor en na, kleine analyse-ZIP's ≤80 MiB, compacte Frank-ZIP apart. |

De op Python gebaseerde stations gebruiken de bestaande `E:\tools\deltaforge\deltaforge_4\python.exe` met NumPy. De launcher meldt Python/NumPy-versies. De losse ontvangen resultaatoverzichten die hier zijn gebruikt bevatten geen volledig vastgelegde exacte Windows-runtimeversie voor elk station. De Integrated-launcher vereist Python ≥3.8. De lokale onafhankelijke heruitvoering gebruikte Python 3.12.16 en NumPy 2.3.5. De native WEL-build wordt door de PowerShell-launcher gecompileerd. De ontvangen `selftest.txt` vormt bewijs voor de serveruitvoering van die fixtures. Bij achterblijvende `RUNNING.lock` eerst vaststellen dat het proces echt is gestopt. Losse uitvoerbestanden zonder geldige receipts kwalificeren niet als voltooide checkpoints.

## Test- en resultaatregister

| Controle | Resultaat |
|---|---|
| Architectuur WEL v02 na patch | Vier ontvangen selftests en PASS_CANDIDATE. 7.304 referentiedagen, nul overschrijdingen, nul ongecontroleerde niet-nulwaarden, nul maskerverschillen, nul ongeldige invoerrecords. Max. 0,00048828125 m³ per cel-dag. |
| QDR v03/v04 | 360 referentiedecaden en nul conflicten, relatieve absolute volumeafwijking 0,03891%. 94.716 paren >1 mm, waarvan 45.775 binnen LWKM. `FAIL_UNCHANGED` voor strikte poort. v04 voltooid als product met beschikbare dekking. |
| Final | 1.908 historische decaden, 360 aanvullende referentiedecaden, acht tabellen. `COMPLETE_AVAILABLE_SUPPORT_CANDIDATE`, `full_closure=false`. |
| Eindcontrole | `PASS_TABLE_AND_IDENTITY_AUDIT` op de vier SVAT/HRU-paren. 69 toevoegingen per tabel, 42 probleem-SVATs, nul HRU-representanten daaronder en twee feitelijk gebruikte donoren. |
| Lokaal opnieuw uitgevoerde bronsuites | 164 testgevallen over de oorspronkelijke pakketten. v07 36, v08 53, Integrated 7, QDR v02p02 14, v03 20, v04 22, Final 8, CSV Export 4. Historische fixturetests worden bewust per pakketversie geteld. |
| Lokaal tegen projectuitvoer | Acht compacte tabellen gestreamd op SHA-256, kolomvolgorde, veldbreedte, rijtelling en unieke IDs. Alle vier volledige 118-koloms HRU-tabellen matchen de serverhash en hun compacte projectie veld voor veld. De vier volledige uitgebreide SVAT-tabellen zijn alleen op de server door de bestaande audit opnieuw volledig ingelezen. |
| Code-integratiecontrole | Tien pakketten herbouwd uit vastgelegde archieven met exacte Git-bronbytes, inclusief WEL-overlay. Geen nieuwe algemene hydrologische serverrun. |

De SHA-256 van de acht uitgebreide basistabellen en de corresponderende compacte tabellen is opgenomen in `export_manifest.json`. Rapportlagen en oorspronkelijke archives mogen per bron via het archiefregister worden teruggevonden. Voor losse aanvullende Analyse_Waterbalans-delen (basis, mapping en volledige veldstringverschillen) is de ontvangen UPLOAD_INDEX leidend. Het hoofdanalyse-archief is geen verliesloze reconstructie van de 118-koloms SVAT-tabellen.

## Rapport opnieuw renderen

In deze map gebruikt `python figures.py` de vastgelegde jaar-, klimaat- en referentiesamenvattingen voor de vier rapportfiguren. De gebruikte lokale matplotlib-versie is 3.10.8. `pandoc EINDRAPPORT.md -o LWKM_Waterbalans_Eindrapport.docx` exporteert de inhoud als Word. De gepubliceerde vormgeving en PDF-export zijn lokaal gecontroleerd na Word-conversie met LibreOffice.
