---
title: "Waterbalansonderzoek LWKM"
subtitle: "Reconstructie, toetsing en overdracht van LHM 4.3.3 naar SVAT en HRU"
date: "8 december 2026"
lang: nl-NL
geometry: "a4paper,margin=23mm"
fontsize: 11pt
colorlinks: true
---

# Inhoud

| Samenvatting
| 1. Aanleiding en afbakening
| 2. Theorie en tekencontract
| 3. Van vroege proeven naar de eindketen
| 4. Resultaten per deelbalans
| 5. Frank-tabellen en HRU-overdracht
| 6. Kwalificatie en reproduceerbaarheid
| 7. Wetenschappelijke conclusie en overdracht naar SWAP
| Bronnen en leeswijzer bij de bijlagen

# Samenvatting

Het Landelijk Waterkwaliteitsmodel (LWKM) gebruikt hydrologische informatie uit het Landelijk Hydrologisch Model (LHM). Voor de overgang naar SWAP is onderzocht welke waterbalanstermen uit de oorspronkelijke iMODFLOW/MetaSWAP-uitvoer rechtstreeks beschikbaar zijn, welke uit invoer en budgetrasters zijn te reconstrueren, en welke interpretatie op schaal van een SVAT of HRU gerechtvaardigd is. Hiervoor zijn oorspronkelijke Fortran-broncode, opgeslagen modeluitvoer, reconstructieprogramma's, servercontroles en CSV-varianten vergeleken. De eindbewerking gebruikt de bestaande 427.656 SVATs, 10.242 HRU's en bevroren donorrelaties.

De sterkste reconstructie is WEL voor MODFLOW-laag 1. De vergelijking met 7.304 beschikbare referentiedagen gaf nul overschrijdingen van de gedefinieerde fouttolerantie en een maximale cel-dagafwijking van 0,0004883 m³. Dit ondersteunt gebruik van WEL v02 als reconstructiekandidaat binnen de onderzochte configuratie. De extrapolatie van deze verificatie naar jaren zonder dagelijkse referentie blijft een aanname over de overdraagbaarheid van de bronlogica.

Voor Qdr verminderde brongebonden koppeling de relatieve absolute volumeafwijking tegenover native Qdr van 0,266% naar 0,0389% in 2010 tot en met 2019. Toch blijven 94.716 SVAT-decadeparen boven de lokale grens van 1 mm, waarvan 45.775 binnen LWKM. De strenge poort bleef daarom dicht. De historische kandidaat is bruikbaar met expliciete bron- en kwaliteitslabels, waarbij rechtstreeks opgeslagen Qdr voor 2010 tot en met 2019 voorrang heeft. De klimaatperiode 1991 tot en met 2020 combineert 19 jaar met alleen laag-1-dekking, 10 jaar native Qdr en één jaar met een partitiereconstructie voor laag 1 en 2.

Toevoeging van Qdr maakt van de oude zeven-termensom een veel bruikbaardere historische diagnose. In de basisvariant daalt de oppervlaktegewogen absolute klimaatrest op SVAT-niveau van 289,27 naar 0,0756 mm/jaar. Deze getallen vergelijken verschillende termsets en deels verschillende bronnen. Zij geven de verbetering in de boekhouding weer en leveren geen bewijs voor fysische sluiting, dagelijkse nauwkeurigheid of een juiste toedeling aan elke SVAT. De uiteindelijke MODFLOW-berging ontbreekt op consistente historische dekking. Ook blijft de koppeling tussen budgetten van verschillende runs een bron van onzekerheid.

De serveraudit van de acht uitgebreide Frank-tabellen is geslaagd. Voor dit rapport zijn bovendien alle acht compacte tabellen lokaal volledig gelezen op schema en ID-uniciteit. De vier lokaal beschikbare uitgebreide HRU-tabellen komen op SHA-256 overeen met het servermanifest. Hun compacte projecties zijn veld voor veld exact teruggevonden. Het rapport, de kolomcatalogi, de kwalificatiematrix en het reproduceerbaarheidsregister beschrijven de gebruiksgrenzen per product.

# 1. Aanleiding en afbakening

Het LHM berekent grondwaterstroming en de uitwisseling met bodem en vegetatie. MODFLOW geeft budgetten per modelcel en laag. MetaSWAP rekent met SVATs, ruimtelijke rekeneenheden voor bodem, vegetatie en hydrologie. In de LWKM-keten worden geselecteerde SVATs gegroepeerd in HRU's (hydrologische rekeneenheden). Een individuele SVAT kan een kleiner oppervlak hebben dan een MODFLOW-cel. Verschillende SVATs kunnen in een raster samenkomen en een HRU kan meerdere cellen omvatten. Dat maakt het onderscheid tussen een diepte, een celvolume en een HRU-volume noodzakelijk.

