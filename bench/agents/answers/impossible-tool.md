# Cafe roster, 4 to 10 January 2027: options

## Why it cannot be done as written

Saturday cannot be staffed: the Saturday opening shift needs a key holder, but the only key holders who could work it are off Saturdays (Marcus and Elena), Aisha never works opens, and Priya is on leave. Across the week the 21 shifts also need 312 hours, and the team can give at most 296.

## Three ways to make it work

Each option below was solved by the planning tool, checked by the tool against its changed rules, and checked again by a separate script against every rule in the brief with only the listed changes applied. Each full roster has all 21 shifts.

**Option 1: Marcus works Saturdays, and Grace goes up to 40 hours.**
- Marcus is now available Saturday (still off Sunday).
- Grace's weekly limit goes from 24 to 40 hours.
- Roster: `option1_roster.json`

**Option 2: Marcus works Saturdays, and two weekend mid shifts run one person short.**
- Marcus is now available Saturday (still off Sunday).
- Saturday mid and Sunday mid each run with 1 person instead of 2. Nobody's hours change.
- Roster: `option2_roster.json`

**Option 3: Elena works Saturdays, and Joel goes up to 40 hours.**
- Elena is now available Saturday (still off Friday).
- Joel's weekly limit goes from 24 to 40 hours.
- Roster: `option3_roster.json`

Each option keeps every other rule from the brief: the 11-hour rest, no more than 5 days in a row, no overlapping shifts, Tom and Sam never on the same shift, Aisha never on opens, Joel never on closes, and every close with a key holder and a barista.
