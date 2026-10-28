/*
 * Learning content for the demo: three TCCC modules (3, 4, 6) paraphrased from the official LV slides,
 * with the slide range on every section. Draft until an instructor approves it.
 * Lessons come from the HTML prototype; the extra questions and the two later scenarios were written from the slide text. Edit here.
 */

export interface Section { h: string; slide: string; p?: string; li?: string[] }
export interface Question { id: string; sec: number; q: string; o: string[]; a: number }
export interface Lesson { id: string; title: string; min: number; key: string; secs: Section[]; qs: Question[] }
export interface CourseModule { n: number; code: string; title: string; lessons: Lesson[] }
export interface Criterion { kw: string; label: string; explain: string; follow: string; lesson: string }
export interface Step { mode: "choice" | "text"; src: string; sit: string; q: string; o: string[]; a: number; fb: string; rubric: Criterion[]; pitfalls: { kw: string; explain: string }[] }
export interface Level { title: string; module: number; steps: Step[] }
export interface TrainingScenario { id: string; title: string; summary: string; modules: number[]; levels: Level[] }

export const COURSE: CourseModule[] = [
  {
    "n": 3,
    "code": "LV_3",
    "title": "Aprūpe ugunsdarbības zonā",
    "lessons": [
      {
        "id": "3.1",
        "title": "Uguns pārspēks un pašpalīdzība",
        "min": 5,
        "key": "Labākā medicīna ugunsdarbības zonā ir uguns pārspēks.",
        "secs": [
          {
            "h": "Vispirms uguns pārspēks",
            "slide": "4.–6. slaidi",
            "p": "Atbildi ar pretuguni un ieņem aizsegu. Netuvojies cietušajam, kamēr viņš atrodas “nāves zonā”. Nekad nemēģini glābt cietušo, līdz nav iegūts uguns pārspēks."
          },
          {
            "h": "Cietušā pašpalīdzība",
            "slide": "7.–8. slaidi",
            "p": "Dod komandu cietušajam ieņemt aizsegu, atbildēt ar pretuguni un sniegt sev palīdzību. Ja cietušais nespēj pārvietoties, dodies pie viņa taktiski iespējamā brīdī, kad pretinieka uguns ir nospiesta."
          }
        ],
        "qs": [
          {
            "id": "3.1-q1",
            "sec": 0,
            "q": "Kad drīkst doties pie cietušā ugunsdarbības zonā?",
            "o": [
              "Nekavējoties",
              "Kad iegūts uguns pārspēks",
              "Pēc evakuācijas izsaukšanas"
            ],
            "a": 1
          },
          {
            "id": "3.1-x1",
            "sec": 0,
            "q": "Nodaļa nonāk ugunsdarbībā, un kāds tiek ievainots. Ko dari vispirms?",
            "o": [
              "Sāc cietušā apskati",
              "Atbildi ar pretuguni un ieņem aizsegu",
              "Izsauc evakuāciju"
            ],
            "a": 1
          },
          {
            "id": "3.1-x2",
            "sec": 0,
            "q": "Ko nozīmē noteikums \"netuvojies cietušajam\"?",
            "o": [
              "Neej pie cietušā, kamēr viņš atrodas nāves zonā",
              "Pie cietušā drīkst iet tikai mediķis",
              "Pie cietušā neiet nekad"
            ],
            "a": 0
          },
          {
            "id": "3.1-x3",
            "sec": 1,
            "q": "Ko liec darīt ievainotajam, ja viņš vēl spēj darboties?",
            "o": [
              "Gulēt nekustīgi un gaidīt palīdzību",
              "Ieņemt aizsegu, sniegt sev palīdzību un, ja iespējams, atbildēt ar pretuguni",
              "Noņemt ekipējumu"
            ],
            "a": 1
          },
          {
            "id": "3.1-x4",
            "sec": 1,
            "q": "Cietušais pats nespēj nokļūt aizsegā. Kad dodies pie viņa?",
            "o": [
              "Nekavējoties",
              "Taktiski iespējamā brīdī, kad pretinieka uguns ir nospiesta",
              "Tikai pēc kaujas beigām"
            ],
            "a": 1
          },
          {
            "id": "3.1-x5",
            "sec": 1,
            "q": "Ko var izmantot, lai palīdzētu cietušajam nokļūt aizsegā?",
            "o": [
              "Virvi vai līdzīgus līdzekļus",
              "Tikai nestuves",
              "Neko, cietušo nepārvieto"
            ],
            "a": 0
          }
        ]
      },
      {
        "id": "3.2",
        "title": "Žņaugs ugunsdarbības zonā",
        "min": 6,
        "key": "Cietušā žņaugs, augstu un cieši, uzreiz.",
        "secs": [
          {
            "h": "Atpazīsti un rīkojies ātri",
            "slide": "12.–13. slaidi",
            "p": "Ja skarta liela artērija, cietušais var noasiņot 3 minūšu laikā. Pazīmes: pulsējoša vai vienmērīga asiņošana, koši sarkanu asiņu peļķe, piesūkušās drēbes, amputācija."
          },
          {
            "h": "Augstu un cieši",
            "slide": "14.–18. slaidi",
            "p": "Uzliec taktisko žņaugu “augstu un cieši” virs ievainojuma. Vispirms izmanto cietušā žņaugu, nevis savu. Uz rokas žņaugu var uzlikt ar vienu roku; vēlams vērpjroktura mehānisma žņaugs."
          }
        ],
        "qs": [
          {
            "id": "3.2-q1",
            "sec": 1,
            "q": "Kura žņaugu izmanto vispirms, palīdzot cietušajam?",
            "o": [
              "Savu",
              "Cietušā",
              "Vienības rezerves"
            ],
            "a": 1
          },
          {
            "id": "3.2-x1",
            "sec": 0,
            "q": "Cik ātri cietušais var noasiņot līdz nāvei, ja skarta liela artērija?",
            "o": [
              "3 minūšu laikā",
              "30 minūšu laikā",
              "Stundas laikā"
            ],
            "a": 0
          },
          {
            "id": "3.2-x2",
            "sec": 0,
            "q": "Kura NAV dzīvībai bīstamas asiņošanas pazīme?",
            "o": [
              "Rokas vai kājas traumatiska amputācija",
              "Koši sarkanu asiņu peļķe uz zemes",
              "Asins pilēšana no nobrāzuma"
            ],
            "a": 2
          },
          {
            "id": "3.2-x3",
            "sec": 1,
            "q": "Kur ugunsdarbības zonā uzliek taktisko žņaugu?",
            "o": [
              "Tieši uz brūces",
              "\"Augstu un cieši\" virs ievainojuma",
              "Zem ievainojuma"
            ],
            "a": 1
          },
          {
            "id": "3.2-x4",
            "sec": 1,
            "q": "Kur jāglabā taktiskais žņaugs?",
            "o": [
              "Viegli pieejamā vietā",
              "Komplekta apakšā, lai nepazūd",
              "Mugursomā"
            ],
            "a": 0
          },
          {
            "id": "3.2-x5",
            "sec": 1,
            "q": "Kāda veida žņaugu vēlams izmantot?",
            "o": [
              "Improvizētu no auduma",
              "Vērpjroktura mehānisma žņaugu (piem., CAT, SOFT)",
              "Jebkuru siksnu"
            ],
            "a": 1
          }
        ]
      },
      {
        "id": "3.3",
        "title": "Cietušā pārvietošana",
        "min": 4,
        "key": "Ātrums ir drošība: aptur asiņošanu, tad prom no uguns.",
        "secs": [
          {
            "h": "Uz aizsegu",
            "slide": "21.–22. slaidi",
            "p": "Tiklīdz dzīvībai bīstama asiņošana apturēta, pārvieto cietušo nosacīti drošākā vietā. Ja jāpārvieto zem uguns, ātri izstrādā plānu. Ugunsdarbības zonā nedomā par mugurkaula traumām."
          },
          {
            "h": "Paņēmieni",
            "slide": "23.–26. slaidi",
            "li": [
              "vilkšana aiz padusēm vai ekipējuma (vestes vilkšanas rokturis)",
              "pussēdus pārvietošana pa kāpnēm vai nelielos attālumos",
              "divi glābēji: atbalstot pret sevi vai nesot"
            ]
          }
        ],
        "qs": [
          {
            "id": "3.3-q1",
            "sec": 0,
            "q": "Vai ugunsdarbības zonā, pārvietojot cietušo, jādomā par mugurkaula traumu?",
            "o": [
              "Jā, vienmēr",
              "Nē",
              "Tikai, ja cietušais ir bezsamaņā"
            ],
            "a": 1
          },
          {
            "id": "3.3-x1",
            "sec": 0,
            "q": "Kad cietušo pārvieto uz nosacīti drošāku vietu?",
            "o": [
              "Tiklīdz apturēta dzīvībai bīstama asiņošana",
              "Tikai pēc pilnas apskates",
              "Kad ieradusies evakuācija"
            ],
            "a": 0
          },
          {
            "id": "3.3-x2",
            "sec": 0,
            "q": "Cietušais ir pakļauts atklātai ugunij (liesmām). Ko dari?",
            "o": [
              "Nodzēs liesmas nekavējoties",
              "Vispirms uzliec žņaugu",
              "Gaidi, kamēr liesmas nodziest"
            ],
            "a": 0
          },
          {
            "id": "3.3-x3",
            "sec": 0,
            "q": "Cietušais jāpārvieto, kamēr pretinieks aktīvi šauj. Kas jādara?",
            "o": [
              "Ātri jāizstrādā pārvietošanas plāns",
              "Jāgaida līdz tumsai",
              "Jāimobilizē mugurkauls"
            ],
            "a": 0
          },
          {
            "id": "3.3-x4",
            "sec": 1,
            "q": "Ko var izmantot vilkšanai, ja bruņuvestei ir rokturis?",
            "o": [
              "Vestes vilkšanas rokturi",
              "Cietušā ieroča siksnu",
              "Neko, vesti noņem"
            ],
            "a": 0
          },
          {
            "id": "3.3-x5",
            "sec": 1,
            "q": "Kuru paņēmienu izmanto, pārvietojot cietušo pa kāpnēm vai nelielā attālumā?",
            "o": [
              "Pārvietošanu pussēdus stāvoklī",
              "Nešanu uz pleciem",
              "Vilkšanu aiz kājām"
            ],
            "a": 0
          }
        ]
      }
    ]
  },
  {
    "n": 4,
    "code": "LV_4",
    "title": "Taktiskās lauka aprūpes principi",
    "lessons": [
      {
        "id": "4.1",
        "title": "Pāreja uz TFC un drošība",
        "min": 5,
        "key": "Drošība, dzīvības glābšana, treniņi — šie trīs principi.",
        "secs": [
          {
            "h": "Kad sākas TFC",
            "slide": "4.–5. slaidi",
            "p": "TFC sākas, kad cietušais un palīdzības sniedzējs vairs nav zem tieša pretinieka uguns. Tas nenozīmē, ka briesmas beigušās — situācija var mainīties jebkurā brīdī."
          },
          {
            "h": "Drošība pirmajā vietā",
            "slide": "6.–8. slaidi",
            "p": "Izveido drošu perimetru pēc vienības SOP. Cietušajam ar izmainītu mentālo stāvokli noņem un nodrošini ieročus un sakaru līdzekļus. Resursi ir ierobežoti — vienmēr vispirms izmanto cietušā IFAK."
          }
        ],
        "qs": [
          {
            "id": "4.1-q1",
            "sec": 1,
            "q": "Ko noņem cietušajam ar izmainītu mentālo stāvokli?",
            "o": [
              "Ieročus un sakaru līdzekļus",
              "Ķiveri",
              "Apavus"
            ],
            "a": 0
          },
          {
            "id": "4.1-x1",
            "sec": 0,
            "q": "Kad sākas taktiskās lauka aprūpes posms?",
            "o": [
              "Kad ierodas evakuācija",
              "Kad cietušais un palīdzības sniedzējs vairs nav zem tieša pretinieka uguns",
              "Tiklīdz kāds ir ievainots"
            ],
            "a": 1
          },
          {
            "id": "4.1-x2",
            "sec": 0,
            "q": "Vai taktiskās lauka aprūpes laikā briesmas vairs nedraud?",
            "o": [
              "Jā, situācija ir droša",
              "Nē, taktiskā situācija var mainīties jebkurā brīdī",
              "Draud tikai naktī"
            ],
            "a": 1
          },
          {
            "id": "4.1-x3",
            "sec": 1,
            "q": "Kāds medicīniskais aprīkojums ir pieejams kaujas laikā?",
            "o": [
              "Tikai tas, ko palīdzības sniedzējs un karavīrs glābējs paņēmuši līdzi",
              "Viss slimnīcas aprīkojums",
              "Tas, ko atved evakuācija"
            ],
            "a": 0
          },
          {
            "id": "4.1-x4",
            "sec": 1,
            "q": "Kurš komplekts jāizmanto vispirms?",
            "o": [
              "Savs",
              "Cietušā individuālais komplekts",
              "Vienības rezerve"
            ],
            "a": 1
          },
          {
            "id": "4.1-x5",
            "sec": 1,
            "q": "Kurš ir taktiskās lauka aprūpes galvenais princips?",
            "o": [
              "Ātrums ir svarīgāks par visu",
              "Drošība ir pirmajā vietā",
              "Vispirms evakuācija"
            ],
            "a": 1
          }
        ]
      },
      {
        "id": "4.2",
        "title": "Saziņa, MIST un šķirošana",
        "min": 5,
        "key": "MIST nodod informāciju, šķirošana nosaka secību.",
        "secs": [
          {
            "h": "Saziņa un ziņojumi",
            "slide": "10.–11. slaidi",
            "p": "Nomierini cietušo un izskaidro katru darbību. Nekavējoties sazinies ar komandieri, izsauc evakuāciju ar 9-line. Nododot cietušo, sniedz MIST ziņojumu: mehānisms, ievainojumi, simptomi, ārstēšana."
          },
          {
            "h": "Šķirošanas prioritātes",
            "slide": "12.–13. slaidi",
            "li": [
              "#1 masīva (dzīvībai bīstama) asiņošana",
              "#2 traucēta elpceļu caurlaidība",
              "#3 penetrējoša trauma torsā",
              "#4 elpošanas mazspēja, #5 izmainīts mentālais stāvoklis"
            ]
          }
        ],
        "qs": [
          {
            "id": "4.2-q1",
            "sec": 1,
            "q": "Kuru cietušo aprūpē pirmo?",
            "o": [
              "Ar izmainītu mentālo stāvokli",
              "Ar elpošanas mazspēju",
              "Ar masīvu asiņošanu"
            ],
            "a": 2
          },
          {
            "id": "4.2-q2",
            "sec": 0,
            "q": "Ko nozīmē “M” MIST ziņojumā?",
            "o": [
              "Ievainojuma mehānisms",
              "Medikamenti",
              "MARCH"
            ],
            "a": 0
          },
          {
            "id": "4.2-x1",
            "sec": 0,
            "q": "Ar ko taktiskās lauka aprūpes laikā sazinies nekavējoties?",
            "o": [
              "Ar tiešo komandieri, lai jautātu pēc evakuācijas",
              "Ar ģimeni",
              "Ne ar vienu, līdz cietušais ir stabils"
            ],
            "a": 0
          },
          {
            "id": "4.2-x2",
            "sec": 0,
            "q": "Kā runā ar cietušo, ja tas ir iespējams?",
            "o": [
              "Nerunā, lai netraucētu",
              "Iedrošini, nomierini un skaidro katru darbību",
              "Uzdod tikai jautājumus par ievainojumu"
            ],
            "a": 1
          },
          {
            "id": "4.2-x3",
            "sec": 0,
            "q": "Kur dokumentē visu cietušajam sniegto aprūpi?",
            "o": [
              "Cietušā kartē",
              "Savā piezīmju grāmatiņā",
              "Nekur, to atceras"
            ],
            "a": 0
          },
          {
            "id": "4.2-x4",
            "sec": 1,
            "q": "Kura ir #2 prioritāte, šķirojot vairākus cietušos?",
            "o": [
              "Izmainīts mentālais stāvoklis",
              "Traucēta elpceļu caurlaidība",
              "Elpošanas mazspēja"
            ],
            "a": 1
          },
          {
            "id": "4.2-x5",
            "sec": 1,
            "q": "Ko šķirošanas laikā var uzdot palīdzības sniedzējam?",
            "o": [
              "Palīdzēt medicīnas personālam, uzraudzīt cietušo un sagatavot to evakuācijai",
              "Noteikt diagnozi",
              "Lemt par medikamentiem"
            ],
            "a": 0
          }
        ]
      }
    ]
  },
  {
    "n": 6,
    "code": "LV_6",
    "title": "Dzīvībai bīstamas asiņošanas apturēšana",
    "lessons": [
      {
        "id": "6.1",
        "title": "Asiņošanas veidi",
        "min": 5,
        "key": "Koši sarkana un pulsējoša nozīmē artēriju — rīkojies uzreiz.",
        "secs": [
          {
            "h": "Trīs veidi",
            "slide": "8.–11. slaidi",
            "li": [
              "Arteriāla: koši sarkana, pulsējoša — vajag tūlītēju palīdzību",
              "Venoza: tumši sarkana, vienmērīga, vidēja līdz spēcīga",
              "Kapilārā: lēna, pilienu veidā, nav dzīvībai bīstama"
            ]
          },
          {
            "h": "Kad tā NAV dzīvībai bīstama",
            "slide": "12. slaids",
            "p": "Nav pulsējošas vai vienmērīgas asiņošanas, nav asiņu peļķes, drēbes nav piesūkušās, pārsējs ir efektīvs un ekstremitāte nav amputēta."
          }
        ],
        "qs": [
          {
            "id": "6.1-q1",
            "sec": 0,
            "q": "Kāda ir arteriālā asiņošana?",
            "o": [
              "Tumši sarkana, vienmērīga",
              "Koši sarkana, pulsējoša",
              "Pilienu veidā"
            ],
            "a": 1
          },
          {
            "id": "6.1-x1",
            "sec": 0,
            "q": "Kāda ir venoza asiņošana?",
            "o": [
              "Tumši sarkana, vienmērīga",
              "Koši sarkana, pulsējoša",
              "Ļoti lēna, pa pilienam"
            ],
            "a": 0
          },
          {
            "id": "6.1-x2",
            "sec": 0,
            "q": "Kāda ir kapilāra asiņošana?",
            "o": [
              "Ļoti lēna, parasti asins pilēšana, nav dzīvībai bīstama",
              "Spēcīga strūkla",
              "Vienmērīga un tumša"
            ],
            "a": 0
          },
          {
            "id": "6.1-x3",
            "sec": 0,
            "q": "Kāpēc artērijas bojājumam vajadzīga tūlītēja palīdzība?",
            "o": [
              "Artērijās asinis plūst no sirds uz audiem, un asiņošana ir strauja",
              "Artērijas atrodas tikai virspusē",
              "Artērijas pašas ātri sadzīst"
            ],
            "a": 0
          },
          {
            "id": "6.1-x4",
            "sec": 1,
            "q": "Kura pazīme liecina, ka asiņošana NAV dzīvībai bīstama?",
            "o": [
              "Drēbes piesūkušās ar asinīm",
              "Pārsējs ir efektīvs un nav piesūcies ar asinīm",
              "Uz zemes ir asiņu peļķe"
            ],
            "a": 1
          }
        ]
      },
      {
        "id": "6.2",
        "title": "Taktiskā žņauga lietošana",
        "min": 7,
        "key": "Zem uguns — augstu un cieši. Aizsegā — 5–8 cm virs brūces uz ādas, pārbaudi pulsu, pieraksti laiku.",
        "secs": [
          {
            "h": "Kad asiņošana ir dzīvībai bīstama",
            "slide": "6. modulis, 13. slaids; 3. modulis, 13. slaids",
            "p": "Ar lielas artērijas bojājumu cietušais var noasiņot līdz nāvei 3 minūšu laikā. Pazīmes:",
            "li": [
              "pulsējoša (arteriāla) vai vienmērīga (venoza) asiņošana no brūces",
              "koši sarkanu asiņu peļķe uz zemes, ar asinīm piesūkušās virsdrēbes",
              "pārsējs ir neefektīvs vai rokas, kājas traumatiska amputācija"
            ]
          },
          {
            "h": "Kur uzlikt žņaugu",
            "slide": "3. modulis, 9., 14. slaidi; 6. modulis, 18.–19. slaidi",
            "p": "Ugunsdarbības zonā (CUF) žņaugu uzliek “augstu un cieši” virs ievainojuma un vispirms izmanto cietušā žņaugu. Taktiskās lauka aprūpes (TFC) fāzē žņaugu uzliek apzināti: 5–8 cm virs brūces, tieši uz ādas, nevis virs apģērba."
          },
          {
            "h": "Pārbaudi efektivitāti un pieraksti laiku",
            "slide": "6. modulis, 19.–22. slaidi",
            "p": "Asiņošana jāaptur vienas minūtes laikā, žņaugs pilnībā jānostiprina trīs minūšu laikā.",
            "li": [
              "Efektīvs žņaugs: asiņošana pilnībā apturēta UN distālā pulsa nav.",
              "Ja pirmais žņaugs asiņošanu neaptur, uzliec otru blakus pirmajam.",
              "Pieraksti uzlikšanas laiku — tas vajadzīgs nākamajam aprūpes līmenim.",
              "Nelieto improvizētus žņaugus: ja žņauga nav, tamponē brūci un turi tiešu spiedienu."
            ]
          }
        ],
        "qs": [
          {
            "id": "6.2-q1",
            "sec": 1,
            "q": "Kur taktiskās lauka aprūpes (TFC) fāzē uzliek žņaugu?",
            "o": [
              "Virs apģērba, cik augstu vien iespējams",
              "5–8 cm virs brūces, tieši uz ādas",
              "Tieši uz brūces"
            ],
            "a": 1
          },
          {
            "id": "6.2-q2",
            "sec": 2,
            "q": "Kad žņaugs ir efektīvs?",
            "o": [
              "Asiņošana ir samazinājusies",
              "Asiņošana pilnībā apturēta un distālā pulsa nav",
              "Ekstremitāte kļuvusi bāla"
            ],
            "a": 1
          },
          {
            "id": "6.2-q3",
            "sec": 0,
            "q": "Kura pazīme liecina par dzīvībai bīstamu asiņošanu?",
            "o": [
              "Asins pilēšana no nobrāzuma",
              "Koši sarkanu asiņu peļķe un piesūkušās drēbes",
              "Zilums ap brūci"
            ],
            "a": 1
          },
          {
            "id": "6.2-x1",
            "sec": 1,
            "q": "Cik ātri ar žņaugu jāaptur asiņošana?",
            "o": [
              "Vienas minūtes laikā; pilnībā nostiprina trīs minūšu laikā",
              "Desmit minūšu laikā",
              "Laika nav nozīmes"
            ],
            "a": 0
          },
          {
            "id": "6.2-x2",
            "sec": 1,
            "q": "Kāpēc jāpieraksta žņauga uzlikšanas laiks?",
            "o": [
              "Lai medicīnas personāls nākamajā aprūpes līmenī varētu lemt par tālāko",
              "Lai zinātu, kad to noņemt pašam",
              "Tas nav vajadzīgs"
            ],
            "a": 0
          },
          {
            "id": "6.2-x3",
            "sec": 1,
            "q": "Vai žņaugu var izmantot atkārtoti?",
            "o": [
              "Jā, ja tas nav bojāts",
              "Nē, tā ir vienreizlietojama ierīce",
              "Tikai treniņos"
            ],
            "a": 1
          },
          {
            "id": "6.2-x4",
            "sec": 2,
            "q": "Pirmais žņaugs neaptur asiņošanu. Ko dari?",
            "o": [
              "Noņem to un uzliec no jauna",
              "Uzliec otru žņaugu blakus pirmajam",
              "Gaidi evakuāciju"
            ],
            "a": 1
          },
          {
            "id": "6.2-x5",
            "sec": 2,
            "q": "Kura ir bieža kļūda, lietojot žņaugu?",
            "o": [
              "Vaļīga žņauga uzlikšana",
              "Žņauga laika pierakstīšana",
              "Cietušā žņauga izmantošana"
            ],
            "a": 0
          },
          {
            "id": "6.2-x6",
            "sec": 2,
            "q": "Žņauga nav. Vai drīkst lietot improvizētu žņaugu?",
            "o": [
              "Jā, jebkurš der",
              "Nē; tamponē brūci un turi tiešu spiedienu",
              "Jā, ja tas ir šaurs"
            ],
            "a": 1
          }
        ]
      },
      {
        "id": "6.3",
        "title": "Tamponēšana un pārejas zonas",
        "min": 6,
        "key": "Kur žņaugs neder: tamponē, spied 3 minūtes, nostiprini.",
        "secs": [
          {
            "h": "Pārejas zonas",
            "slide": "26. slaids",
            "p": "Pārejas zonas ir vietas, kur kakls un ekstremitātes savienojas ar torsu: kakla pamatne, paduses, cirkšņi. Tur žņaugu nevar uzlikt, bet asinsvadus var nospiest ar tiešu spiedienu."
          },
          {
            "h": "Tamponē un nostiprini",
            "slide": "28.–37. slaidi",
            "li": [
              "Tamponē brūci ar hemostatisko marli; lielai brūcei var vajadzēt vairāk marles.",
              "Turi tiešu spiedienu vismaz 3 minūtes.",
              "Nostiprini ar nospiedošo pārsēju; cirksnī var lietot spiedienu pastiprinošu priekšmetu, nostiprinātu ar žņaugu."
            ]
          }
        ],
        "qs": [
          {
            "id": "6.3-q1",
            "sec": 1,
            "q": "Cik ilgi tur spiedienu uz tamponēto brūci?",
            "o": [
              "30 sekundes",
              "Vismaz 3 minūtes",
              "Līdz evakuācijai"
            ],
            "a": 1
          },
          {
            "id": "6.3-x1",
            "sec": 0,
            "q": "Kas ir \"pārejas\" zonas?",
            "o": [
              "Vietas, kur kakls un ekstremitātes savienojas ar torsu",
              "Plaukstas un pēdas",
              "Vieta starp diviem žņaugiem"
            ],
            "a": 0
          },
          {
            "id": "6.3-x2",
            "sec": 0,
            "q": "Ko dara ar asiņošanu \"pārejas\" zonā, kur žņaugu nevar uzlikt?",
            "o": [
              "Tamponē brūci, ja iespējams ar hemostatisko pārsēju, un tur spiedienu",
              "Uzliek žņaugu uz torsa",
              "Neko, gaida evakuāciju"
            ],
            "a": 0
          },
          {
            "id": "6.3-x3",
            "sec": 1,
            "q": "Ar ko nostiprina visus pārsējus nopietnas asiņošanas gadījumā?",
            "o": [
              "Ar nospiedošajiem pārsējiem vai elastīgajām saitēm",
              "Ar līmlenti",
              "Nenostiprina"
            ],
            "a": 0
          },
          {
            "id": "6.3-x4",
            "sec": 1,
            "q": "Kā saproti, ka nospiedošais pārsējs ir par ciešu?",
            "o": [
              "Āda zem tā ir vēsa, zilgana vai nejūtīga, vai nav distālā pulsa",
              "Cietušais sūdzas par niezi",
              "Pārsējs ir balts"
            ],
            "a": 0
          },
          {
            "id": "6.3-x5",
            "sec": 1,
            "q": "Ko var izmantot kā spiedienu pastiprinošu priekšmetu cirkšņa zonā?",
            "o": [
              "Piemēram, zābaku, nostiprinātu ar žņaugu",
              "Ledus maisiņu",
              "Neko, pietiek ar rokām"
            ],
            "a": 0
          }
        ]
      }
    ]
  }
];