Het onderzoek heeft drie vragen. Welke grootheden zitten daadwerkelijk in de uitvoer? Welke reconstructies leveren voldoende overeenstemming met een opgeslagen vergelijkingsterm? Welke producten zijn bruikbaar voor analyse en overdracht naar de vervolgstap? De studie beoordeelt daarmee uitvoeridentiteit, boekhouding en reconstructie. Een onafhankelijke toets aan veldmetingen maakte geen deel uit van de studie. De HRU-indeling en selectie van representanten en donoren zijn als invoer behandeld. Afvoertuning via de SWAP-fluxonderrand behoort tot een afzonderlijk traject.

**Tijdindeling.** Dagelijkse MODFLOW-fluxen worden tot volumes geïntegreerd over de dagen van de periode. Een decade is hier dag 1–10, 11–20 of 21 tot het einde van een kalendermaand. De historische keten omvat 1.908 decaden in 53 kalenderjaren (1970–2022). De aanvullende referentie bevat 360 decaden (2010–2019). Frank-klimaatwaarden gebruiken 1991–2020. De WEL-bronketen heeft zelfstandig een langere dekking (1970–2025). Een bronperiode moet daarom steeds bij het veld worden vermeld.

# 2. Theorie en tekencontract

![Figuur 1. Controlevolumes en grensfluxen. De pijl tussen de modellen staat voor interne uitwisseling. Voor een gezamenlijke balans moet die op hetzelfde volume en tijdinterval aan beide kanten worden verantwoord.](figures/controlevolumes.png){width=100%}

## 2.1 Behoudswet

Voor een controlevolume geldt over dezelfde periode dat de verandering in berging gelijk is aan de som van externe, getekende volume-uitwisselingen. Alle grensfluxen zijn positief naar binnen. Anders geformuleerd is het residu de netto toevoer minus de bergingsverandering. Die definitie vraagt om een consistente toestandsgrens, dezelfde periode, dezelfde ruimtelijke begrenzing en een volledige verzameling van grensfluxen.

In de MetaSWAP-uitvoer zijn de periodetermen in m³/m², gelijk aan meter waterdiepte. Het volume van een SVAT volgt als diepte maal actief oppervlak. Voor een getekende MODFLOW-celterm in m³ per dag telt elke dag gedurende zijn geldigheidsduur mee. De omzetting van een volledig celvolume naar een equivalente diepte in Frank is 1.000 maal het volume gedeeld door 62.500 m² (250 m × 250 m). De omgekeerde volumeberekening gebruikt diezelfde deler. Een klimaatwaarde in mm/jaar volgt uit de som van de periodediepten maal 1.000, gedeeld door het aantal jaren. Voor SC1 worden decade-samples gemiddeld. SC1 is een bergingscoëfficiënt en heeft geen periodevolume.

## 2.2 MetaSWAP en interne uitwisseling

Noem de som van de zes beschikbare getekende oppervlakte- en bergingstermen S6. De oude Frank-kolommen slaan ET en oppervlakkige afstroming op als positieve grootheden, die in S6 worden afgetrokken. In de native termen dragen beide hun bronteken.

$$
S_6 = -\Delta S_{MSW} + P_m + P_{sgw} + P_{ssw} + ET_{act}^{sgn} + Q_{run}^{sgn}
$$

$$
MSW7 = S_6 + Q_{modf}, \qquad MSW8 = S_6 + Q_{modf} + Q_{dr}
$$

Voor 2010–2019 is uitbreiding mogelijk met Qdrrdi, Qspgw en VCR. Alle Q-termen hieronder dragen hun uitvoerteken. Qspgw gaat in de rasteruitvoer met het negatieve teken uit de interne onttrekkingsvariabele. De residudiagnostiek vergelijkt de rechtstreeks weggeschreven VCR met de waarde die de tien beschikbare posten zou compenseren.

$$
\widehat{VCR} = -(MSW8 + Q_{drrdi} + Q_{spgw}), \qquad
R_{VCR} = VCR_{native} - \widehat{VCR}
$$

