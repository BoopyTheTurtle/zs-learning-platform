# Source audit, 2026-11-12: Normatīvie akti

This page records which sources an AI agent fetched for the course "Normatīvie akti" (syllabus section 4), where each came from, and what the agent checked. The agent was Claude, working in the owner's session. No human has verified any row yet.

The files sit in `docs/Normativie akti/`, outside git. A SHA-256 hash ties each row to its file.

## How the agent checked

- **Laws and Cabinet regulations.** The agent opened each act on likumi.lv, read the status field and the displayed edition ("Attēlotā redakcija"), and saved the print view of that edition (`body_print.php` with the edition date). Likumi.lv states that its consolidated texts are informative; *Latvijas Vēstnesis* holds the official text.
- **Ministry regulations.** The agent searched the document lists of mod.gov.lv and mil.lv. Mod.gov.lv holds none of them. Mil.lv publishes them under "Likumi un MK noteikumi". The agent read each file's header for the latest amendment it cites. No public register shows whether an internal regulation is in force, so that column reads "unconfirmed".
- **Format.** Likumi.lv refused its PDF export to a plain request (HTTP 401), so the laws are HTML print views. The seven PDF files carry a text layer; none needs OCR.

## Sources for the nine topics

Checked on 2026-11-12 between 12:05 and 12:17 UTC.

