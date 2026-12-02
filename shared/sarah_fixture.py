"""Sarah's fixed history. Run `python sarah_fixture.py` to print expected results."""
from decimal import Decimal, ROUND_HALF_UP
try:
    from .config import (SARAH_USER_ID, SHIPPING_OPTIONS, TAX_RATES, CATEGORIES, RETURN_POLICIES,
                         category_of, product_of_variant, local_dt, event_id)
except ImportError:
    from config import (SARAH_USER_ID, SHIPPING_OPTIONS, TAX_RATES, CATEGORIES, RETURN_POLICIES,
                        category_of, product_of_variant, local_dt, event_id)

D = Decimal
def money(x): return D(x).quantize(D("0.01"), rounding=ROUND_HALF_UP)

SARAH = dict(user_id=SARAH_USER_ID, email="sarah.johnson@example.com",
             first_name="Sarah", last_name="Johnson", timezone="America/Chicago",
             created_days_ago=400)

ADDRESS = dict(address_id=1, user_id=1, address_type="shipping", line1="1420 W Wrightwood Ave",
               city="Chicago", state="IL", postal_code="60614", country="US", is_default=True)

PAYMENT_METHODS = [
    dict(payment_method_id=1, user_id=1, method_type="credit_card", provider="stripe",
         provider_token="pm_test_sarah_visa", brand="visa", last4="4242", exp_month=8, exp_year=2028),
    dict(payment_method_id=2, user_id=1, method_type="bank_account", provider="stripe",
         provider_token="ba_test_sarah_checking", brand="Chase", last4="6789", exp_month=None, exp_year=None),
]

# leaf = leaf category_id; variants: k -> (options, price, quantity_available)
FIXTURE_PRODUCTS = {
    101: dict(leaf=11, name="AeroSound Pro Wireless ANC Headphones", brand="AeroSound",
              attributes=dict(battery_life_hours=32, connectivity=["Bluetooth 5.3", "3.5mm aux"],
                              weight_g=254, noise_cancelling=True),
              variants={1: (dict(color="midnight black", color_family="black"), "199.99", 3),
                        2: (dict(color="silver", color_family="grey"), "199.99", 12)}),
    115: dict(leaf=13, name="PulseBuds Mini Earbuds", brand="Pulse",
              attributes=dict(battery_life_hours=8, connectivity=["Bluetooth 5.2"], weight_g=46),
              variants={1: (dict(color="white", color_family="white"), "79.99", 40)}),
    601: dict(leaf=21, name="Linen Summer Midi Dress", brand="Coastline",
              attributes=dict(material="100% linen", fit="relaxed",
                              care_instructions=["Machine wash cold", "Line dry"]),
              variants={k: (dict(color=c, color_family=f, size=s), "79.00", st)
                        for k, (c, f, s, st) in enumerate(
                            [(c, f, s, st)
                             for (c, f) in [("aqua blue", "blue"), ("white", "white"), ("coral", "orange")]
                             for (s, st) in [("XS", 6), ("S", 2), ("M", 4), ("L", 0), ("XL", 9)]], start=1)}),
    640: dict(leaf=25, name="Canvas Weekend Tote", brand="Coastline",
              attributes=dict(material="cotton canvas", care_instructions=["Spot clean"]),
              variants={1: (dict(color="natural", color_family="beige"), "45.00", 25)}),
    712: dict(leaf=22, name="Cotton Crew T-Shirt", brand="Basics Co",
              attributes=dict(material="100% cotton", fit="regular"),
              variants={k: (dict(color=c, color_family=f, size=s), "24.00", 30)
                        for k, (c, f, s) in enumerate(
                            [(c, f, s) for (c, f) in [("navy", "blue"), ("white", "white")]
                             for s in ["S", "M", "L", "XL"]], start=1)}),
    2501: dict(leaf=31, name="Ripple Glaze Ceramic Vase", brand="Hearth & Kiln",
               attributes=dict(material="ceramic", ceramic_type="stoneware",
                               dimensions=dict(height=30, width=14, depth=14, unit="cm"),
                               weight=dict(value=1.6, unit="kg"),
                               care_instructions=["Hand wash only"],
                               visualization_model="models/vase_2501.glb"),
               variants={1: (dict(color="sage green", color_family="green"), "64.50", 4),
                         2: (dict(color="sand", color_family="beige"), "64.50", 15)}),
    2610: dict(leaf=32, name="Linen Throw Pillow", brand="Hearth & Kiln",
               attributes=dict(material="linen", dimensions=dict(height=45, width=45, depth=12, unit="cm")),
               variants={1: (dict(color="oat", color_family="beige"), "34.00", 50)}),
    2615: dict(leaf=33, name="Cedar Scented Candle", brand="Hearth & Kiln",
               attributes=dict(material="soy wax", burn_time_hours=45),
               variants={1: (dict(color="amber", color_family="orange"), "22.00", 60)}),
    3550: dict(leaf=41, name="Slim Phone Case", brand="Shieldly",
               attributes=dict(material="polycarbonate", compatible_with=["Pixel 9"]),
               variants={1: (dict(color="clear", color_family="white"), "25.00", 80)}),
    4020: dict(leaf=51, name="Pour-Over Coffee Set", brand="Brewline",
               attributes=dict(material="borosilicate glass", capacity_ml=600),
               variants={1: (dict(color="clear", color_family="white"), "59.00", 20)}),
    4021: dict(leaf=51, name="Stoneware Mug Set (4)", brand="Brewline",
               attributes=dict(material="stoneware", capacity_ml=350),
               variants={1: (dict(color="speckled white", color_family="white"), "32.00", 35)}),
    4600: dict(leaf=61, name="The Quiet Garden (Paperback)", brand="Willow Press",
               attributes=dict(author="M. Rivera", pages=288, format="paperback"),
               variants={1: (dict(), "18.50", 100)}),
}


