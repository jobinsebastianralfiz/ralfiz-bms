"""Plain-language "In simple words" text for the sample practice projects, by slug.

Shown at the top of the intern's practice page. A package can bring its own in
a README section "## In simple words"; HR can edit it on the project page.
"""

START = """
**Start here**

1. Open `{module}` in your repo. Each function ends with `raise NotImplementedError("TODO")`.
2. Take function 1. Delete that line and write the code that does what it says.
3. Run `PYTHONPATH=. pytest -v tests`. Its tests turn from FAILED to PASSED when it is right.
4. Commit, then go to the next function. When most tests pass, push and press **Check my latest push**.
"""

SIMPLE = {
    'gst-invoice-engine': """
**What is this?** The calculation part of a shop's billing software, like the one at a supermarket counter. No screens, no database: just small Python functions that work out the bill correctly, the way the GST rules say.

**What you write**

1. `to_money`: round money to paise. `"10.005"` → `10.01`.
2. `line_total`: the price of one line on the bill after discount. 3 items × ₹100 with 10% off → `270.00`.
3. `calculate_gst`: the tax on an amount. ₹1000 at 18%: same state → CGST ₹90 + SGST ₹90; other state → IGST ₹180.
4. `build_invoice`: the whole bill. Every line with its tax, the totals, and the grand total rounded to the nearest rupee.
5. `financial_year`: which financial year (April to March) a date is in. 9 Dec 2026 → `"2026-27"`.
6. `next_invoice_number`: the next bill number. After `RT/2026-27/0001` comes `RT/2026-27/0002`.
""",
    'expense-tracker-sqlite': """
**What is this?** A small money diary, like the expense page in an accounts app. It saves what you spent in a SQLite database file and gives you lists, monthly totals and a CSV file you can open in Excel.

**What you write** (methods of the `ExpenseTracker` class)

1. `add_expense`: save one expense. ₹250, food, 2026-12-05 → saved, returns its id. Refuse a zero amount, an unknown category or a future date.
2. `list_expenses`: show expenses, newest first. Can filter by month (`"2026-12"`) or category.
3. `delete_expense`: remove one by its id. Tells you whether it existed.
4. `monthly_summary`: how much went on each category in a month. `{"rent": 8000, "food": 2400}`, biggest first.
5. `month_total`: everything spent in a month added up.
6. `export_csv`: write the expenses to a `.csv` file and say how many rows it wrote.
""",
    'inventory-manager-oop': """
**What is this?** The stock register of a shop, for example an optical shop. It knows every product, how many are in stock, every item that came in or went out, and which products are running low. You build it with Python classes.

**What you write**

1. `Product` checks (`__post_init__`): clean up the product code (`" fr-01 "` → `"FR-01"`) and refuse negative prices or stock.
2. `needs_reorder`: is stock at or below the reorder level? 3 left, reorder at 5 → yes.
3. `add_product`: add a new product to the shop. The same code twice is an error.
4. `get`: find a product by its code.
5. `stock_in`: stock arrived. 20 frames came in → stock goes up by 20 and the movement is recorded.
6. `stock_out`: stock sold. Selling more than you have is an error and nothing changes.
7. `low_stock`: the list of products that need reordering.
8. `stock_value`: what all the stock is worth. Price × quantity, added up.
9. `movements`: the in/out history, oldest first.
10. `save` and `load`: store everything in a JSON file and read it back later.
""",
    'attendance-report-hrms': """
**What is this?** An office fingerprint machine gives a file listing who punched in and out, and when. You turn that raw file into the monthly attendance report HR uses for salary: hours worked, late days, half days and missed punches.

**What you write**

1. `parse_punches`: read the CSV text into a clean list. Remove extra spaces, skip blank lines.
2. `worked_hours`: hours between punch in and punch out. 09:00 to 17:30 → `8.5`. No punch out → nothing.
3. `is_late`: did they come in late? Office starts 09:30 with 10 minutes' grace, so 09:41 or later is late.
4. `monthly_report`: one line per employee for the month: days present, full days, half days, missed punches, late days, total and average hours.
""",
    'slot-booking-api-fastapi': """
**What is this?** The server behind an appointment booking app for a clinic or salon. A phone app or website would call it to see free time slots and book one. You build it with FastAPI and test it in the browser at `/docs`.

**What you write** (each one is a web address the app calls)

1. `POST /services`: add a service, e.g. "Haircut, 30 minutes, ₹300".
2. `POST /slots`: add a time slot for a service, e.g. 10:00 to 10:30. Refuse it if it clashes with another slot.
3. `GET /slots`: list slots, earliest first, optionally only the free ones.
4. `POST /bookings`: a customer books a slot. The slot is now taken, so nobody else can book it.
5. `DELETE /bookings/{id}`: cancel a booking and free the slot again.

Each one must answer with the right status code when something is wrong: 404 not found, 409 clash or already booked, 422 bad input.
""",
}


def for_project(slug, module):
    text = SIMPLE.get(slug)
    return (text.strip() + '\n\n' + START.format(module=module).strip()) if text else ''