| Syllabus no. | Topic | Act | Source | Status | Edition fetched | File | SHA-256 |
|---|---|---|---|---|---|---|---|
| 1 | 4.6 | Militārā dienesta likums | [likumi.lv 63405](https://likumi.lv/ta/id/63405-militara-dienesta-likums) | in force | 20.06.2025 to 31.12.2026 | `likumi_63405_militara-dienesta-likums_red-2025-06-20.html` | `1e46f2d0611966b4babe5322efc91c0015a8787a3cc8dcd1dde02a8c886b7a8d` |
| 2 | 4.7 | Latvijas Republikas Zemessardzes likums | [likumi.lv 210634](https://likumi.lv/ta/id/210634) | in force | from 29.05.2026 | `likumi_210634_zemessardzes-likums_red-2026-05-29.html` | `27e873cd2d2a5b0a11eadf6f8c86c9b8cd6d05c28718a617cb689ca2edd002ba` |
| 4 | 4.4, 4.9 | Militārās disciplināratbildības likums | [likumi.lv 318749](https://likumi.lv/ta/id/318749-militaras-disciplinaratbildibas-likums) | in force | from 19.04.2023 | `likumi_318749_militaras-disciplinaratbildibas-likums_red-2023-04-19.html` | `2d5e78f49c6a82c9de356c9d99909461b20082a752a3b839f46afca35b8f73fc` |
| added | 4.9 | Krimināllikums (chapter XXV, "Noziedzīgi nodarījumi militārajā dienestā") | [likumi.lv 88966](https://likumi.lv/ta/id/88966) | in force | 05.11.2026 to 24.11.2026 | `likumi_88966_kriminallikums_red-2026-11-05.html` | `a98245dce829ea9d6bf99909a86e2144c26d9abb6fcbc1a3691b92bc9969e5a9` |
| 14, replacement | 4.2 | Ministru kabineta 14.01.2020 noteikumi Nr. 26, "Noteikumi par karavīra formas tērpiem un atšķirības zīmēm" | [likumi.lv 311981](https://likumi.lv/ta/id/311981) | in force | from 06.02.2025 | `likumi_311981_mk-26_karavira-formas-terpi_red-2025-02-06.html` | `8516f726b68b18ceef3e9bfd4b4b1c5d346c115f77e8af01c79aeaa5b3c0ba85` |
| 14, as cited | 4.2 | AM 17.07.2012 noteikumi Nr. 18-NOT (uniforms, insignia, decorations) | [mil.lv](https://www.mil.lv/sites/mil/files/document/Noteikumi_par_formasterpiem_atskiribas_zimem.pdf) | unconfirmed | amended to 27.10.2014 (Nr. 47-NOT) | `mil_18-not_formasterpi-atskiribas-zimes.pdf` | `74f94730a92915075e0753f755a0e4488675b76950b1ae4f736a961d27779963` |
| 3 | 4.1 | AM 03.08.2012 noteikumi Nr. 21-NOT, "Militārā dienesta iekārtas reglaments" | [mil.lv](https://www.mil.lv/sites/mil/files/document/Militara%20dienesta%20iekartas%20reglaments.pdf) | unconfirmed | amended to 26.08.2019 (Nr. 28-NOT) | `mil_militara-dienesta-iekartas-reglaments.pdf` | `bc3fc58de1783efcf305c32bb4f4aa368f1ba4d64e51c427a4eb3e957e677c13` |
| 5 | 4.5 | AM 22.05.2008 noteikumi Nr. 34-NOT, "Karavīru un zemessargu apbalvošanas reglaments" | [mil.lv](https://www.mil.lv/sites/mil/files/document/Apbalvosanas_reglaments.pdf) | unconfirmed | amended to 12.02.2018 (Nr. 4-NOT) | `mil_apbalvosanas-reglaments.pdf` | `3ab7c1acd5905378111e7b18c81f3df44bc7dcc267a73e433d817e31d750e3d2` |
| 6 | 4.8 | AM 21.07.2008 noteikumi Nr. 63-NOT, "Sardzes (apsardzes) reglaments" | [mil.lv](https://www.mil.lv/sites/mil/files/document/sardzes_reglaments.pdf) | unconfirmed | cites no amendment | `mil_sardzes-reglaments.pdf` | `8d8bb0e7c72d13d211c3362528c2ddf580503071d7ef37db22c05166e796a74d` |

Source 15, the book *Bruņoto konfliktu likums* (MVP, 2009), which serves topic 4.3, has no public copy the agent could find. The owner supplies it.

## Other syllabus sources found on the way

| Syllabus no. | Act | Source | Status | Edition fetched | File | SHA-256 |
|---|---|---|---|---|---|---|
| 8 | AM 07.04.2006 noteikumi Nr. 8-not, "Ierindas noteikumi" | [mil.lv](https://www.mil.lv/sites/mil/files/document/ierindas_noteikumi.pdf) | unconfirmed | cites no amendment | `mil_ierindas-noteikumi.pdf` | `56ec568c28c60b335116b6500f14dbdd66469ea60c436a3d31863ebca0f7c032` |
| 23 | "Karavīra individuālās aizsardzības sistēma", user manual, VA "Tēvijas sargs", 160 pages | [mod.gov.lv](https://www.mod.gov.lv/sites/mod/files/document/karavira_ias_0.pdf) | listed as the 2008 edition | 2008 | `mod_karavira-individualas-aizsardzibas-sistema_2008.pdf` | `3654c9ad1ea06d115e7b671febfce04a2a5fcb0af33db02a16d30e4556660265` |
| 33, older act | AM 24.07.2009 noteikumi Nr. 60-NOT, "Ieroču reglaments" | [mil.lv](https://www.mil.lv/sites/mil/files/document/ierocu_regl.pdf) | likely replaced | amended to 17.08.2015 (Nr. 22-NOT) | `mil_ierocu-reglaments.pdf` | `b4df43bec9d1c70d5999ab2dc2a7316b0f671babc4b16d75ad6da934c614353a` |

## Findings the owner must settle

1. **Source 14 changed hands.** The syllabus cites the ministry's 2012 regulation Nr. 18-NOT. The Cabinet's regulation Nr. 26 of 2020 now governs the soldier's uniform, and section 37 of the Zemessardzes likums binds guardsmen to the soldiers' rules. The agent takes Nr. 26 as the current source under the syllabus rule on replaced acts. It found no document that repeals Nr. 18-NOT, and Nr. 26 may omit the appearance requirements that topic 4.2 names.
2. **Source 33 is the wrong act.** The syllabus cites Nr. 38-NOT of 29.11.2019. Mil.lv publishes only the 2009 regulation Nr. 60-NOT. Keep the fetched file out of the index until the owner supplies the 2019 act.
3. **Topic 4.9 needs the Krimināllikums.** The syllabus cites the disciplinary law for criminal offences in military service. Chapter XXV of the Krimināllikums defines them, so the agent added it.
4. **Two editions expire soon.** The Krimināllikums edition ends on 24.11.2026; fetch the next one on 25.11.2026. The Militārā dienesta likums edition ends on 31.12.2026; fetch the next one on 01.01.2027. Likumi.lv also lists editions of that law for 01.01.2028 and 01.01.2030.
5. **Four ministry regulations lack a status check.** Mil.lv may lag behind the ministry's own record. Someone with access to that record confirms that the fetched editions of Nr. 21-NOT, Nr. 34-NOT, Nr. 63-NOT, and Nr. 8-not are current.

## Ingest

No file is in the index yet. On 2026-11-12 at 12:56 UTC the agent, on the owner's instruction, uploaded ten files to the `zsdemo` stack as `owner1` with classification `public`. Every upload failed at the embedding step, and the knowledge service published nothing: `zsdemo` still holds its 16 TCCC decks and no other document.

The hosted provider caused the failure. It answers HTTP 402, `billing_payment_failure`, to both embedding and chat requests until the owner settles the account. The upload is idempotent, so the same command runs again once the provider answers.

The agent held two files back: the 2009 "Ieroču reglaments" (finding 2) and regulation Nr. 18-NOT (finding 1). Each waits for the owner's decision.

## The remaining sources

The owner asked for all 39 syllabus sources in the index. The agent holds 9 of them after today, counting Nr. 26 for source 14. It has searched for none of the other 30.

| Group | Syllabus nos. | Likely route |
|---|---|---|
| Internal NBS and ministry documents | 7, 9, 12, 13, 19, 21, 22, 33 | the owner, from the unit |
| Latvian books | 10, 15, 16, 17, 18, 20, 25, 26, 27, 32, 36 | the owner's copies; scans need OCR |
| Foreign military publications | 11, 24, 34, 37 | public release sites for 24, 34, and 37; 11 from the owner |
| NATO standards | 29, 30, 31 | the NATO Standardization Office, if releasable |
| Academic works | 28, 38, 39 | the publishers |
| Web page | 35 | fetch and check that the link still works |
