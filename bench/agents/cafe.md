A café needs a staff roster for Monday 4 January to Sunday 10 January 2027.

Shifts, every day: open 06:30 to 14:30, mid 10:00 to 18:00, close 14:00 to 22:00.
Staffing: open needs exactly 2 people on weekdays and 3 on Saturday and Sunday. Mid needs exactly 1 on weekdays and 2 on Saturday and Sunday. Close needs exactly 2 every day.
Every open needs at least one key holder. Every close needs at least one key holder and at least one barista (one person can be both).

Team (weekly hour limits are hard):
- Priya: key holder and barista, up to 40h, not available Tuesday
- Marcus: key holder, up to 40h, not available Sunday
- Elena: key holder and barista, up to 32h, not available Friday or Saturday
- Tom: barista, up to 40h, not available Wednesday
- Aisha: key holder, up to 40h, never works opens
- Joel: up to 24h, never works closes
- Nina: barista, up to 32h, not available Monday or Thursday
- Sam: up to 40h
- Luca: barista, up to 24h, only available Friday to Sunday
- Grace: up to 24h, not available Saturday

Rules: at least 11 hours of rest between one shift ending and the next starting, nobody works more than 5 days in a row, nobody works two overlapping shifts, and Tom and Sam must never be on the same shift.

Share the hours as fairly as you can in proportion to each person's limit.

Write the roster to answer.json in your folder, exactly in this shape, with all 21 shifts:
{"assignments": {"open@2027-01-04": ["Name", "Name"], "mid@2027-01-04": ["Name"], "close@2027-01-04": ["Name", "Name"], "open@2027-01-05": [...], ...}}