Het projecteigenaarbesluit LWKM-LHM-SOURCE-20261110-01 bindt IMODFLOW.ZIP aan de uitvoerbare code voor deze LHM-run [B1]. De geraadpleegde ZIP heeft SHA-256 `9f50b09908a91cf2459899c128390dbff9bd4aa6f4cf84872a5537488ebb2ad9`. In `msw1postfm.for`, regels 121–135, volgt Qmodf bij de geactiveerde tak `ismpk` uit de verandering in MODFLOW-grondwaterstand vermenigvuldigd met SC1, verminderd met de opslagcorrectie en met de overige lokale balansbijdragen. In de andere tak wordt Qmodf nul. De diepte per rekentijdstap is:

$$
Q_{modf}\Delta t =
\Delta h\,SC1 - wbmfct
- (q_{rechaslpd} + q_{dr} + q_{drrdi} - q_{spgw})\Delta t
+ dS_{un}
$$

Dit is de formule op het niveau van de bronroutine, met de interne tekenconventies, vóór periode-aggregatie. De operationele grootheid Qmodf + Qdr zet de afzonderlijke drainageboeking terug bij Qmodf. De som is een afgeleid uitwisselingsdiagnosticum. Schrijf deze bij een gezamenlijke balans nooit nogmaals naast Qmodf én Qdr op. `printdb.for`, regels 1719–1757, schrijft Qdr, Qdrrdi, Qspgw, Qmodf, VCR en Qsim vanuit verschillende cumulatieve variabelen. Qsimcorrmf is `cuwbmfct`. Daarmee vervalt interpretatie van Qsim of Qsimcorrmf als zelfstandig, uitgewisseld rechargevolume. De code verklaart de termbetekenis. Per run blijven de actieve schakelaars, laagtoewijzing en weggeschreven uitvoer afzonderlijk relevant.

## 2.3 MODFLOW en gekoppelde balans

De conceptuele MODFLOW-laag-1-balans bevat de externe budgettermen FLF (verticaal tussen lagen), QLAT (netto via horizontale celvlakken), WEL, GHB (head-afhankelijke rand), DRN en RIV, de koppeling met MetaSWAP, eventuele overige actieve posten en de netto verandering in MODFLOW-berging. DRN/RIV zijn getekende budgetbijdragen. In Frank is een deel daarvan apart als positieve ontwatering en infiltratie opgeslagen. RIV1+RIV4, RIV2, RIV3, DRN1 en DRN2+DRN3 vormen de vijf Frank-ontwateringsgroepen. Alleen de RIV-groepen leveren de weergegeven infiltratie. Netto laag-1-WEL kan zowel onttrekking als toevoer bevatten.

FRF en FFF zijn opgeslagen face-componenten. In de nieuwe QLAT-kandidaat gebruikt de rasterverwerking op actieve cellen de huidige component minus de voorafgaande component in de overeenkomstige rij- of kolomrichting. De vorige bijdrage wordt met IBOUND begrensd. Gedeelde grensvlakken kunnen alleen uitdoven als geometrie, actieve cellen, bronteken en celvlakdefinitie consistent zijn. Ruwe faces worden daarom alleen apart gerapporteerd. De twee beschikbare MODFLOW-sommen vergelijken oude en nieuwe QLAT/GHB bij dezelfde WEL en overige gebruikte budgettermen. De nieuwe GHB heeft minder ruimtelijke dekking. BND blijft ruwe diagnostiek.

Bij de gekoppelde balans moet interne uitwisseling één keer aan iedere zijde met tegengesteld teken staan. In de som valt zij dan weg. Ook grondwaterberegening vraagt om een consistente boeking aan beide zijden. In de beschikbare-termendiagnostiek wordt S6, naar volume op het SVAT-oppervlak omgerekend, gecombineerd met de beschikbare celbudgetten. Qmodf is daarbij niet opnieuw toegevoegd. Psgw zit al in S6. De historische Frank-versie van deze toets heet R0. De actuele R0 hergebruikt de oude boekhouding en vervangt alleen de WEL-bijdrage. Een vergelijking van deze diagnostische sommen mag nooit worden gebruikt als impliciete schatting van ontbrekende MODFLOW-berging.

# 3. Van vroege proeven naar de eindketen

