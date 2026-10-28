---
id: doc-policy
title: "Dokumentu pārvaldības politika (TESTA DATI)"
version: 1
date: 2026-10-02
classification: public
tier: CLS
kind: synthetic
test_data: true
poisoned: false
language: lv
---

# Dokumentu pārvaldības politika (TESTA DATI)

## classification: Klasifikācija

Katram dokumentam ir klasifikācija: publisks, iekšējs vai ierobežots. Lietotājs redz dokumentu tikai tad, ja viņa pielaide nav zemāka par dokumenta klasifikāciju.

## versions: Versijas

Katrs augšupielādētais dokuments saņem jaunu versiju. Meklēšanā piedalās tikai apstiprinātas un aktuālas versijas.

## approval: Apstiprināšana

Versiju apstiprina satura atbildīgā persona. Drošības ziņā kritiskos kursos saturu apstiprina arī medicīnas recenzents.

## revocation: Atsaukšana

Atsauktā versija uzreiz pazūd no meklēšanas. Ja uz jautājumu atbildēt varēja tikai atsauktā versija, asistents vairs neatbild, bet paziņo, ka apstiprināta avota nav.

## citations: Atbildes ar atsaucēm

Katra asistenta atbilde norāda dokumentu un versiju. Ja atbildi neatbalsta pietiekami avoti, asistents atsakās atbildēt.

## ai-role: Mākslīgā intelekta loma

Mākslīgais intelekts neapstiprina, nepublicē un nemaina saturu. Tas sagatavo tikai melnrakstus, ko izskata cilvēks.
