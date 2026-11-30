---
tags: [lesson]
updated: 2026-11-30
---
# Ask what is already built before changing it

**What happened:** 23 Oct: a polarity fix was applied to the power and the driver board, but Egor had already etched
and soldered the driver and controller boards; the driver edit had to be reverted (commit `f92f21a`). 9 Nov: Claude
did not know the tolerance coupons were printed ("i did told you tho"); status and vault were stale (`41cc6f0`).

**Rule:** before changing a part or board, check whether it exists in real life: `docs/print_log.md` for printed parts,
`.claude/rules/pcb.md` for boards (as-built, add-ons and wires only). If a fix touches something built, say so and
offer a work-around that leaves it as it is.

Related: [[Egor changes parts often - confirm before investing]], [[Route PCB traces only at 0, 45 and 90 degrees]], [[Electronics]]