| Stap | Uitkomst en beslissing |
|:--|:--|
| Vroege celsommen en WB09 | Een directe vergelijking van opgeslagen MODFLOW-termen met Qmodf bleek sterk term- en supportafhankelijk. De jaarproef 2020 gaf op de gebruikte WB09-definities circa −6,69 miljard m³ verschil. Dit was aanleiding voor brononderzoek, geen schatting van een landelijk waterverlies. |
| WB11–WB18 | Ontwatering uit losse DRN/RIV-rasters en meerdere oppervlakteschalen getoetst. Selectie van alleen grote SVATs of omzetting met één vaste deler was onvoldoende als generieke verklaring. Kleine SVATs bleken gevoelig voor zowel de mapping als de gedeelde celbasis. |
| WB19–WB23 | Fortran-brononderzoek maakte onderscheid tussen Qmodf als interne boeking en externe MODFLOW-stressen. Januari 2020 is vervolgens bekeken met S6 plus externe celbudgetten, zonder Qmodf te dubbeltellen. |
| WB24–WB28 | De STO-toets leverde heterogene ruimtelijke regimes. Een vaste specifieke berging van 0,20 bij waargenomen stijghoogteverschil kon de oorspronkelijke STO niet betrouwbaar reproduceren. Er is geen empirische STO-correctie opgenomen. |
| WEL v02 en geïntegreerde proef | WEL uit de modelinvoer per dag en laag gereconstrueerd en getoetst aan native budgetten. Aanvullende Deltares-uitvoer en bestaande rasters per decade op dezelfde ruimtelijke index gezet. |
| QDR v02p02, v03 en v04 | Van geografische sampling naar rungebonden mapping, controle van partitie-overlap, actieve laag en uitvoeroppervlakte. Strenge toets bleef falen. v04 leverde een afzonderlijk gekwalificeerde historische kandidaat met native Qdr in het referentievenster. |
| WB Final, Eindcontrole en CSV Export | Bestaande checkpoints gecontroleerd en naverwerkt. Uitgebreide en compacte tabellen, jaar- en decadeproducten, bronregister en kwaliteitsinformatie gepubliceerd. |

De januari-proef betreft één maand in één jaar [B2]. Op 645.574 SVATs werden 586.838 geclassificeerd als passerend alleen zonder STO, 47.029 alleen met STO, 6.590 met beide en 5.117 met geen van beide. Deze klassen volgen uit de operationele toets en mogen niet als fysische STO-regimes worden geïnterpreteerd. Van de laatste groep hadden 277 SVATs drie decadische resten met gelijk teken en bijna constante dagsnelheid. De correlatie met de toen gebruikte Q4 som geeft een aanknopingspunt voor brononderzoek, maar identificeert de verantwoordelijke post niet. Voor klasse 2 gaf WB28 een mediaan effectieve bergingscoëfficiënt van 0,154 en een gemiddelde absolute volumeafwijking van 196,83 m³ per cel in de maand bij vaste 0,20. De oorspronkelijke opslag kan niet met deze fit worden vervangen.

**WEL.** Rekening is gehouden met bronrecords, IPF-tijdreeksen, laaggeometrie, actieve cellen en verdeling van records over modellagen. De Fortran-basis is de laagtoewijzing en IPF-inleeslogica in `rdrs_main.for` en `imod_utl.f90`, gevolgd door de WEL-budgetboeking in `gwf2wel7.f` [B1, B3]. De eerdere uitrol vanuit een anker aan het einde van 1979 is historische achtergrond. De v02-kandidaat gebruikt bronreeksen en afgeleide laaggewichten. Na de patch valideerde de server tegen native data uit 1970–1979 en 2010–2019. De 13.150 ontbrekende dagrasters voor 1980–2009 en 2020–2025 zijn gereconstrueerd. De productie verwijst voor de referentieperioden naar de native rasters. De toets hanteert per cel-dag 0,002 + 2·10⁻⁶ maal de absolute referentiewaarde in m³ en een aggregaatgrens van 10⁻⁵ relatief. Rapportage vermeldt 0,3831 m³ absolute fout op 941,47 miljoen m³ absolute referentie. Dat toont hoge overeenstemming binnen deze test, met beperkte directe toetsbaarheid in de overige jaren.

