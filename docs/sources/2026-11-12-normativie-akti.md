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

Source 15, the book *Bruņoto konfliktu likums* (MVP, 2009), which serves topic 4.3, has no public copy the agent could find. On 2026-11-13 the owner shelved topic 4.3 and decided against sourcing the book, so the course runs without that topic for now.

## Other syllabus sources found on the way

| Syllabus no. | Act | Source | Status | Edition fetched | File | SHA-256 |
|---|---|---|---|---|---|---|
| 8 | AM 07.04.2006 noteikumi Nr. 8-not, "Ierindas noteikumi" | [mil.lv](https://www.mil.lv/sites/mil/files/document/ierindas_noteikumi.pdf) | unconfirmed | cites no amendment | `mil_ierindas-noteikumi.pdf` | `56ec568c28c60b335116b6500f14dbdd66469ea60c436a3d31863ebca0f7c032` |
| 23 | "Karavīra individuālās aizsardzības sistēma", user manual, VA "Tēvijas sargs", 160 pages | [mod.gov.lv](https://www.mod.gov.lv/sites/mod/files/document/karavira_ias_0.pdf) | listed as the 2008 edition | 2008 | `mod_karavira-individualas-aizsardzibas-sistema_2008.pdf` | `3654c9ad1ea06d115e7b671febfce04a2a5fcb0af33db02a16d30e4556660265` |
| 33, older act | AM 24.07.2009 noteikumi Nr. 60-NOT, "Ieroču reglaments" | [mil.lv](https://www.mil.lv/sites/mil/files/document/ierocu_regl.pdf) | likely replaced | amended to 17.08.2015 (Nr. 22-NOT) | `mil_ierocu-reglaments.pdf` | `b4df43bec9d1c70d5999ab2dc2a7316b0f671babc4b16d75ad6da934c614353a` |

## Findings the owner must settle

1. **Source 14 changed hands.** The syllabus cites the ministry's 2012 regulation Nr. 18-NOT. The Cabinet's regulation Nr. 26 of 2020 now governs the soldier's uniform, and section 37 of the Zemessardzes likums binds guardsmen to the soldiers' rules. The agent takes Nr. 26 as the current source under the syllabus rule on replaced acts. It found no document that repeals Nr. 18-NOT. A check on 2026-11-13 confirmed that Nr. 26 omits the appearance requirements and the wearing order that topic 4.2 names; see the changes of that day.
2. **Source 33 is the wrong act.** The syllabus cites Nr. 38-NOT of 29.11.2019. Mil.lv publishes only the 2009 regulation Nr. 60-NOT. Keep the fetched file out of the index until the owner supplies the 2019 act.
3. **Topic 4.9 needs the Krimināllikums.** The syllabus cites the disciplinary law for criminal offences in military service. Chapter XXV of the Krimināllikums defines them, so the agent added it.
4. **Two editions expire soon.** The Krimināllikums edition ends on 24.11.2026; fetch the next one on 25.11.2026. The Militārā dienesta likums edition ends on 31.12.2026; fetch the next one on 01.01.2027. Likumi.lv also lists editions of that law for 01.01.2028 and 01.01.2030.
5. **Four ministry regulations lack a status check.** Mil.lv may lag behind the ministry's own record. Someone with access to that record confirms that the fetched editions of Nr. 21-NOT, Nr. 34-NOT, Nr. 63-NOT, and Nr. 8-not are current.

## Ingest

Ten files are in the index of the `zsdemo` stack. On 2026-11-12 between 14:46 and 14:51 UTC the agent, on the owner's instruction, uploaded them through `POST /v1/documents` as `owner1` with classification `public` and language `lv`. The stack ran from `main` at `4afd934` with the hosted embedder of the showcase (ADR-0014). Before the upload the agent checked each file against its hash in the tables above; all matched.

| File | Document id | Version id | Pages | Chunks |
|---|---|---|---|---|
| `likumi_63405_militara-dienesta-likums_red-2025-06-20.html` | `4a60cbcf-2c0a-4d5d-a0aa-0b6c0ef497a2` | `d26baa25-ddc5-4785-9f58-1bfee9dbf669` | 51 | 76 |
| `likumi_210634_zemessardzes-likums_red-2026-05-29.html` | `8bda0cee-d473-4ef8-9153-4ac6bcedee04` | `83ad4237-ea37-4e78-86d2-183c776ac7ba` | 32 | 48 |
| `likumi_318749_militaras-disciplinaratbildibas-likums_red-2023-04-19.html` | `8a769941-5b49-4831-b1af-53335bc3670f` | `6755ca13-5542-4683-be67-41d8c9aabea0` | 14 | 21 |
| `likumi_88966_kriminallikums_red-2026-11-05.html` | `cb6123c0-958e-4d8a-a179-be6fc064f03e` | `da06d9f8-65fc-4721-bc88-0f3299438b33` | 189 | 269 |
| `likumi_311981_mk-26_karavira-formas-terpi_red-2025-02-06.html` | `e85b5907-af8d-4290-b2ac-b3783fb22ac1` | `b7de4cb2-fcce-4121-bc90-60bad07c056d` | 45 | 16 |
| `mil_militara-dienesta-iekartas-reglaments.pdf` | `f31a465d-a4a6-4d2d-9758-cc0cf285ed4f` | `7c9efd57-f2e0-479b-9fc1-4f8530e98208` | 73 | 401 |
| `mil_apbalvosanas-reglaments.pdf` | `61bfba22-e363-4a73-8c84-db7868b9816d` | `0fc661e3-9d34-46b8-9218-4a7935c4dd75` | 27 | 127 |
| `mil_sardzes-reglaments.pdf` | `c21fad2c-a60c-42a8-80ab-1ad22e7b4862` | `d9560c33-55c5-400d-8cbf-abeaa70c75f7` | 60 | 254 |
| `mil_ierindas-noteikumi.pdf` | `c53fb360-ec7f-46a7-9981-5526e0fb146b` | `d3ea3f5b-2e84-4a9e-9d04-b866e0a1385e` | 121 | 260 |
| `mod_karavira-individualas-aizsardzibas-sistema_2008.pdf` | `e8a4b0bb-5d18-4032-8070-32accdfb0970` | `bffc67a4-67e9-429f-97d8-bdca830efb45` | 160 | 109 |

All ten versions have status `published`; together they hold 1,581 chunks. The knowledge service wrote its own audit event for each upload under `owner1`.

A first attempt at 12:56 UTC published nothing. The hosted provider answered HTTP 402, `billing_payment_failure`, until the owner settled the account.

The agent checked the result three ways. A learner login found the new documents with six Latvian test queries, and a seventh still found the TCCC decks. One rendered page of the Militārā dienesta likums (page 7, sections 13 and 14) is legible, apart from the stray number described under the defect below. The agent wrote the seven queries itself; nobody has reviewed them, and they are no acceptance set.

Three weaknesses remain. Regulation Nr. 26 yields 16 chunks from 45 pages, so most of its pages hold little text the index can use. The 2008 manual's text layer garbles some headings. Likumi.lv writes paragraph numbers such as 4¹ with a superscript; the agent has not checked how the index writes them.

The agent held two files back: the 2009 "Ieroču reglaments" (finding 2) and regulation Nr. 18-NOT (finding 1). Each waits for the owner's decision.

## Course

The draft course "Normatīvie akti" exists in `zsdemo` (id `2dc8252f-bede-4ab9-9ddb-f782266c9ac1`). On 2026-11-12 at 14:53 UTC the agent, on the owner's instruction, created it through core's API as `instructor1`, for the group "Demo group Alpha", with `safety_critical` false. It holds eight modules and no question. No learner sees it: only a content owner's approval publishes a course.

| Module | Syllabus topic | Linked document | Pages |
|---|---|---|---|
| 1 | 4.1 Militārā dienesta iekārtas reglaments | regulation Nr. 21-NOT | 73 |
| 2 | 4.2 Formas tērpi, atšķirības zīmes | Cabinet regulation Nr. 26 | 45 |
| 3 | 4.4 Militārā disciplīna | Militārās disciplināratbildības likums | 14 |
| 4 | 4.5 Karavīru apbalvošanas reglaments | regulation Nr. 34-NOT | 27 |
| 5 | 4.6 Militārā dienesta likums | Militārā dienesta likums | 51 |
| 6 | 4.7 Zemessardzes likums | Latvijas Republikas Zemessardzes likums | 32 |
| 7 | 4.8 Sardzes (apsardzes) reglaments | regulation Nr. 63-NOT | 60 |
| 8 | 4.9 Noziedzīgi nodarījumi militārajā dienestā | Krimināllikums, chapter XXV (extract) | 8 |

Two parts of the syllabus are missing from the course. Topic 4.3 has no module: its source (15) is absent, and the owner shelved the topic on 2026-11-13. The final test of topic 4.10 and a pass mark per test answer HTTP 501 in core until ticket #109 lands, so every module test keeps the stack-wide pass mark of 80% where the syllabus asks for 70%.

## The chapter XXV extract

Module 8 links an extract, not the whole law. On 2026-11-12 at 14:58 UTC the agent cut chapter XXV (sections 331 to 356) out of the audited Krimināllikums file, uploaded the extract as `owner1` with classification `public`, and at 14:59 UTC pointed module 8 at it as `instructor1`. The owner approved the step beforehand.

| Field | Value |
|---|---|
| File | `likumi_88966_kriminallikums_xxv-nodala_red-2026-11-05_izvilkums.html` |
| SHA-256 | `811765e03e6567d34b410a4775c3faa5a7c423bf6f649c15b097a71efddf3ca0` |
| Cut from | `likumi_88966_kriminallikums_red-2026-11-05.html`, characters 852722 to 888005, edition 05.11.2026 to 24.11.2026 |
| Document id | `57862942-5063-4fb2-b464-b2c04fdb140b` |
| Version id | `8d43173a-b112-4863-ac5b-586776ec3762` |
| Pages, chunks | 8, 9 |

The agent copied the chapter's markup unchanged and added a four-line header in Latvian that names the law, the edition, the source address, and the extract's purpose. The whole law stays in the index for search, so a search may return a section of chapter XXV twice. The extract shares the law's expiry: cut it again from the edition of 25.11.2026.

## A defect in the six HTML documents

Hidden counters from likumi.lv show in the rendered pages and in the indexed text. Likumi.lv marks each section with an element such as `<div class='panta-doc-npk' style='display:none;'>471</div>`. The knowledge service ignores the inline `display:none`, so a stray number ("471") stands on its own line after each section, in the page image and in the page text alike. The Militārā dienesta likums alone holds 125 of them. The five laws and the extract carry the defect; the PDF regulations are free of it. A reader may take such a number for part of the law, so the documents needed a fix in the service and a new upload before the course is published. Both are done; see the next section.

## Replacement of the six HTML documents

The six HTML documents in the index are new ones, free of the stray numbers. PR #158 made the knowledge service drop hidden elements; the owner had it merged on 2026-11-12 at 15:21 UTC, and the stack was rebuilt from `main` at `806e0af`. The service refuses an identical file as a new version of the same document, so, with the owner's approval, the agent replaced the documents:

1. 15:42 to 15:44 UTC: uploaded the same six files, unchanged and checked against their hashes, as new documents (`owner1`, classification `public`).
2. 15:44 UTC: pointed modules 2, 3, 5, 6, and 8 of the course at the new documents (`instructor1`).
3. 15:44 UTC: withdrew the six earlier versions (`owner1`). Their ids in the tables above now name withdrawn versions.

| File | New document id | New version id | Pages | Chunks |
|---|---|---|---|---|
| `likumi_63405_militara-dienesta-likums_red-2025-06-20.html` | `68085ff8-5c20-4896-bc10-9620ba4d7926` | `8a476c86-eb2c-4e36-aeee-11b2e04437b8` | 51 | 76 |
| `likumi_210634_zemessardzes-likums_red-2026-05-29.html` | `bd709c9d-9068-41e0-8966-fde2350f1467` | `2b938e6f-cc6c-4430-ab09-875273d26375` | 32 | 47 |
| `likumi_318749_militaras-disciplinaratbildibas-likums_red-2023-04-19.html` | `10104ba9-652c-42a3-9941-eae35757499b` | `02615789-879e-42ff-9a2b-0fdb8645a22e` | 14 | 21 |
| `likumi_88966_kriminallikums_red-2026-11-05.html` | `d1869fcc-92ae-443d-b032-df539a104e16` | `a35cc9b8-59bf-474e-8e40-e29cb1b6a426` | 188 | 267 |
| `likumi_311981_mk-26_karavira-formas-terpi_red-2025-02-06.html` | `8fb6c753-be19-43e9-83f9-e820a1e01338` | `dc269c40-ea69-43f6-9b50-bef0257cd616` | 45 | 16 |
| `likumi_88966_kriminallikums_xxv-nodala_red-2026-11-05_izvilkums.html` | `1701dc5c-e7c3-441b-9fb2-ebd8d088991d` | `0e75136e-f743-4cad-aa7e-e22627e7bab4` | 8 | 9 |

The agent then checked the result. The first 50 chunks of each new version and the text of pages 1 to 3 hold no number standing alone. Page 1 of the extract shows sections 331 to 334 without the counters. Four learner searches return no withdrawn version, and the TCCC query still finds its decks. The index holds 27 published documents and 6 withdrawn ones. The two largest laws have more than 50 chunks; the rest of theirs went unread.

## Changes of 2026-11-13

**Module 2 changed its source.** The syllabus asks topic 4.2 for the appearance requirements and the wearing order of the combat uniform. Cabinet regulation Nr. 26 describes the uniforms and holds neither; the ministry's regulation Nr. 18-NOT holds the wearing order (section II), and its annex 1 holds the appearance requirements. The owner accepted Nr. 18-NOT as the module's source although nobody has confirmed that it is still in force (finding 1).

| Step | Time (UTC) | Detail |
|---|---|---|
| Annex 1 fetched | 09:01 | [mil.lv](https://www.mil.lv/sites/mil/files/document/Prasibas_arejam_izskatam.pdf), "Prasības ārējam izskatam, valkājot formas tērpu", amended by Nr. 48-NOT of 19.12.2013; file `mil_18-not_1-pielikums_prasibas-arejam-izskatam.pdf`, 3 pages, SHA-256 `9fee2fba5b54742ea7c8bffb6af7918458ca24bccc7132fdd635bbfa70adfb20` |
| Regulation and annex joined | 09:01 | `mil_18-not_ar-1-pielikumu_apvienots.pdf`: the 16 pages of the audited regulation file (SHA-256 `74f94730...`) followed by the 3 pages of the annex, pages unchanged; SHA-256 `f4d0c39b13001e192bd20b7f1731fa31900354fc9dacc039018f6952ee17cd31` |
| Joined file uploaded | 09:01 | as `owner1`, classification `public`; document `1edfd594-9d5a-4912-b686-3f7ecb8f8769`, version `bf0239e7-fc02-4ba8-a89e-cb8aa5d304bc`, 19 pages, 75 chunks, published |
| Module 2 linked to it | 09:01 | as `instructor1`; before that it linked Cabinet regulation Nr. 26, which stays in the index for search |

The 14 drafts that module 2 held before the change cite Cabinet regulation Nr. 26, no longer the module's document. The content owner discards them or checks each against the new source.

**Other changes of the day, all on the owner's instruction:**

- Topic 4.3 is shelved; the course runs with eight modules.
- Every module test of the course passes at 70%, as the syllabus requires (set at 07:39 UTC as `instructor1`). The course has no final test yet: one needs approved questions.
- Each module carries the syllabus's learning outcomes, word for word (set at 07:55 UTC as `instructor1`). The drafting prompt reads them.
- Two reminders exist for the law editions that expire: 25.11.2026 (Krimināllikums) and 01.01.2027 (Militārā dienesta likums).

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
