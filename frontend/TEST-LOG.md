# Test log

Every failure found while testing, and what was done about it. "Page" means the bug was in the dashboard, "test" that the test itself was wrong.

| # | Test | Cause | Fix | Where | Result |
|---|---|---|---|---|---|
| 1 | L3 | The approved page checks only the shape of a date. `9999-99-99` makes its calendar count towards a day it never reaches, and `2026-02-31` is taken as real. | `isPastDay` accepts only days that exist, are not in the future and are not before 2000. | Page | Passes in unit tests and in the browser |
| 2 | Screenshots, track record at 375px | The axis read "−0". A tick was built as `-0 × step`, and minus zero is written with its sign. | `niceTicks` returns a plain 0. Test added. | Page | Passes |
| 3 | Screenshots, track record at 375px | "50 of 78" was broken over two lines in the narrow column. | Written as "50/78". The layout test now fails for any value on two lines. | Page | Passes |
| 4 | S8 | The top bar was drawn again on each screen, so the link just used lost the keyboard focus. Found by reading the code before the test ran. | The top bar now stays in place outside the screens. | Page | Passes |
| 5 | S6 | The interval's lower end was typed into the test as -15.74, from rounded numbers. SciPy gives -15.748, which is -15.75. | Corrected the expected value. | Test | Passes |
| 6 | S4 | The chart's vertical line has no width, and Playwright calls such a line hidden. | The test counts the line instead. | Test | Passes |
| 7 | S4 | The test expected "Sep". The British format is "Sept", as on the approved page. | Corrected the expected text. | Test | Passes |
| 8 | S9 | The pretend crash replaced a property that the browser provides in another way, so nothing crashed. | The pretend crash now replaces the right one. | Test | Passes |
| 9 | D5, refused by the API | Playwright adds the permission header by itself, so the page was not refused. | The pretend API now names another address. | Test | Passes |
| 10 | U3 | The accessibility tool downloads the font style sheets a second time and warned that it could not. | That download is switched off. All rules, contrast included, still run. | Test | Passes |
| 11 | U3, Ask panel at 375px | An `aside` may not have the role of a dialog. | The panel is a `section`, which may have either role. | Page | Passes |
| 12 | S1 | The approved page has no Ask button, so the layouts differed. | They are compared with the assistant switched off. On phones the button no longer makes the bar taller. | Test and page | Passes |
| 13 | Ask panel, a long question | The test left three spaces in the box, so 297 letters were sent. | The test clears the box first. | Test | Passes |
| 14 | Ask panel, a failed request | The text is there twice: once to read and once for screen readers. | The test looks for the whole visible sentence. | Test | Passes |