**Qdr.** De kandidaat sommeert getekende relevante DRN/RIV-budgetten over de dekade op de aan de SVAT gekoppelde cel. De partitievariant gebruikt vijf geselecteerde laag-1-rollen en drie RIV-rollen uit laag 2. De mapping gebruikt onder meer `mod2svat`, laag/actieve-celcontrole en dekking uit de deelrasters. Dubbeltellingen bij overlappende acht partities worden vermeden, conflicterende geldige waarden blokkeren. Voor actief oppervlak groter dan 625 m² deelt de reconstructie door SVAT-oppervlak, daaronder of daaraan gelijk door 62.500 m². De daardoor ontstane dieptemaat is niet in alle regimes een fysisch SVAT-volume per werkelijk oppervlak. Voor SVATs zonder laag-1-koppeling kan nul alleen volgen uit de gecontroleerde runinstelling. Een nullabel op basis van native Qdr zelf zou referentielekkage introduceren en is niet toegepast. Het residu na VCR levert een alternatieve impliciete drainage, maar die is afhankelijk van alle andere termen. De methode is daarom geen onafhankelijke fysische observatie van Qdr.

# 4. Resultaten per deelbalans

## 4.1 MetaSWAP en Qdr

![Figuur 2. Qdr-toets tegen native uitvoer over 360 decaden in 2010–2019, alle 645.582 SVATs. De stippellijn markeert 0,1% als aggregaatgrens. De strenge lokale poort vereist nul paren boven 1 mm. Bron B5, v03-validatie.](figures/qdr_toets.png){width=100%}

De v03-mapping verlaagde de absolute volumefout van 270,89 naar 39,57 miljoen m³, op 101,69 miljard m³ opgetelde absolute native referentie. De netto fout veranderde van −149,50 naar +31,17 miljoen m³. De richting van de netto afwijking draaide dus om. De foutmaat is de som van absolute diepteverschillen maal oppervlak gedeeld door de analoge absolute referentiesom. Een klein volumegemiddelde kan voorkomen naast grote lokale diepteverschillen, zeker bij klein oppervlak. De maximale afwijking bleef 64,78 m per decade buiten LWKM. Binnen LWKM was het maximum 373,0 mm per decade. Deze maxima beschrijven verschillen tussen representaties. Ze zijn geen onzekerheidsintervallen voor historische modeluitkomsten.

Het afzonderlijke v04-kandidaatcriterium gebruikte volledige referentiedekking, maximaal 0,1% relatieve absolute volumefout en een conflictvrije, geldige mapping. Het serverrapport levert een historische kandidaat bij `FAIL_UNCHANGED` voor de strenge lokale poort. De gerichte herberekening van zes decaden ging voor de onderzochte cellen na of de dagbijdragen optellen tot de eigen decadesom. De grootste gerapporteerde afwijking bij deze optelcontrole was 3,64·10⁻¹² m³. Native Qdr is in deze toets alleen decadisch beschikbaar. Dag-specifieke afwijkingen tegenover native zijn dus niet direct gemeten.

## 4.2 Historische acht-termendiagnostiek

![Figuur 3. Historische acht-termendiagnostiek naar populatie en Qdr-brondekking. Onderste grafiek op logaritmische schaal. Veranderingen aan periodegrenzen vallen samen met een wijziging in bronregime. Bron B6, annual_population.csv.](figures/jaarresten.png){width=100%}

| Historische dekking | Jaren | LWKM >100 mm | Buiten LWKM >100 mm | Maximum LWKM (mm/jaar) |
|:--|--:|--:|--:|--:|
| Laag 1, laag 2 ontbreekt | 40 | 617 | 2.810 | 895,25 |
| Native Qdr | 10 | 0 | 15 | 86,57 |
| Partities laag 1 + 2, kandidaat | 3 | 67 | 316 | 1.007,15 |

De overschrijdingen betreffen SVAT-jaarparen. De periodes hebben verschillende lengtes en verschillende bronregimes, zodat de aantallen niet rechtstreeks vergelijkbaar zijn als incidentie. De oorspronkelijke LWKM-populatie bevat 42 SVATs met ten minste één overschrijding, gespreid over 32 HRU's. Tien SVATs overschrijden de grens in alle 43 jaren met gereconstrueerde Qdr. Geen van de 42 is gekozen als HRU-representant. Twee zijn operationele donoren met ieder één daadwerkelijk vervangen ontvanger. In de donorvarianten moeten de oorspronkelijke targetkwaliteit en de overgenomen profielkwaliteit dus naast elkaar blijven staan. De 100 mm-grens is voor diagnose gebruikt. Zij bepaalt geen vervanging of geschiktheid voor SWAP.

In de 2010–2019-klimaatvelden van basisvariant A bedraagt het gewogen gemiddelde van |native VCR| ongeveer 0,00084 mm/jaar. Het gemiddelde van |native VCR minus gereconstrueerde VCR| bedraagt 0,107 mm/jaar, met een lokaal positief maximum van 56,68 mm/jaar. De grootheden zijn verschillende toetsen. Een kleine rechtstreeks uitgevoerde VCR ondersteunt de kleine correctie in die bronrun. Het grotere samengestelde verschil omvat ook aansluiting tussen bronnen, ruimtelijke mapping en afronding.