export const SCENARIOS: TrainingScenario[] = [
  {
    "id": "patrol",
    "title": "Patruļa mežā: masīva asiņošana",
    "summary": "No pirmā šāviena līdz cietušā nodošanai evakuācijai.",
    "modules": [
      3,
      6,
      4
    ],
    "levels": [
      {
        "title": "Zem uguns",
        "module": 3,
        "steps": [
          {
            "mode": "text",
            "src": "3. modulis, 4.–7. slaidi",
            "sit": "Patruļa mežā. Pēc šāviena zemessargs krīt 20 m no tevis, viņam asiņo augšstilbs. Pretinieka uguns turpinās.",
            "q": "Ko tu dari pirmajās sekundēs un kāpēc?",
            "o": [
              "Nekavējoties skriet pie cietušā",
              "Atbildēt ar pretuguni, ieņemt aizsegu un likt cietušajam sniegt sev palīdzību",
              "Saukt pēc evakuācijas un gaidīt"
            ],
            "a": 1,
            "fb": "Nekad nemēģini glābt cietušo, līdz nav iegūts uguns pārspēks — citādi var būt otrs cietušais.",
            "rubric": [
              {
                "kw": "(pretugun|uguns pārsp|apspie|nospie|return fire|superiority|suppress)",
                "label": "Atbild ar pretuguni un iegūst uguns pārspēku",
                "explain": "Labākā medicīna ugunsdarbības zonā ir uguns pārspēks (3. modulis, 4.–6. slaidi).",
                "follow": "Kāpēc nedrīkst skriet pie cietušā, kamēr nav uguns pārspēka?",
                "lesson": "3.1"
              },
              {
                "kw": "(aizseg|cover)",
                "label": "Pats ieņem aizsegu",
                "explain": "Vispirms pats ieņem aizsegu (3. modulis, 4. slaids).",
                "follow": "Kur tu atrodies, kamēr apspied pretinieka uguni?",
                "lesson": "3.1"
              },
              {
                "kw": "(pašpalīdz|sev palīdz|self.?aid|instruē|komand|liec.*cietuš|tell the casualty)",
                "label": "Instruē cietušo sniegt pašpalīdzību",
                "explain": "Dod komandu cietušajam ieņemt aizsegu un sniegt sev palīdzību (3. modulis, 7. slaids).",
                "follow": "Ko tu liec darīt cietušajam, ja viņš vēl spēj kustēties?",
                "lesson": "3.1"
              }
            ],
            "pitfalls": [
              {
                "kw": "(skrien|uzreiz pie cietuš|run to)",
                "explain": "Skriešana pie cietušā zem uguns var radīt otru cietušo."
              }
            ]
          },
          {
            "mode": "choice",
            "src": "3. modulis, 9., 14., 18. slaidi",
            "sit": "Uguns pārspēks iegūts. Cietušais nereaģē. No augšstilba pulsē koši sarkanas asinis.",
            "q": "Kā tu aptur asiņošanu un ko dari tālāk?",
            "o": [
              "Uzlikt savu žņaugu tieši uz brūces",
              "Uzlikt cietušā žņaugu “augstu un cieši” un pārvietot viņu aizsegā",
              "Spiest brūci ar roku un gaidīt mediķi"
            ],
            "a": 1,
            "fb": "Vispirms izmanto cietušā žņaugu, uzliec to augstu un cieši virs ievainojuma, tad pārvieto cietušo aizsegā.",
            "rubric": [
              {
                "kw": "(cietušā žņaug|viņa žņaug|no cietušā|no viņa|casualty.?s tourniquet|his tourniquet|their tourniquet)",
                "label": "Izmanto cietušā žņaugu",
                "explain": "Palīdzot cietušajam, vispirms izmanto viņa žņaugu, nevis savu (3. modulis, 14., 18. slaidi).",
                "follow": "Kāpēc vispirms izmanto cietušā, nevis savu žņaugu?",
                "lesson": "3.2"
              },
              {
                "kw": "(augstu|high)",
                "label": "Uzliek augstu un cieši virs ievainojuma",
                "explain": "Ugunsdarbības zonā žņaugu uzliek “augstu un cieši” (3. modulis, 9. slaids).",
                "follow": "Kur tieši uz kājas tu uzliec žņaugu ugunsdarbības zonā?",
                "lesson": "6.2"
              },
              {
                "kw": "(pārvieto|aizseg|velk|drag|move|cover)",
                "label": "Pārvieto cietušo aizsegā",
                "explain": "Pēc asiņošanas apturēšanas pārvieto cietušo nosacīti drošākā vietā (3. modulis, 22. slaids).",
                "follow": "Ko tu dari uzreiz pēc žņauga uzlikšanas?",
                "lesson": "3.3"
              }
            ],
            "pitfalls": [
              {
                "kw": "(savu žņaug|my own|own tourniquet)",
                "explain": "Savu žņaugu izmanto tikai tad, ja cietušajam tā nav."
              }
            ]
          },
          {
            "mode": "choice",
            "src": "3. modulis, 22.–23. slaidi",
            "sit": "Cietušais jāpārvieto 15 m līdz aizsegam. Pretinieks joprojām var šaut.",
            "q": "Kā tu pārvieto cietušo un kam pievērs uzmanību?",
            "o": [
              "Vispirms nostiprināt kaklu un mugurkaulu",
              "Ātri vilkt aiz vestes vilkšanas roktura uz aizsegu",
              "Gaidīt nestuves"
            ],
            "a": 1,
            "fb": "Ugunsdarbības zonā par mugurkaula traumām nedomā — ātrums ir drošība.",
            "rubric": [
              {
                "kw": "(ātri|tūlīt|uzreiz|fast|quick)",
                "label": "Rīkojas ātri",
                "explain": "Ātrums ir drošība — jo ilgāk zem uguns, jo lielāks risks (3. modulis, 22. slaids).",
                "follow": "Kāpēc pārvietošanai jābūt ātrai?",
                "lesson": "3.3"
              },
              {
                "kw": "(vilk|rokturi|padus|nes|drag|carry|handle)",
                "label": "Izvēlas vilkšanas vai nešanas paņēmienu",
                "explain": "Piemēram, vilkšana aiz padusēm vai vestes roktura (3. modulis, 23. slaids).",
                "follow": "Kādu paņēmienu tu izmantotu, ja esi viens?",
                "lesson": "3.3"
              },
              {
                "kw": "(mugurkaul|spin)",
                "label": "Nekavējas ar mugurkaula imobilizāciju",
                "explain": "Ugunsdarbības zonā par mugurkaula traumām nedomā (3. modulis, 22. slaids).",
                "follow": "Vai zem uguns tu stabilizētu kaklu? Kāpēc?",
                "lesson": "3.3"
              }
            ],
            "pitfalls": []
          }
        ]
      },
      {
        "title": "Aizsegā: asiņošanas kontrole",
        "module": 6,
        "steps": [
          {
            "mode": "text",
            "src": "6. modulis, 18.–19., 22. slaidi",
            "sit": "Jūs esat aizsegā (TFC). Zem pirmā žņauga asiņošana turpinās, distālais pulss jūtams.",
            "q": "Žņaugs nedarbojas. Kā tu rīkojies un kāpēc?",
            "o": [
              "Uzlikt otru žņaugu blakus pirmajam, 5–8 cm virs brūces uz ādas",
              "Noņemt pirmo žņaugu un uzlikt to no jauna"
            ],
            "a": 0,
            "fb": "Ja žņaugs nav efektīvs, uzliec otru blakus pirmajam. Pirmo nenoņem.",
            "rubric": [
              {
                "kw": "(otr|vēl vien|second|another)",
                "label": "Uzliek otru žņaugu blakus pirmajam",
                "explain": "Ja asiņošana nav kontrolēta ar pirmo žņaugu, uzliec otro blakus pirmajam (6. modulis, 19. slaids).",
                "follow": "Ko tu dari ar pirmo žņaugu, kad uzliec otro?",
                "lesson": "6.2"
              },
              {
                "kw": "(5.?.?8|uz ādas|tieši uz|on the skin|skin)",
                "label": "5–8 cm virs brūces, tieši uz ādas",
                "explain": "TFC fāzē žņaugu uzliek apzināti 5–8 cm virs brūces tieši uz ādas (6. modulis, 18.–19. slaidi).",
                "follow": "Kāpēc aizsegā žņaugu liek uz ādas, nevis virs apģērba?",
                "lesson": "6.2"
              },
              {
                "kw": "(nenoņem|neatlaid|atstāj|keep|don.?t remove|do not remove|leave)",
                "label": "Pirmo žņaugu nenoņem",
                "explain": "Pirmo žņaugu atstāj; otro liek blakus (6. modulis, 19. slaids).",
                "follow": "Kas notiktu, ja pirmo žņaugu noņemtu?",
                "lesson": "6.2"
              }
            ],
            "pitfalls": [
              {
                "kw": "(improviz|josta|jostu|belt)",
                "explain": "Nelieto improvizētus žņaugus (6. modulis, 22. slaids)."
              },
              {
                "kw": "(noņem pirmo|remove the first)",
                "explain": "Pirmo žņaugu nenoņem."
              }
            ]
          },
          {
            "mode": "choice",
            "src": "6. modulis, 19.–20. slaidi",
            "sit": "Otrais žņaugs uzlikts.",
            "q": "Kā tu pārliecinies, ka tas strādā, un ko vēl izdari?",
            "o": [
              "Asiņošana mazinājusies — ar to pietiek",
              "Asiņošana pilnībā apturēta, distālā pulsa nav; pierakstu uzlikšanas laiku",
              "Atlaižu žņaugu ik pēc 15 minūtēm"
            ],
            "a": 1,
            "fb": "Efektīvs žņaugs: asiņošana pilnībā apturēta un distālā pulsa nav. Laiks jāpieraksta nākamajam aprūpes līmenim.",
            "rubric": [
              {
                "kw": "(apturēt|apstāj|nav asiņ|stopped|no bleed)",
                "label": "Pārbauda, ka asiņošana pilnībā apturēta",
                "explain": "Asiņošanai jābūt PILNĪBĀ apturētai (6. modulis, 20. slaids).",
                "follow": "Vai ar “mazāk asiņo” pietiek? Kāpēc?",
                "lesson": "6.2"
              },
              {
                "kw": "(puls)",
                "label": "Pārbauda, ka distālā pulsa nav",
                "explain": "Pārbaudi distālo pulsu — tam jāizzūd (6. modulis, 20. slaids).",
                "follow": "Kur tu pārbaudi distālo pulsu uz kājas?",
                "lesson": "6.2"
              },
              {
                "kw": "(laik|pierakst|time|record|T ?\\d)",
                "label": "Pieraksta uzlikšanas laiku",
                "explain": "Uzlikšanas laiks vajadzīgs medicīnas personālam nākamajā līmenī (6. modulis, 19. slaids).",
                "follow": "Kur tu pieraksti žņauga laiku?",
                "lesson": "6.2"
              }
            ],
            "pitfalls": [
              {
                "kw": "(atlaid|loosen|ik pēc)",
                "explain": "Žņaugu neatlaid, lai “atpūtinātu” ekstremitāti."
              }
            ]
          }
        ]
      },
      {
        "title": "Nodošana evakuācijai",
        "module": 4,
        "steps": [
          {
            "mode": "text",
            "src": "4. modulis, 10.–11. slaidi",
            "sit": "Ieradusies evakuācija. Tev 30 sekundēs jānodod cietušais.",
            "q": "Ko tu ziņo, nododot cietušo? Pamato, kāpēc katra daļa ir svarīga.",
            "o": [
              "Tikai to, ka ievainota kāja",
              "MIST: mehānisms, ievainojumi, simptomi, ārstēšana — arī abu žņaugu laiki",
              "Neko — mediķi paši redzēs"
            ],
            "a": 1,
            "fb": "Nododot cietušo, sniedz MIST ziņojumu, nolasot to no cietušā kartes (4. modulis, 11. slaids).",
            "rubric": [
              {
                "kw": "(mehānism|šāv|lode|šķemb|mechanism|gunshot|shot)",
                "label": "M — ievainojuma mehānisms",
                "explain": "Mehānisms palīdz mediķim paredzēt slēptus ievainojumus (4. modulis, 11. slaids).",
                "follow": "Kāds bija ievainojuma mehānisms šajā gadījumā?",
                "lesson": "4.2"
              },
              {
                "kw": "(ievainoj|augšstilb|kāj|injur|thigh|leg)",
                "label": "I — ievainojumi",
                "explain": "Nosauc visus atrastos ievainojumus (4. modulis, 11. slaids).",
                "follow": "Kurus ievainojumus tu atradi?",
                "lesson": "4.2"
              },
              {
                "kw": "(simptom|puls|elpo|samaņ|stāvok|sign|vital|conscious)",
                "label": "S — simptomi un stāvoklis",
                "explain": "Ziņo par elpošanu, pulsu, apziņu (4. modulis, 11. slaids).",
                "follow": "Kādi bija cietušā simptomi?",
                "lesson": "4.2"
              },
              {
                "kw": "(žņaug|ārstē|treat|tourniquet|laik|time)",
                "label": "T — ārstēšana un žņaugu laiki",
                "explain": "Ārstēšana ietver abus žņaugus un to uzlikšanas laikus (6. modulis, 19. slaids).",
                "follow": "Kāpēc mediķim jāzina žņauga uzlikšanas laiks?",
                "lesson": "6.2"
              }
            ],
            "pitfalls": []
          }
        ]
      }
    ]
  },
  {
    "id": "convoy",
    "title": "Kolonna: vairāki cietušie",
    "summary": "Pēc uzbrukuma kolonnai ir trīs ievainotie. Tev jānodrošina vieta, jāizlemj secība un jāziņo.",
    "modules": [
      4,
      6
    ],
    "levels": [
      {
        "title": "Pēc kontakta",
        "module": 4,
        "steps": [
          {
            "mode": "text",
            "src": "4. modulis, 4.–6. slaidi",
            "sit": "Pretinieka uguns ir apspiesta. Jūs esat aiz transportlīdzekļa, tiešas uguns vairs nav. Viens no ievainotajiem ir apjucis un tur rokās ieroci.",
            "q": "Ko tu dari, pirms sāc palīdzēt cietušajiem, un kāpēc?",
            "o": [
              "Uzreiz sāc apskati",
              "Izveido drošu perimetru; apjukušajam noņem un nodrošina ieroci un sakaru līdzekļus",
              "Gaidi evakuāciju"
            ],
            "a": 1,
            "fb": "Taktiskās lauka aprūpes posmā vispirms drošība: perimetrs pēc SOP, un cietušajam ar izmainītu mentālo stāvokli noņem ieročus un sakaru līdzekļus (4. modulis, 6. slaids).",
            "rubric": [
              {
                "kw": "(perimetr|drošīb|apsardz|modr)",
                "label": "Nodrošina drošu perimetru",
                "explain": "Izveido drošu perimetru saskaņā ar vienības SOP (4. modulis, 6. slaids).",
                "follow": "Kāpēc drošība ir pirmajā vietā arī pēc apšaudes?",
                "lesson": "4.1"
              },
              {
                "kw": "(ierok|ieroc)",
                "label": "Noņem apjukušajam ieroci",
                "explain": "Cietušajam ar izmainītu mentālo stāvokli ieroči jānoņem un jānodrošina (4. modulis, 6. slaids).",
                "follow": "Ko vēl noņem cietušajam ar izmainītu mentālo stāvokli?",
                "lesson": "4.1"
              },
              {
                "kw": "(rāc|sakar|radio)",
                "label": "Noņem sakaru līdzekļus",
                "explain": "Arī sakaru līdzekļi jānoņem (4. modulis, 6. slaids).",
                "follow": "Kāpēc ieroči un rācijas nav laba kombinācija apjukušam cietušajam?",
                "lesson": "4.1"
              }
            ],
            "pitfalls": [
              {
                "kw": "(evakuācij.*gaid|neko)",
                "explain": "Gaidīšana nav darbība: vispirms jānodrošina drošība un jāsāk aprūpe."
              }
            ]
          },
          {
            "mode": "choice",
            "src": "4. modulis, 7. slaids",
            "sit": "Tev ir savs komplekts, un katram ievainotajam ir sava IFAK.",
            "q": "Kura komplektu izmanto vispirms?",
            "o": [
              "Savu",
              "Cietušā individuālo komplektu",
              "Vienības rezervi"
            ],
            "a": 1,
            "fb": "Vienmēr vispirms izmanto cietušā individuālo pirmās palīdzības komplektu (4. modulis, 7. slaids).",
            "rubric": [
              {
                "kw": "x",
                "label": "Cietušā komplekts vispirms",
                "explain": "Vispirms cietušā IFAK (4. modulis, 7. slaids).",
                "follow": "Kāpēc savs komplekts paliek rezervē?",
                "lesson": "4.1"
              }
            ],
            "pitfalls": []
          }
        ]
      },
      {
        "title": "Šķirošana",
        "module": 4,
        "steps": [
          {
            "mode": "choice",
            "src": "4. modulis, 12. slaids",
            "sit": "Pirmajam ievainotajam asinis šļācas no augšstilba. Otrais krāc un nereaģē. Trešais ir apjucis, bet runā.",
            "q": "Kuram palīdzi pirmajam?",
            "o": [
              "Apjukušajam, jo viņš runā",
              "Tam, kuram šļācas asinis no augšstilba",
              "Tam, kurš krāc"
            ],
            "a": 1,
            "fb": "Pirmā prioritāte ir masīva (dzīvībai bīstama) asiņošana, otrā — traucēta elpceļu caurlaidība (4. modulis, 12. slaids).",
            "rubric": [
              {
                "kw": "x",
                "label": "Masīva asiņošana ir #1",
                "explain": "Šķirošanas secība: #1 masīva asiņošana (4. modulis, 12. slaids).",
                "follow": "Kāda ir #2 prioritāte?",
                "lesson": "4.2"
              }
            ],
            "pitfalls": []
          },
          {
            "mode": "text",
            "src": "4. modulis, 12. slaids; 6. modulis, 19. slaids",
            "sit": "Asiņošana augšstilbā apturēta ar žņaugu.",
            "q": "Kurš ir nākamais un kāpēc? Ko tu pieraksti par uzlikto žņaugu?",
            "o": [
              "Apjukušais",
              "Tas, kurš krāc (elpceļi); žņauga laiku pieraksta",
              "Neviens, gaidi mediķi"
            ],
            "a": 1,
            "fb": "Pēc asiņošanas — traucēta elpceļu caurlaidība (#2). Žņauga uzlikšanas laiks jāpieraksta (4. modulis, 12. slaids; 6. modulis, 19. slaids).",
            "rubric": [
              {
                "kw": "(elpce|krāc|airway)",
                "label": "Nākamais: traucēti elpceļi",
                "explain": "#2 prioritāte ir traucēta elpceļu caurlaidība (4. modulis, 12. slaids).",
                "follow": "Kāpēc krākšana norāda uz elpceļu problēmu?",
                "lesson": "4.2"
              },
              {
                "kw": "(laik|pulkste|pierakst)",
                "label": "Pieraksta žņauga laiku",
                "explain": "Žņauga laiks vajadzīgs nākamajam aprūpes līmenim (6. modulis, 19. slaids).",
                "follow": "Kur tu pieraksti žņauga laiku?",
                "lesson": "6.2"
              }
            ],
            "pitfalls": []
          }
        ]
      },
      {
        "title": "Saziņa un nodošana",
        "module": 4,
        "steps": [
          {
            "mode": "text",
            "src": "4. modulis, 10.–11. slaidi",
            "sit": "Cietušie ir aprūpēti. Evakuācija vēl nav izsaukta.",
            "q": "Ar ko un kā tu sazinies, un ko dokumentē?",
            "o": [
              "Ne ar vienu",
              "Ar tiešo komandieri par evakuāciju; visu aprūpi dokumentē cietušā kartē",
              "Tikai ar ģimeni"
            ],
            "a": 1,
            "fb": "Nekavējoties sazinies ar tiešo komandieri un jautā pēc evakuācijas; visu aprūpi dokumentē cietušā kartē (4. modulis, 10.–11. slaidi).",
            "rubric": [
              {
                "kw": "(komandier|vadīb)",
                "label": "Sazinās ar tiešo komandieri",
                "explain": "Nekavējoties sazinies ar tiešo komandieri (4. modulis, 10. slaids).",
                "follow": "Kāpēc par evakuāciju jāprasa nekavējoties?",
                "lesson": "4.2"
              },
              {
                "kw": "(evakuāc|medevac|tacevac|9.?line)",
                "label": "Pieprasa evakuāciju",
                "explain": "Jautā pēc evakuācijas (4. modulis, 10. slaids).",
                "follow": "Kā sauc evakuācijas pieprasījuma formātu?",
                "lesson": "4.2"
              },
              {
                "kw": "(kart|dokument)",
                "label": "Dokumentē cietušā kartē",
                "explain": "Visa aprūpe jādokumentē cietušā kartē (4. modulis, 11. slaids).",
                "follow": "Kas jāieraksta cietušā kartē?",
                "lesson": "4.2"
              }
            ],
            "pitfalls": []
          }
        ]
      }
    ]
  },
  {
    "id": "junction",
    "title": "Šķemba cirksnī",
    "summary": "Ievainojums tik tuvu torsam, ka žņaugu uzlikt nevar. Tev jāaptur asiņošana citādi.",
    "modules": [
      6
    ],
    "levels": [
      {
        "title": "Novērtējums",
        "module": 6,
        "steps": [
          {
            "mode": "choice",
            "src": "6. modulis, 13. slaids",
            "sit": "Esat aizsegā. Zemessargam pēc sprādziena ir brūce cirkšņa rajonā. Bikses ir piesūkušās ar asinīm, uz zemes veidojas koši sarkana peļķe.",
            "q": "Vai šī asiņošana ir dzīvībai bīstama?",
            "o": [
              "Nē, tā ir kapilāra",
              "Jā: koši sarkanu asiņu peļķe un piesūkušās drēbes",
              "Nav iespējams pateikt"
            ],
            "a": 1,
            "fb": "Koši sarkanu asiņu peļķe un ar asinīm piesūkušās drēbes ir dzīvībai bīstamas asiņošanas pazīmes (6. modulis, 13. slaids).",
            "rubric": [
              {
                "kw": "x",
                "label": "Atpazīst dzīvībai bīstamu asiņošanu",
                "explain": "Pazīmes: peļķe, piesūkušās drēbes (6. modulis, 13. slaids).",
                "follow": "Kuras vēl ir dzīvībai bīstamas asiņošanas pazīmes?",
                "lesson": "6.1"
              }
            ],
            "pitfalls": []
          },
          {
            "mode": "choice",
            "src": "6. modulis, 26. slaids",
            "sit": "Brūce ir tieši cirkšņa krokā.",
            "q": "Vai šeit var uzlikt žņaugu?",
            "o": [
              "Jā, augstu un cieši",
              "Nē, tā ir \"pārejas\" zona, kur žņaugu uzlikt nevar",
              "Jā, uz torsa"
            ],
            "a": 1,
            "fb": "\"Pārejas\" zonas ir vietas, kur kakls un ekstremitātes savienojas ar torsu; tur žņaugu bieži nevar uzlikt (6. modulis, 26. slaids).",
            "rubric": [
              {
                "kw": "x",
                "label": "Atpazīst pārejas zonu",
                "explain": "Cirksnis ir pārejas zona (6. modulis, 26. slaids).",
                "follow": "Kuras vēl ir pārejas zonas?",
                "lesson": "6.3"
              }
            ],
            "pitfalls": []
          }
        ]
      },
      {
        "title": "Asiņošanas apturēšana",
        "module": 6,
        "steps": [
          {
            "mode": "text",
            "src": "6. modulis, 28.–29. slaidi",
            "sit": "Tev ir cietušā IFAK ar hemostatisko pārsēju un marli.",
            "q": "Kā tu aptur asiņošanu? Apraksti soļus un cik ilgi.",
            "o": [
              "Uzlieku žņaugu",
              "Tamponēju brūci ar hemostatisko pārsēju un turu spiedienu vismaz 3 minūtes",
              "Uzlieku plāksteri"
            ],
            "a": 1,
            "fb": "Pārejas zonā tamponē brūci (ja iespējams ar hemostatisko pārsēju) un turi tiešu spiedienu vismaz 3 minūtes (6. modulis, 28.–29. slaidi).",
            "rubric": [
              {
                "kw": "(tampon|aizpild)",
                "label": "Tamponē brūci",
                "explain": "Brūci tamponē, aizpildot to (6. modulis, 29. slaids).",
                "follow": "Ko dari, ja ar vienu pārsēju nepietiek?",
                "lesson": "6.3"
              },
              {
                "kw": "(hemostat|marl)",
                "label": "Izmanto hemostatisko pārsēju",
                "explain": "Hemostatiskais pārsējs veicina asinsreci (6. modulis, 27.–28. slaidi).",
                "follow": "Kas ir IFAK sastāvā asiņošanas apturēšanai?",
                "lesson": "6.3"
              },
              {
                "kw": "(3|trīs).{0,12}min|spiedien",
                "label": "Tur spiedienu vismaz 3 minūtes",
                "explain": "Spiedienu tur vismaz 3 minūtes (6. modulis, 29. slaids).",
                "follow": "Kāpēc spiediens jātur, arī lietojot hemostatisko pārsēju?",
                "lesson": "6.3"
              }
            ],
            "pitfalls": []
          },
          {
            "mode": "choice",
            "src": "6. modulis, 31.–32. slaidi",
            "sit": "Asiņošana apturēta. Tu nostiprini tamponādi ar nospiedošo pārsēju. Pēc brīža kāja zem pārsēja kļūst vēsa un zilgana.",
            "q": "Ko tas nozīmē, un ko dari?",
            "o": [
              "Viss kārtībā",
              "Pārsējs ir par ciešu; pārsien to brīvāk un turpini novērot",
              "Uzliec vēl vienu pārsēju virsū"
            ],
            "a": 1,
            "fb": "Vēsa, zilgana vai nejūtīga āda zem pārsēja nozīmē, ka tas ir par ciešu; pārsien brīvāk un pārbaudi regulāri (6. modulis, 32. slaids).",
            "rubric": [
              {
                "kw": "x",
                "label": "Pārbauda nospiedošo pārsēju",
                "explain": "Pārsējs par ciešu: pārsien brīvāk (6. modulis, 32. slaids).",
                "follow": "Kad atkārtoti pārbaudi pārsēju?",
                "lesson": "6.3"
              }
            ],
            "pitfalls": []
          }
        ]
      },
      {
        "title": "Pirms evakuācijas",
        "module": 4,
        "steps": [
          {
            "mode": "text",
            "src": "4. modulis, 11. slaids",
            "sit": "Ieradusies evakuācija.",
            "q": "Ko tu ziņo, nododot cietušo?",
            "o": [
              "Neko",
              "MIST: mehānisms, ievainojumi, simptomi, aprūpe — nolasot no cietušā kartes",
              "Tikai vārdu"
            ],
            "a": 1,
            "fb": "Nododot cietušo, sniedz MIST ziņojumu, nolasot to no cietušā kartes (4. modulis, 11. slaids).",
            "rubric": [
              {
                "kw": "(mehānism|sprādzien|šķemb)",
                "label": "M — mehānisms",
                "explain": "Nosauc ievainojuma mehānismu (4. modulis, 11. slaids).",
                "follow": "Kāds bija mehānisms?",
                "lesson": "4.2"
              },
              {
                "kw": "(ievainoj|cirksn|brūc)",
                "label": "I — ievainojumi",
                "explain": "Nosauc ievainojumus (4. modulis, 11. slaids).",
                "follow": "Kur bija brūce?",
                "lesson": "4.2"
              },
              {
                "kw": "(simptom|elpo|samaņ|stāvok)",
                "label": "S — simptomi",
                "explain": "Ziņo par cietušā stāvokli (4. modulis, 11. slaids).",
                "follow": "Kādus simptomus novēroji?",
                "lesson": "4.2"
              },
              {
                "kw": "(tampon|pārsēj|aprūp|ārstē)",
                "label": "T — veiktā aprūpe",
                "explain": "Ziņo, ko izdarīji (4. modulis, 11. slaids).",
                "follow": "Kāpēc mediķim jāzina par tamponādi?",
                "lesson": "4.2"
              }
            ],
            "pitfalls": []
          }
        ]
      }
    ]
  }
];

export const LESSONS: (Lesson & { module: CourseModule })[] = COURSE.flatMap((m) => m.lessons.map((l) => ({ ...l, module: m })));

export function lessonById(id: string) {
  return LESSONS.find((l) => l.id === id);
}