def variant_label(vid):
    p = FIXTURE_PRODUCTS[product_of_variant(vid)]
    opts = p["variants"][vid % 100][0]
    parts = [opts.get("color"), opts.get("size")]
    return " / ".join([p["name"]] + [x for x in parts if x])


def unit_price(vid):
    return D(FIXTURE_PRODUCTS[product_of_variant(vid)]["variants"][vid % 100][1])


# Order times stay within 08:00-17:00 Chicago so UTC date = local date (Q10).
# lines: (variant_id, qty)
ORDERS = [
    dict(order_id=1, cart_id=1, days_ago=320, time="11:05", shipping=1, pm=1, status="delivered",
         lines=[(71203, 2), (460001, 1)]),
    dict(order_id=2, cart_id=2, days_ago=245, time="12:40", shipping=2, pm=1, status="partially_returned",
         lines=[(11501, 1), (355001, 1)]),
    dict(order_id=3, cart_id=3, days_ago=160, time="09:15", shipping=1, pm=2, status="delivered",
         lines=[(261001, 2), (402001, 1)]),
    dict(order_id=4, cart_id=4, days_ago=88,  time="14:30", shipping=1, pm=1, status="delivered",
         lines=[(64001, 1)]),
    dict(order_id=5, cart_id=6, days_ago=30,  time="16:15", shipping=2, pm=1, status="partially_returned",
         lines=[(10101, 1), (60102, 1), (250101, 1)]),
    dict(order_id=6, cart_id=7, days_ago=2,   time="08:50", shipping=1, pm=2, status="shipped",
         lines=[(402101, 1), (261501, 1)]),
]


def order_amounts(o):
    sub = money(sum(unit_price(v) * q for v, q in o["lines"]))
    tax = money(sub * D(str(TAX_RATES[ADDRESS["state"]])))
    ship = money(D(str(SHIPPING_OPTIONS[o["shipping"]][5])))
    return dict(subtotal=sub, tax_amount=tax, shipping_fee=ship, total_amount=sub + tax + ship)


def expected_dates(o):
    return dict(ship_days_after=1, delivery_days_after=SHIPPING_OPTIONS[o["shipping"]][4])


# One payment per order (status captured); refunds link to the original payment.
PAYMENT_STATUS = {2: "partially_refunded"}

RETURNS = [
    dict(return_id=1, order_id=5, days_ago=24, resolution="exchange", status="exchanged",
         return_shipping_option_id=4,
         items=[dict(return_item_id=1, order_line=(60102, 1), reason="wrong_size",
                     exchange_variant_id=60103)],
         history=[("requested", 24), ("label_issued", 24), ("in_transit", 23),
                  ("received", 22), ("exchanged", 21)]),
    dict(return_id=2, order_id=2, days_ago=238, resolution="refund", status="refunded",
         return_shipping_option_id=4,
         items=[dict(return_item_id=2, order_line=(11501, 1), reason="changed_mind",
                     exchange_variant_id=None)],
         history=[("requested", 238), ("label_issued", 238), ("in_transit", 236),
                  ("received", 233), ("refunded", 232)],
         refund=dict(refund_id=1, payment_id=2, status="processed", days_ago=232)),
]


def return_item_money(item, resolution):
    vid, qty = item["order_line"]
    line = unit_price(vid) * qty
    policy = CATEGORIES[category_of(product_of_variant(vid))][4]
    fee = money(line * D(str(RETURN_POLICIES[policy][2])) / 100)
    refund = money(line - fee) if resolution == "refund" else money(0)
    return dict(restocking_fee=fee, refund_amount=refund)


# events: (days_ago, time, device, action, variant_id, qty)
CARTS = [
    dict(cart_id=1, status="converted", created=(321, "20:40"), devices=("desktop", "desktop"), order_id=1),
    dict(cart_id=2, status="converted", created=(245, "12:10"), devices=("mobile", "mobile"), order_id=2),
    dict(cart_id=3, status="converted", created=(161, "22:00"), devices=("laptop", "laptop"), order_id=3),
    dict(cart_id=4, status="converted", created=(88, "14:05"), devices=("tablet", "tablet"), order_id=4),
    dict(cart_id=5, status="abandoned", created=(50, "13:20"), devices=("desktop", "desktop"), order_id=None,
         items=[(250102, 1)]),
    dict(cart_id=6, status="converted", created=(30, "09:20"), devices=("tablet", "laptop"), order_id=5,
         events=[(30, "09:20", "tablet", "add_to_cart", 10101, 1),
                 (30, "15:55", "laptop", "add_to_cart", 60102, 1),
                 (30, "16:05", "laptop", "add_to_cart", 250101, 1)]),
    dict(cart_id=7, status="converted", created=(2, "08:20"), devices=("laptop", "laptop"), order_id=6),
    dict(cart_id=8, status="active", created=(1, "10:30"), devices=("mobile", "tablet"), order_id=None,
         items=[(250102, 1), (71202, 1)], revision=2,
         events=[(1, "10:30", "mobile", "add_to_cart", 250102, 1),
                 (1, "21:10", "tablet", "add_to_cart", 71202, 1)]),
]
# Converted carts without items hold their order's lines.