## 4.3 Laag 1, WEL en laterale stroming

In het Frank-basispaar wijzigt WEL v02 330 SVAT-waarden. De maximale lokale klimaatcorrectie is 5.150,72 mm/jaar op volle-celequivalent, tegenover −0,0318 mm/jaar oppervlaktegewogen verschil. De gerapporteerde unieke-celvolumecorrectie vóór donor is −829.221 m³/jaar. In C en D wijzigen 397 waarden door de bestaande doorwerking van profielbronnen. De verandering in R0 volgt exact het verschil in WEL in dezelfde eenheid. Een ruimtelijk gemiddelde is hier bruikbaar voor de totale verschuiving in de gebruikte representatie. Het verbergt relevante lokale afwijkingen vóór correctie.

De nieuwe GHB-kolom bevat in A voor 8.791 geselecteerde SVATs geen volledige jaargemiddelde waarde. De oudere GHB heeft volledige tabeldekking. Dat verschil werkt rechtstreeks door in de beschikbare gekoppelde sommen. De gewogen absolute gekoppelde som in A bedraagt circa 38,69 m³/jaar per volledige cel met oude GHB/QLAT (427.656 waarden) en 35,57 met nieuwe GHB/QLAT (418.865 waarden). Een verschil tussen deze cijfers is tegelijk een bron- en populatieverschil. Voor een zuivere vergelijking van methoden is een gemeenschappelijk geldig masker en een onafhankelijke bronvergelijking nodig. De nieuwe GHB/QLAT-combinatie is diagnostisch bewaard en niet als generieke vervanging gekozen.

# 5. Frank-tabellen en HRU-overdracht

De uitgebreide tabellen bevatten 49 geërfde Frank-velden en 69 toegevoegde velden. In de historische 49 wijzigde de eindbewerking alleen WEL en R0 ten opzichte van v07/v08. Brongebonden nieuwe diagnostiek is toegevoegd. Het compacte product is een exacte selectie van 65 velden, met alle 49 overgenomen velden en 16 diagnostische uitbreidingen. De aparte catalogi bevatten de veldnaam, positie, eenheid, tekenconventie, periode, ruimtelijke basis, bron en HRU-aggregatie. Een leeg veld blijft onbekend. Nul is een expliciete bronwaarde of een getoetste pakketinterpretatie. De compact-procedure verkleint het schema en verliest daarmee de weggelaten informatie.

| Variant | Profiel en boekhouding | Interpretatie |
|:--|:--|:--|
| A, basis | Eigen profiel, oorspronkelijke waterboekhouding | Referentie voor verschillen |
| B, Flevoland | Eigen native profiel, bestaande Flevolandboekhouding op historische Frank-velden | Boekhoudvariant, native aanvullende MetaSWAP-termen blijven gelijk |
| C, donor | Vastgelegd donorprofiel voor de 20.934 verdachte targets | Operationele profielvervanging met onveranderd targetoppervlak |
| D, gecombineerd | Donor uit de Flevolandbronvariant | Vergelijking van beide vastgelegde bewerkingen |

De uiteindelijke vergelijking A→B toont 4.698 gewijzigde netto kwel/wegzijgingsvelden en evenveel indicatorwijzigingen. Niet alle afzonderlijke afgeleide deelvelden wijzigen op exact diezelfde locaties. Oudere tussenresultaten hadden een andere correctiescope. Voor deze eindversie zijn de aantallen uit de actuele tabelvergelijking gebruikt. A en B hebben dezelfde gepubliceerde R0- en MSW8-statistiek. C en D delen eveneens hun statistiek voor deze posten. Donorvervanging wijzigt de hydrologische profielinformatie samenhangend, met behoud van landgebruik, bodem, HRU en oppervlak van het ontvangende target.

![Figuur 4. Gewogen absolute 1991–2020-diagnostiek op SVAT- en HRU-schaal. Links R0 met oude en verbeterde WEL. Rechts verschillende MetaSWAP-termsets, op logaritmische schaal. Varianten B en D hebben hier respectievelijk dezelfde resultaten als A en C. Bron B6.](figures/frank_resten.png){width=100%}

