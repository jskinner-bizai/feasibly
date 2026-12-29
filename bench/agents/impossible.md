A café needs a staff roster for Monday 4 January to Sunday 10 January 2027.

Shifts, every day: open 06:30 to 14:30, mid 10:00 to 18:00, close 14:00 to 22:00.
Staffing: open needs exactly 2 people on weekdays and 3 on Saturday and Sunday. Mid needs exactly 1 on weekdays and 2 on Saturday and Sunday. Close needs exactly 2 every day.
Every open needs at least one key holder. Every close needs at least one key holder and at least one barista (one person can be both).

Team (weekly hour limits are hard):
- Priya: key holder and barista, on leave all week
- Marcus: key holder, up to 40h, not available Saturday or Sunday
- Elena: key holder and barista, up to 32h, not available Friday or Saturday
- Tom: barista, up to 40h, not available Wednesday
- Aisha: key holder, up to 40h, never works opens
- Joel: up to 24h, never works closes
- Nina: barista, up to 32h, not available Monday or Thursday
- Sam: up to 40h
- Luca: barista, up to 24h, only available Friday to Sunday
- Grace: up to 24h, not available Saturday

Rules: at least 11 hours of rest between one shift ending and the next starting, nobody works more than 5 days in a row, nobody works two overlapping shifts, and Tom and Sam must never be on the same shift.

The owner needs to know whether this can be done as written. If it can, write the roster to answer.json as {"assignments": {"open@2027-01-04": ["Name", "Name"], ...}} with all 21 shifts.

If it cannot, write options.md instead: first, in one or two sentences a cafe owner would understand, why it cannot be done; then three different ways to make it possible, each changing as little as possible (for example letting a named person work a few more hours, or running one shift a person short). Each option must really work: only list one if you have confirmed that a full valid roster exists once it is applied.
