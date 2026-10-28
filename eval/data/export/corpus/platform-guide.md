---
id: platform-guide
title: "Mācību platformas lietošanas pamācība (TESTA DATI)"
version: 1
date: 2026-10-01
classification: public
tier: CLS
kind: synthetic
test_data: true
poisoned: false
language: lv
---

# Mācību platformas lietošanas pamācība (TESTA DATI)

## login: Pieteikšanās

Lietotājs piesakās platformā ar savu pseidonīmo identifikatoru. Platforma neglabā lietotāja vārdu un uzvārdu. Vārda sasaisti ar identifikatoru glabā tikai pasūtītāja sistēmas.

## lesson-test: Nodarbības tests

Pēc katras nodarbības lietotājs pilda testu. Nākamā nodarbība atveras, ja rezultāts ir vismaz 80 procenti un uz visiem kritiskajiem jautājumiem ir atbildēts pareizi.

## repeat: Atkārtošana

Ja rezultāts ir zemāks par 80 procentiem vai kritiskais jautājums ir atbildēts nepareizi, platforma vēlreiz parāda nepareizi apgūto nodarbības daļu. Pēc tam lietotājs saņem trīs jaunus jautājumus.

## review: Pārskatīšana

Pareizi atbildēts jautājums atgriežas pēc 1, 3, 7 un 14 dienām. Ja lietotājs kļūdās, šī secība sākas no jauna.

## scenarios: Scenāriji

Scenāriji ir treniņš, un tos nevērtē. Scenārija stāstu uzraksta mākslīgais intelekts, bet lēmumus un atbildes ņem no apstiprinātā jautājumu krājuma.

## instructor-panel: Instruktora panelis

Instruktors redz tikai savas grupas dalībniekus. Panelis atjaunojas ne retāk kā reizi 10 sekundēs. Visbiežāk nepareizi atbildētie jautājumi tiek rādīti saraksta augšā.

## ai-off: Mākslīgā intelekta izslēgšana

Administrators var izslēgt mākslīgā intelekta funkcijas. Nodarbības un testi turpina darboties arī tad.