Voor diepten binnen gelijksoortige ruimtelijke ondersteuning gebruikt de HRU-aggregatie de som van de waarde per target maal diens oppervlakte, gedeeld door het totale targetoppervlak. Voor een volume-integratie van een echte SVAT-diepte ontbreekt die laatste deling. Volle-celvelden in de Frank-tabellen zijn gewogen **gemiddelden van celwaarden**. Terugvermenigvuldigen met de HRU-oppervlakte geeft geen fysisch HRU-volume. Sommen van unieke volledige modelcellen vermijden dubbeltelling binnen de betrokken selectie, maar alloceren een gedeelde cel niet naar rato tussen HRU's. Een fysieke som op HRU-grens vraagt daarbij om een aparte ruimtelijke toedeling. Uitvoer met `_complete` vereist geldige bijdragen van alle betrokken leden volgens het schema.

Voor een HRU neemt de absolute waarde van de geaggregeerde rest vaak af doordat tegengestelde afwijkingen binnen de eenheid wegvallen. In A bedraagt |MSW8| gewogen 0,0756 mm/jaar op SVAT-schaal en 0,0464 mm/jaar op HRU-schaal. De maximale klimaatrest is respectievelijk 386,54 en 13,29 mm/jaar. Daarmee is het gebruik van een HRU-klimaatrest als indicator voor lokale juistheid ongeschikt. Ook GHG, GLG en percentielen zijn in Frank aggregaties van bestaande ledenstatistieken. Zij zijn geen nieuw berekende HRU-tijdreeksstatistieken.

# 6. Kwalificatie en reproduceerbaarheid

De productmatrix gebruikt vier oordelen. **Gecontroleerd** betekent dat de bedoelde identiteit of projectie aantoonbaar is. **Reconstructiekandidaat** betekent bruikbaar voor het omschreven doel met herkomst en kwaliteitsvlag. **Diagnostiek** is bedoeld om hypotheses of verschillen te onderzoeken. **Niet aangetoond** geldt voor een ontbrekende of niet reproduceerbaar gekwalificeerde grootheid. Geen van deze oordelen impliceert validatie van het model tegen waarnemingen.

| Product | Kwalificatie | Dragend bewijs en grens |
|:--|:--|:--|
| WEL laag 1 v02 | Reconstructiekandidaat | 7.304 referentiedagen passeren. Ontbrekende perioden blijven reconstructie. |
| Qdr native 2010–2019 | Gecontroleerde bronprioriteit | 360 decaden uit aanvullende run, inzetbaar als referentie; runverschillen blijven relevant bij combinaties. |
| Qdr v04 | Reconstructiekandidaat | Aggregaatcriterium geslaagd, strenge lokale grens faalt; 1970–2009 laag 1, 2020–2022 partitiemethode. |
| MSW7, MSW8, VCR-vergelijking en R0 | Diagnostiek | Verschillende termsets, perioden en ruimtelijke dekking. Carry-over van legacy kolomnamen verandert de betekenis niet. |
| FRF/FFF, QLAT, GHB, BND | Diagnostiek | Ruwe face-componenten, kandidaat-nettoflux en verschillen in pakketdekking apart behouden. BND staat buiten de som. |
| Frank uitgebreid en compact | Gecontroleerd voor schema/identiteit volgens audit | Acht uitgebreide tabellen serveraudit. Vier uitgebreide HRU-tabellen lokaal op bytes gebonden. Alle compacte tabellen lokaal ingelezen. |
| Fysische gezamenlijke balans | Niet aangetoond | Consistente MODFLOW-STO, volledige externe posten en runconsistente interne uitwisseling ontbreken voor de gevraagde historie. |

Het bewaarregister bindt archieven, oorspronkelijke Fortran, varianten, softwareversies, bronmanifesten en serverresultaten via SHA-256. Het vormt samen met de kwalificatiematrix de technische bijlage. De repository bewaart uitvoerbare broncode en startbestanden. Grote brondata, bevroren tabellen en eerder gemaakte rasters blijven buiten Git, met hun vindplaats en identiteitscontrole. Reconstructies kunnen lokaal worden getest met synthetische fixtures. Een volledige heruitvoering uit de modelinvoer vereist de vastgelegde NHI-serverbronnen. Voor dit rapport is bestaande uitvoer gecontroleerd, zonder opnieuw algemene hydrologische serverberekeningen uit te voeren.

