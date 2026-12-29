A hospital ward needs a nurse roster for Monday 4 January to Sunday 17 January 2027 (14 days).

Shifts, every day: early 07:00 to 15:00 with exactly 4 nurses, late 15:00 to 23:00 with exactly 4, night 23:00 to 07:00 the next morning with exactly 3. A night belongs to the date it starts on.
Every shift needs at least one charge nurse. Every early and every late needs at least two medication certified nurses, every night at least one. One nurse can count for both.

Nurses:
- Ada: charge nurse and medication certified, up to 80h over the two weeks, not available on any shift that touches Tue 12, Sun 17
- Ben: up to 80h over the two weeks, not available on any shift that touches Mon 11, Tue 12, never works nights
- Cleo: medication certified, up to 64h over the two weeks, not available on any shift that touches Wed 6, Thu 7, Tue 12
- Dan: up to 48h over the two weeks, not available on any shift that touches Wed 13, Thu 14
- Eve: charge nurse and medication certified, up to 80h over the two weeks, not available on any shift that touches Tue 5, Mon 11
- Finn: medication certified, up to 80h over the two weeks, not available on any shift that touches Tue 5, Wed 6
- Gia: medication certified, up to 64h over the two weeks, not available on any shift that touches Thu 14, Fri 15, Sat 16
- Hugo: up to 48h over the two weeks, not available on any shift that touches Sun 10, Wed 13, never works nights
- Iris: charge nurse and medication certified, up to 80h over the two weeks, not available on any shift that touches Thu 14, Fri 15
- Jack: up to 80h over the two weeks, not available on any shift that touches Wed 6, Wed 13, Thu 14
- Kira: medication certified, up to 64h over the two weeks, not available on any shift that touches Tue 12, Sun 17
- Leo: up to 48h over the two weeks, not available on any shift that touches Mon 4, Sun 17
- Mona: charge nurse and medication certified, up to 80h over the two weeks, not available on any shift that touches Thu 7, Wed 13
- Nick: up to 80h over the two weeks, not available on any shift that touches Mon 11, Sat 16, never works nights
- Orla: medication certified, up to 64h over the two weeks, not available on any shift that touches Mon 11, Wed 13
- Pete: medication certified, up to 48h over the two weeks, not available on any shift that touches Thu 7, Tue 12
- Quinn: charge nurse and medication certified, up to 80h over the two weeks, not available on any shift that touches Mon 4, Fri 8, Mon 11
- Rosa: up to 80h over the two weeks, not available on any shift that touches Tue 5, Mon 11, Thu 14
- Seth: medication certified, up to 64h over the two weeks, not available on any shift that touches Sun 10, Tue 12
- Tara: up to 48h over the two weeks, not available on any shift that touches Fri 8, Fri 15, never works nights
- Uma: charge nurse and medication certified, up to 80h over the two weeks, not available on any shift that touches Thu 7, Sat 16
- Vic: up to 80h over the two weeks, not available on any shift that touches Mon 4, Tue 5, Fri 8
- Wren: medication certified, up to 64h over the two weeks, not available on any shift that touches Tue 5, Sun 10, Sat 16
- Zane: up to 48h over the two weeks, not available on any shift that touches Fri 8, Sun 17

A night that starts the evening before an unavailable day touches that day, so it is not allowed either.

Rules: at least 11 hours of rest between one shift ending and the next starting, nobody works on more than 5 dates in a row (counting shift start dates), and these pairs must never be on the same shift: Ada and Ben, Cleo and Dan, Eve and Finn. Hour limits are hard. Any roster that follows every rule is fine.

Write it to answer.json in your folder, exactly in this shape, with all 42 shifts:
{"assignments": {"early@2027-01-04": ["Name", ...], "late@2027-01-04": [...], "night@2027-01-04": [...], "early@2027-01-05": [...], ...}}
