---
tags: [component]
source: components.csv
updated: 2026-11-06
---
# P20-15 electromagnet

**Replaced 2 Dec 2026** by Egor's NK25/11 12 V (5 kg rated): this 5 V one was too weak. The 12 V one runs from the
battery through stop block 2 and the same MOSFET; the firmware scales the hold PWM to 12 V average (`magv`).
The CAD hub is still for this one until the new size is measured.

Holding electromagnet d20 x 15, 5 V, ~25 N; the checker is 7 g with an M8 washer inside.
Switched by the [[100N03A magnet MOSFET]]; firmware: full power 150 ms to pull across the gap, then 40 % hold; off after 30 s.
Release problem: [[Magnet release]]. Screwed on an M3 set-screw stud in a Ruthex insert ([[Check that a human can assemble it]]).
The [[Stop button]]'s second contact cuts its 5 V. Related: [[Mechanics]], [[Electronics]].
