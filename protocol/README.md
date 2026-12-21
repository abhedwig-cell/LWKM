# LWKM | Broncontrole vóór verwerking

Python 3.12, alleen standaardbibliotheek. Voer de opdrachten uit vanaf de hoofdmap met protocol/. Er start geen model.

1. Controleer het overdrachtspakket v08 met `python protocol/preflight.py --kit .`. Het manifest in 04_Balans hoort bij tools/waterbalance/packages.json in Git. Houd de twee oorspronkelijke Frank-archieven in 03_Frank. Voor de bestaande Git-pakketbouwer moeten alle elf ZIP-bestanden samen in één aparte bronmap staan. De bouwer past patch01 op WEL toe.
2. Kopieer run.json naar een eigen configuratie. Controleer de namen van de zes runmappen tegen de feitelijke run en wijzig de kalender. Neem per dagelijkse reeks het relatieve pad met {date} voor YYYYMMDD op. Neem alleen statische bestanden op die gelijk moeten zijn. Laat perioden met afwijkende invoer apart beoordelen.
3. Gebruik `python protocol/preflight.py --config eigen.json --root "D:/runs_LWKM" > bronrapport.json`. Een ontbrekend of leeg dagbestand, ontbrekend statisch bestand of verschil in SHA256 geeft exitcode 2. Inspecteer verschillen op veldniveau. Bij een programmafout is het rapport niet geldig.
4. Draai `python -m unittest discover -s protocol -p test_preflight.py` voor vijf synthetische proeven.

De voorbeeldconfiguratie controleert alleen de aanwezigheid en niet-lege omvang van de dagelijkse laag-1-heads en vergelijkt twee MetaSWAP-bestanden. De namen zijn voorbeelden voor 4.3.3. De overige producten staan ter beoordeling. De test leest geen rasterwaarden en controleert geen duplicaten buiten het opgegeven padpatroon. production_approved blijft altijd false. Afzonderlijke producenten gebruiken nog hun eigen configuraties. Lees voor productie docs/waterbalance/REPRODUCEERBAARHEID.md in de repository.
