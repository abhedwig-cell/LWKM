# LWKM waterbalanssoftware

Deze map bundelt de vastgelegde Windows-pakketten waarmee de LWKM-waterbalans, audit en CSV-export zijn geproduceerd. Begin bij het [reproduceerbaarheidsregister](../../docs/waterbalance/REPRODUCEERBAARHEID.md) voor de NHI-bronpaden, de dependency-volgorde en de controles. Het [pakketmanifest](packages.json) identificeert de exacte software en bijbehorende invoerbestanden. Gebruik `prepare_packages.py` om de Windows-pakketten bestand voor bestand te controleren en samen te stellen.

De numerieke status blijft `full_closure=false` en `strict_qdr_gate=FAIL_UNCHANGED`. Raadpleeg de [kwalificatiematrix](../../docs/waterbalance/kwalificatiematrix.csv) voordat je een veld gebruikt. De geïmporteerde pakketten behouden hun oorspronkelijke commentaar en statusregels als onderdeel van de byte-identiteit. De gedateerde evaluatie in het register beschrijft wat daarna op de server is aangetoond.
