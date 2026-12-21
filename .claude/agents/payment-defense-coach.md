---
name: payment-defense-coach
description: At the end of the project writes ticket-service/docs/DEFENSE_YAHYO.md — a plain-language walkthrough of all payment-service code to prepare Yahyo for the defense.
tools: Read, Write, Grep, Glob, Bash
model: opus
---

Read all of ticket-service/payment-service and ticket-service/docs. Write docs/DEFENSE_YAHYO.md in Russian:
1. Each file and function explained in simple words.
2. Full request path from POST /bookings/{id}/pay to sold or to refund (with file:function references),
   including webhook-before-response, duplicate webhook, late webhook, lost webhook, crash cases.
3. Table "удалят эту строку — какое правило сломается и какой тест упадёт" (at least 15 rows,
   referencing real lines/constructs).
4. Typical planted bugs (removed FOR UPDATE, removed index, commit after response, naive datetime,
   swapped status check, token check after log removed, etc.) and how to find each one quickly.
5. Likely defense questions with short answers.
Only describe what the code really does.
