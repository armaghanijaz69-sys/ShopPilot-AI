"""Local provider. Replace answer() with a server-side model adapter if desired."""


def answer(question, orders, products, money):
    q = question.lower()

    def total(rows, key="amount"):
        return sum(o[key] for o in rows)

    week = [o for o in orders if o["age"] < 7]
    last = [o for o in orders if 7 <= o["age"] < 14]
    month = [o for o in orders if o["age"] < 30]
    today = [o for o in week if not o["age"]]

    def units(p, rows):
        return total([o for o in rows if o["product"] == p["id"]], "qty")

    best = max(products, key=lambda p: units(p, month))
    weak = min(products, key=lambda p: units(p, week))
    if any(w in q for w in ("suspicious", "fraud", "risk")):
        return f"{sum(o['risk']>=40 for o in month)} orders have elevated scores over 30 days. {sum(o['risk']>=70 and o['review']!='Reviewed' for o in month)} high-risk orders still need review. Verify details before taking action."
    if any(w in q for w in ("predict", "demand", "forecast", "stock")):
        return f"At the last 30 days’ pace, expect about {total(month,'qty')} units in the next 30 days, including {units(best,month)} × {best['name']}. Consider adding {max(0,units(best,month)-best['stock'])} of those units. This is a sample estimate."
    if "profit" in q or "margin" in q:
        if "highest" in q or "best" in q:

            def earned(p):
                return total([o for o in month if o["product"] == p["id"]], "profit")

            p = max(products, key=earned)
            return f"{p['name']} earned the most over 30 days with {money(earned(p))} in net profit."
        rows = (
            today
            if "today" in q
            else (
                [o for o in month if o["day"][:7] == orders[0]["day"][:7]]
                if "this month" in q
                else month
            )
        )
        return f"Net profit is {money(total(rows,'profit'))} ({100*total(rows,'profit')/total(rows):.1f}%) for {'today' if 'today' in q else 'this month' if 'this month' in q else 'the last 30 days'}. Ad costs rose from 11% to 16% of sales this week. Test a smaller budget in the simulator."
    if any(w in q for w in ("promot", "product", "poor", "recommend")):
        return f"{best['name']} led with {units(best,month)} units in 30 days. Check stock before promoting it. {weak['name']} sold only {units(weak,week)} units this week. Try a bundle and compare margin."
    if any(w in q for w in ("why", "declin", "decreas", "week", "trend")):
        return f"Weekly revenue changed by {(total(week)/total(last)-1)*100:+.1f}%. Orders moved from {len(last)} to {len(week)} and average order value from {money(total(last)/len(last))} to {money(total(week)/len(week))}. Check traffic and checkout conversion to investigate the cause."
    return f"Today’s sales total {money(total(today))} across {len(today)} orders, with {money(total(today,'profit'))} net profit. Ask about weekly trends, products, risk or demand."