# Redis key = session:{sha256(token)}
SESSIONS = [
    dict(token="sarah-session-tablet-fixture", device="tablet", created=(1, "21:05")),
    dict(token="sarah-session-laptop-fixture", device="laptop", created=(3, "09:00")),
]

# (days_ago, time, device, product_id)
VIEWS = [
    (200, "20:00", "laptop", 4600),
    (175, "21:10", "laptop", 2610),
    (165, "08:30", "mobile", 4020),
    (92,  "21:00", "tablet", 640),
    (33,  "22:15", "laptop", 101),
    (30,  "09:10", "tablet", 101),
    (30,  "09:15", "tablet", 101),
    (30,  "15:50", "laptop", 601),
    (30,  "16:00", "laptop", 2501),
    (12,  "18:30", "laptop", 4021),
    (10,  "12:10", "mobile", 2615),
    (5,   "06:05", "mobile", 101),
    (1,   "10:15", "mobile", 712),
    (1,   "10:22", "mobile", 2501),
]

# (days_ago, time, device, query_text)
SEARCHES = [
    (33, "22:10", "laptop", "wireless headphones"),
    (28, "07:45", "mobile",  "Headphones"),
    (28, "07:47", "mobile",  "headphones"),
    (25, "13:10", "laptop", "noise cancelling headphones"),
    (20, "19:30", "laptop", "summer dress"),
    (20, "19:34", "laptop", "linen dress"),
    (15, "23:55", "tablet", "ceramic vase"),
    (14, "00:20", "tablet", "Ceramic Vase"),
    (10, "12:05", "mobile",  "scented candle"),
    (5,  "06:00", "mobile",  "headphones ear pads"),
    (3,  "18:00", "laptop", "Summer Dress "),
    (1,  "05:59", "mobile",  "throw pillow"),
    (1,  "10:05", "mobile",  "cotton t-shirt"),
]


def normalize_query(q): return " ".join(q.lower().split())


def period(hhmm):
    h = int(hhmm[:2])
    return "night" if h < 6 else "morning" if h < 12 else "afternoon" if h < 18 else "evening"


if __name__ == "__main__":
    from collections import Counter
    print("Q2 last five distinct products viewed (past six months, <=183 days):")
    seen, out = set(), []
    for d, t, dev, pid in sorted(VIEWS, key=lambda v: local_dt(v[0], v[1]), reverse=True):
        if d <= 183 and pid not in seen:
            seen.add(pid); out.append(pid)
    print("   ", [(p, FIXTURE_PRODUCTS[p]["name"]) for p in out[:5]])

    recent = [s for s in SEARCHES if s[0] < 30]
    print("\nQ6 searches in past 30 days:", len(recent))
    print("    by term:  ", dict(Counter(normalize_query(s[3]) for s in recent).most_common()))
    print("    by period:", dict(Counter(period(s[1]) for s in recent)))

    print("\nQ8 orders:")
    for o in ORDERS:
        a = order_amounts(o)
        print(f"    order {o['order_id']}: {o['status']:<18} ship={SHIPPING_OPTIONS[o['shipping']][1]:<9}"
              f" pm={o['pm']} subtotal={a['subtotal']} tax={a['tax_amount']}"
              f" shipping={a['shipping_fee']} total={a['total_amount']}")
        for v, q in o["lines"]:
            print(f"        {v} x{q}  {variant_label(v)}  @ {unit_price(v)}")

    print("\nQ9 returns:")
    for r in RETURNS:
        for it in r["items"]:
            m = return_item_money(it, r["resolution"])
            print(f"    return {r['return_id']} order {r['order_id']}: {variant_label(it['order_line'][0])}"
                  f" -> {r['resolution']} ({r['status']}), refund={m['refund_amount']},"
                  f" restocking_fee={m['restocking_fee']}")

    purchases = sorted(o["days_ago"] for o in ORDERS)
    gaps = [b - a for a, b in zip(purchases, purchases[1:])]
    print(f"\nQ10 average days between purchases: {sum(gaps) / len(gaps):.1f}  (gaps {gaps})")
    print(f"Q13 Sarah: days since last purchase = {min(purchases)}, total orders = {len(purchases)}")
    print("Q7 Sarah's active cart: cart 8, last device tablet, 2 items, total",
          sum(unit_price(v) * q for v, q in CARTS[-1]["items"]))
