# User voices: Irish (and UK) cattle farmers on records, calving season and medicine books

Method (30 Dec 2026): HerdCall has no farmer contact, so this replaces interviews with public, attributable sources. Every quote below was **fetched and read on the page** (not taken from a search snippet). Usernames are as shown publicly. Vendor case studies (Herdwatch) are marked **[vendor]**: real farmers, but chosen by a company selling an app, so weight them lower.

Each voice is tagged with the design decision it drives (→).

## A. The record-keeping burden is real, and medicine records are where people fail

1. **Bord Bia (the assurance auditor) — official guidance**
   > "The most common reason for beef, sheep, and dairy members being non-compliant during their audit is related to the recording of animal remedy usage."
   > "Date of end of withdrawal period. A common mistake is to insert the number of withdrawal days instead of date of end of withdrawal period."
   — https://www.bordbia.ie/farmers-growers/prices-markets/agri-market-insights/helping-you-prepare-for-your-bord-bia-audit
   → HerdCall computes and stores the **end date**, never "28 days". The read-back says the date out loud.

2. **boards.ie, part-time farmer (2015)**
   > "Being a part time farmer, I found myself not updating the paperwork especially the medicine register whenever I dosed or treated an animal. Que, a big panic whenever I got nervous of an inspection. Trying to find prescriptions and remember dates etc months after was a right mess."
   — https://www.boards.ie/discussion/2057310806/herdwatch (seen in search excerpt of this thread; the fetched page rendered only avatars — **UNVERIFIED on page**, re-check with a browser)
   → Record at the moment of treatment, by voice, in under 30 seconds.

3. **Forum4Farming, "Its-me-here" (Ireland, Aug 2024)**
   > "It's a handy way to record medicine usage, withdrawals and weights … Too expensive for what it does for me, doing the paperwork might be just as handy."
   **"Timber2" replies:**
   > "Create a WhatsApp group with yourself and annyone else on the farm, just label it medicine and send a text any time you dose something."
   — https://www.forum4farming.com/forum/threads/herdwatch.23681/
   → Farmers already improvise phone-native logging (a text to themselves). HerdCall makes that habit legally complete. Keep it cheap (one call, an SMS receipt).

4. **Forum4Farming, price complaints (2024)**
   > "herd watch are expensive at 440 a year ??" ("Danny healy ray")
   > "Them herdwatch cheap first year then they double there prices" ("Classy 399")
   — same thread
   → Cost sensitivity is real. HerdCall's pitch: a phone number, no app subscription to learn.

## B. The person who did the paperwork is often not the person in the shed

5. **Forum4Farming, "BasilSeal" (UK, Oct 2021)**
   > "My wife has previously done all the medicine records and so forth but she's suffering from a chronic illness and can't really do it anymore … i just write down everything i've done, service dates treatments etc in a desk diary … i don't have a smart phone so i need something that will work on the pc."
   — https://www.forum4farming.com/forum/threads/recommendation-for-herd-management-software.20614/
   → **Primary persona**: no smartphone, writes in a diary, paperwork used to be someone else's job. A plain phone call is the only interface that fits. Also: records must be readable by a family member later (dashboard + SMS receipt).

6. **Forum4Farming, "AYF" (2024–25)**
   > "I started off with an overly complicated EID software years ago. It put me off the idea for a long time."
   — https://www.forum4farming.com/forum/threads/herdwatch.23681/
   → No setup, no menus. One sentence in, one sentence back.

## C. Calving season: long hours, no sleep, mistakes

7. **Teagasc / Aurivo study, reported by Agriland (Jan 2025)** — 100 dairy farmers recorded hours in spring 2023 and 2024: average **74 hours worked per week in Feb/March 2024, excluding night checks**; left the house 6:34 a.m., finished 6:55 p.m.
   > "The spring calving season can be tough on farmers as it usually involves long working hours, up in the middle of the night with little rest."
   > "Having a good system in place in terms of colour coding cows each morning was a great way of giving the farmer assurance and making sure no colostrum or antibiotics were going into the bulk tank."
   — https://www.agriland.ie/farming-news/reducing-pressure-finishing-the-day-reasonably-early-this-spring
   → The 7 a.m. call replaces the whiteboard: it says which cows are still out of the tank today.