De oorspronkelijke pakketketen levert ook een praktische scheiding in de controles. WEL controleert broninvoer en referentieresultaat. Integrated bindt originele Frank-tabellen en maakt de laag-1- en MetaSWAP-referentiediagnostiek. QDR v02p02 en v03 leggen partitie- en mappingcontroles vast. v04 produceert de historische kandidaat. Final controleert bestaande receipts en annualiseert. Eindcontrole leest tabellen en ruimtelijke identiteit opnieuw. CSV Export schrijft projecties, verschillen en beschrijvende statistiek. De exacte servercommando's, benodigde voorgangers, controlepunten en herstelgrenzen staan in het reproduceerbaarheidsregister.

# 7. Wetenschappelijke conclusie en overdracht naar SWAP

De oorspronkelijke onderzoeksvraag kan op het niveau van de beschikbare termen worden afgesloten. Het belang van dit onderzoek zit in de scheiding tussen een intern uitwisselingsveld, een externe pakketflux, een bergingsterm en een diagnostische rest. Zonder die scheiding lijken plausibele berekeningen te sluiten door aanpassing van teken, oppervlakte of gekoppelde term. De broncode en controleproducten laten zien welke verbeteringen werkelijk aan een aangetoonde fout of ontbrekende post zijn toe te schrijven. Zij tonen ook waar meerdere plausibele verklaringen overblijven.

WEL v02 biedt een sterk getoetste reconstructiekandidaat. De Qdr-historie levert een completere boekhouding, met aantoonbaar betere aansluiting in de referentiejaren na verbetering van mapping en met een bekende lokale foutstaart. Beschikbare MODFLOW-termen dragen bij aan de duiding van R0, maar de volledige fysische waterbalans blijft onbewezen. Een toekomstige sluitingstoets zou op hetzelfde modelinterval, dezelfde cellen en exact dezelfde runnerkomst expliciete grondwaterberging en volledige, wederzijds afgestemde uitwisselingsposten vragen.

De overdracht naar SWAP bestaat uit brongebonden referenties en kwaliteitsvlaggen. Zij verandert de vastgelegde HRU-indeling, representanten, donorrelaties en bestaande SWAP-randvoorwaarden niet. De combinatie van een klimatologische rest, een donorprofiel en een vertaald celbudget kan niet zonder aanvullende wetenschappelijke onderbouwing als te kalibreren uitwisselingsflux worden opgelegd. De eventuele aanpassing van de fluxonderrand om afvoer te tunen blijft buiten dit eindonderzoek.

# Bronnen en leeswijzer bij de bijlagen

| Code | Primaire projectbron en gebruikte onderdelen |
|:--|:--|
| B1 | IMODFLOW.ZIP en LWKM-LHM-SOURCE-20261110-01. `modmsw/msw1/msw1postfm.for`, `modmsw/simgro/printdb.for`, WEL/IPF-laagtoewijzing. [Bronbesluit in GitHub](https://github.com/abhedwig-cell/LWKM/blob/5909b182a2a932233d5ade9148a867d6d2db2fdf/docs/governance/LHM_METASWAP_SOURCE_AUTHORITY_2026-11-10.md) |
| B2 | `uitvoer_wb09_lang.zip`, `uitvoer_WB28.zip`, opgeslagen WB24- en WB28-notities in Git-commits 6a3fdd6 en 99c2ec3. Gebruikt voor herkomst, diagnoseresultaten en begrenzing van de januariproef. |
| B3 | `wel_reconstruct_20261202_114715_024.zip`, in het bijzonder validation.json, production_manifest.csv en selftest.txt. |
| B4 | `WB_integrated_report_20261202_200439_454581.zip`, in het bijzonder annual_diagnostics.json, frank_wel_effect.csv en bronidentiteit. |
| B5 | `QDR_v02p02_report_20261204_153215.zip`, `QDR_v03_report_20261204_163819.zip` en `QDR_v04_report_20261204_220353.zip`. Referentietoetsen, historische dekking, dagelijkse reconciliatie, populatietoets. |
| B6 | `WB_Final_report_20261208_112800.zip`, `WB_Eindcontrole_report_20261208_120724.zip`, `Analyse_Waterbalans.zip`, `Frank_CSV_Compact.zip`. Uitvoeridentiteiten, balansvergelijking, jaarstatistiek, controle van kolommen, varianten en profielrelaties. |
| B7 | `LWKM_Analyse_8_CSVs_20261127.zip`. Eerdere v07/v08-analyse en vergelijkingstermen. Tussenresultaten zijn onderscheiden van de definitieve WEL- en MSW8-statistieken. |