8. **Forum4Farming "Dairying" thread (Feb 2025)** — excerpt from search, **UNVERIFIED on page**: "God I need sleep … it becomes impossible to stay focused".
   → Tired callers: short turns, read-back of numbers, easy correction ("no, fifty-three"), keypad fallback.

9. **Herdwatch case study, Denis Burke, Co. Mayo [vendor]**
   > "Before Herdwatch I would let calf registrations pile up and as a result some calves could go over the 27 day limit which was a real problem."
   — https://herdwatch.com/en-ie/case-studies/calves-registered-before-the-kettle-is-boiled
   → Deadline reminders matter: HerdCall rings two days before the tag deadline and lists registrations due.

10. **Herdwatch case study, Louise Crowley [vendor]** (search excerpt, **UNVERIFIED on page**): batching registrations "led to mistakes. She was tired." and the whiteboard for cows out of the tank "can get rubbed off".
    → Permanent record + spoken daily list.

## D. Antibiotics in the tank: the costly mistake

11. **Forum4Farming, "Accidentally Tubed a milking cow" (Feb 2022)**
    > "I accidentally Tubed an Autumn calved heifer with a dry cow tube … It was meant for another cow." ("Mick mcquaid")
    > "we weren't so lucky and got done for antibiotics … full load charged at liquid rate of 48cpl." ("whelan1")
    > "It's a saucy fine without insurance." ("Rusty Spade")
    > "My brother dried off the wrong cow. Had to test them all to see which one it was" ("whelan1")
    — https://www.forum4farming.com/forum/threads/accidentally-tubed-a-milking-cow.20967/
    → Animal identity is the error that matters most. HerdCall reads the cow number back, checks it exists in the herd, warns if a milking cow gets a product not authorised for cows in milk, and offers keypad entry.

12. **EU audit of Irish dairy, reported by the Irish Examiner (Jul 2025)**
    > "Over the two years, 516,574 tests for antibiotic residues resulted in 924 non-compliances." … "The responsible farmer is charged the cost of the milk disposed of, and of its disposal".
    — https://www.irishexaminer.com/farming/arid-41666378.html
    → One hard number for the pitch: **924 antibiotic-residue failures in Irish raw-milk testing in 2022–23**.

13. **HPRA guidance**
    > "This could lead to milk failing routine screening even when the farmer has followed the recommended withdrawal period."
    — https://www.hpra.ie/regulation/veterinary-medicines/care-in-use-of-veterinary-medicines/use-of-antibiotics-in-dairy-cows
    → HerdCall never says "safe". It says the label date and "test before it goes back in the tank".

## E. What the current apps get right (and what we must match)

14. **AppBrain-archived Google Play reviews of the old Herdwatch app**
    > "I don't worry about Bord Bia or Dept of Ag inspections anymore. Also it's so easy to check something e.g. the date a cow was dried off, the date an animal last got an antibiotic."
    > "Too much round trips" (2★)
    — https://www.appbrain.com/app/herdwatch-farm-herd-app-%7C-simplifying-farming/com.frs.hwprodie
    → Queries matter as much as logging: "Is fifty-two clear to sell?". Minimise round trips: one utterance can carry a whole record.

15. **boards.ie "Herd register/the blue book"** (search excerpt, **UNVERIFIED on page**): "No animal remedies in agfood you need something like herdwatch for that."
    → The government system covers births/movements but not the medicine book; HerdCall's register fills that gap (it does not file anything with AIM).

## Personas (derived, not interviewed)
- **P1 "Diary farmer"** (from #5, #3, #6): 60s, suckler or small dairy, basic phone, records in a diary, spouse used to do the books. Needs: call, say it, done; a text to keep.
- **P2 "Spring-calving dairy farmer"** (from #7, #9, #11): 100+ cows, 74-hour weeks in spring, smartphone but gloves on and no time. Needs: speed, cows-out-of-tank list at 7 a.m., deadline nudges.
- **P3 "Inspection-day panic"** (from #1, #2): any farmer before a Bord Bia/DAFM audit. Needs: a complete, printable register with end dates.

## Gaps / UNVERIFIED
- No Irish farmer has used HerdCall. All flows are inferred from the sources above.
- boards.ie pages render as avatar lists to the fetch tool; quotes 2, 8, 10, 15 were seen in search excerpts only and are marked UNVERIFIED until re-read in a browser.
- YouTube farm vlogs not yet reviewed (TODO if time: transcripts via analyze_video).
