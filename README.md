# E-commerce platform database backend

This repository contains all three parts of the project: the database design (Part 1), the 13 queries (Part 2), and the data generators and performance evaluation (Part 3), for the e-commerce platform in Sarah's story, using four databases, each for the work it fits best.
The design, the queries, the data generation and the performance evaluation are explained in the report `docs/Project_Report.docx` (PDF copy alongside).

## Databases and products

| Type | Product | Used for |
|---|---|---|
| Relational | MySQL 8.0 | users, addresses, payment tokens, product variants and stock, carts (durable copy), orders, payments, shipments, returns, refunds |
| Document | MongoDB 7.0 | product catalog with category-specific attributes; behavior events (views, searches, clicks, cart actions) |
| Key-value | Redis 7.2 | sessions, live cross-device carts, stock counters, page-view counters, recently viewed products, product-card cache |
| Graph | Neo4j 5.26 (Community) | users, orders, products, categories and brands for co-purchase and recommendation queries |

The same identifiers (user_id, product_id, variant_id, order_id, cart_id, category_id) are used in all four databases.

## Contents

| Item | File |
|---|---|
| Database choice per feature, approach comparisons, session management, denormalization, challenges (incl. payment security), in-memory storage, behavior tracking, graph discussion | `docs/Project_Report.docx` (section 2) |
| ERD (crow's foot notation) | `docs/img/erd.png`, `docs/img/erd.svg` |
| Data flow diagram | `docs/img/dataflow.png`, `docs/img/dataflow.svg` |
| Graph model diagram | `docs/img/graph_model.png`, `docs/img/graph_model.svg` |
| Relational schema (SQL DDL, 22 tables) | `mysql/schema.sql` |
| Revision log | `docs/Revision_Log.docx` |
| Part 2 queries and results | `queries/`, report section 3 |
| Part 3 data generation and requirement checks | `generator/`, `performance/data_check.txt`, report section 4 |
| Part 3 performance evaluation (median-of-3 runtimes, plans, optimizations) | `performance/`, report section 5 |
| Document structures (MongoDB validators and integrity indexes) | `mongodb/collections.js` (runnable), generated from `mongodb/validators.json` |
| Key-value structures (Redis key patterns, types, TTLs, commands) | `redis/key_design.md`, `redis/cart_refresh.lua` (stale-write guard for carts) |
| Graph model (Neo4j) | `graph/constraints.cypher`, `graph/model.cypher` (nodes, relationships, load statements) |

## Creating the schemas

### MySQL 8.0
```
mysql -u root -p < mysql/schema.sql
```
Creates the `ecommerce` database: 22 tables with primary/foreign/unique keys, CHECK constraints,
the outbox table, the two triggers that keep users.order_count / users.last_purchase_at up to date, and:
- `inventory.quantity_available`, a generated column so low-stock queries can use an index;
- `carts.revision` and a UNIQUE key on the generated `carts.active_user_id` (one active cart per user);
- `payments.idempotency_key` (UNIQUE), so a retried charge cannot charge twice;
- `order_items.item_description`, a snapshot of name/size/color at purchase time;
- `tax_rates`, which every address's state must exist in.

Check: `SELECT COUNT(*) FROM information_schema.tables WHERE table_schema='ecommerce';` returns 22.

### MongoDB 7.0
```
mongosh mongodb://localhost:27017 mongodb/collections.js
```
Creates `products` and `events` with their validators, plus two unique indexes: `variants.variant_id`
(a variant belongs to one product) and `event_id` (a re-sent event is rejected, not counted twice).

### Redis
Redis has no schema to create. `redis/key_design.md` documents every key pattern, its data type,
its TTL, which database holds the source of truth, and the commands used. Session keys are the SHA-256
digest of the session token, and every cart write goes through `redis/cart_refresh.lua`, which ignores
a write older than the cached revision. Recommended settings: `appendonly yes`,
`appendfsync everysec`, `maxmemory-policy volatile-lru`.

### Neo4j 5.26
```
cypher-shell -u neo4j -p <password> < graph/constraints.cypher
```
Creates 6 uniqueness constraints (each also creates an index). `SHOW CONSTRAINTS` should list them.
`graph/model.cypher` documents the nodes, relationships and properties and contains the
parameterized `UNWIND $rows ...` load statements.

## Security note
No card numbers are stored anywhere in the design. `payment_methods` keeps only the payment
provider's token, the card brand, the last 4 digits and the expiry date. Payment requests carry a
unique idempotency key, and Redis never stores raw session tokens.

## Running everything locally

Requirements: Docker Desktop and Python 3.10 or newer. On Windows, run the commands in PowerShell from the repo root.

### 1. Start the databases

```bash
docker compose up -d
```

MySQL runs `mysql/schema.sql` and MongoDB runs `mongodb/collections.js` on first start. Neo4j constraints are created by `generator.graph`. To start over: `docker compose down -v`.

| Store | Connection | Credentials |
|---|---|---|
| MySQL | `localhost:3306`, database `ecommerce` | `root` / `ecommerce123` |
| MongoDB | `mongodb://localhost:27017/ecommerce` | none |
| Redis | `localhost:6379` | none |
| Neo4j | `bolt://localhost:7687`, browser http://localhost:7474 | `neo4j` / `ecommerce123` |

### 2. Load the data

All commands run from the repo root, in this order. Both of us must use the same dataset date:

```bash
pip install -r requirements.txt
export ECOM_AS_OF=2026-12-01          # PowerShell: $env:ECOM_AS_OF = "2026-12-01"
python -m generator.catalog           # reference data, 5,000 products, ~23k variants + inventory, Redis stock
python -m generator.commerce          # 10,000 users, ~100k orders, ~250k carts, returns, refunds (MySQL);
                                      # active carts (Redis)
python -m generator.events            # 560k view/click/search events, Redis product:views + user:{id}:recent
python -m generator.cart_events       # ~508k add_to_cart / remove_from_cart / checkout_start events from the MySQL carts
python -m generator.sessions          # Redis login sessions for users active in the past 30 days
python -m generator.graph             # MySQL -> Neo4j: users, categories, brands, products, purchase orders
python -m generator.check_data | tee performance/data_check.txt   # checks every Part 3 data requirement. 
# In PowerShell, use `python -X utf8 -m generator.check_data | Out-File -Encoding utf8 performance/data_check.txt` instead of `tee`, so the file is saved as UTF-8.
```

Run the steps in this order: `events` replaces all of Sarah's events, so `cart_events` must run after it, and `sessions` reads the events. Each step can be re-run on its own and replaces only what it writes.

`shared/config.py` holds the ID rules (Sarah is user 1, product IDs grouped by category, `variant_id = product_id * 100 + k`). `shared/sarah_fixture.py` holds Sarah's fixed history; `python shared/sarah_fixture.py` prints the results her queries should return.

### 3. Run the queries

```bash
python -m queries.q1_q6               # tasks 1-6, median of 3 runs each
python -m queries.q7_q13              # tasks 7-13
python -m queries.q7_q13 7 12         # only some tasks
python -m queries.q1_q6 --explain     # plus execution plans (same flag for q7_q13)
```

| Task | Store(s) |
|---|---|
| Q1 fashion products with attributes | MongoDB |
| Q2 Sarah's last five viewed products (6 months) | Redis, names from MongoDB; cross-checked against the MongoDB event log |
| Q3 variants with fewer than 5 units available | MySQL |
| Q4 fashion in blue or size L, in stock | MongoDB + Redis stock counters |
| Q5 views per product page | MongoDB aggregation; Redis `product:views` as the fast path |
| Q6 Sarah's searches by frequency and time of day (30 days) | MongoDB, Sarah's timezone from MySQL |
| Q7 active carts: last device, items, total | Redis live carts (`carts:active`, `cart:{id}`, `cart:{id}:items`); cross-checked against MySQL `carts` |
| Q8 Sarah's orders with items, payment, shipping, status | MySQL |
| Q9 Sarah's returns: refund/exchange status, refund amount, restocking fee | MySQL |
| Q10 average days between Sarah's purchases | MySQL (window function `LAG`) |
| Q11 % of carts created in the past 30 days that never converted | MySQL |
| Q12 top 3 products bought in the same order as headphones | Neo4j (Cypher); cross-checked against MySQL |
| Q13 days since last purchase and total orders, per user | MySQL; checked against the denormalized `users.order_count` |

Every store is used at least once: MySQL (Q3, Q6-Q11, Q13), MongoDB (Q1, Q2, Q4-Q6), Redis (Q2, Q4, Q5, Q7), Neo4j (Q12).

Definitions used by the queries:
- "Now" is the start of the `ECOM_AS_OF` day in Chicago time, so the time windows match the data whenever the queries are run. "Past six months" is 183 days (`SIX_MONTHS` in `shared/config.py`), the same window Redis keeps recently viewed products for.
- A purchase is an order whose status is in `PURCHASE_STATUSES` (paid, shipped, delivered, partially or fully returned). Cancelled and pending orders are not purchases (Q10, Q12, Q13 days since last purchase); Q13's total orders counts every order placed.
- Q7 counts both line items (distinct variants) and units (sum of quantities).
- Q11 counts a cart as converted when an order references it (`orders.cart_id`); carts still active are reported separately.
- Q12 counts distinct orders and leaves out other headphones, so the answer is what people buy *with* headphones.

### 4. Indexes and performance measurements

The performance indexes are not in `mysql/schema.sql` or `mongodb/collections.js`: they are created by `performance/optimize.py`, so the baseline can be measured without them. After loading the data, run:

```bash
python -m performance.optimize show        # print every index and the task it serves
python -m performance.optimize apply       # create them (MySQL, MongoDB, Neo4j top_category for Q12-opt)
python -m performance.optimize drop        # remove them again
```

To repeat the before/after measurement (all timings in the report come from one machine and one session):

```bash
python -m performance.optimize drop
python -m performance.benchmark warmup     # brings caches to the same state; result not used
python -m performance.benchmark before     # median of 3 per task + execution plan -> timings_before.json
python -m performance.optimize apply
python -m performance.benchmark warmup
python -m performance.benchmark after      # -> timings_after.json
python -m performance.compare              # -> comparison.md (speed-up, same answer, plan before/after)
```

The warm-up runs are recommended when repeating the measurement; the numbers in the report were measured without them (report, section 5.1).

| Index | Store | Tasks |
|---|---|---|
| `events {user_id, type, ts}` | MongoDB | Q2 (event log), Q6 |
| `events {type, product_id}` | MongoDB | Q5 (covered) |
| `products {category.path, product_id}` | MongoDB | Q1, Q4 |
| `inventory (quantity_available)` | MySQL | Q3 |
| `carts (status, updated_at)` | MySQL | Q7 (MySQL copy) |
| `carts (created_at, status)` | MySQL | Q11 (covering) |
| `orders (user_id, status, placed_at)` | MySQL | Q13, Q10 |
| `Product.top_category` property + index | Neo4j | Q12-opt (optional rewrite of Q12) |

A database loaded before the `users.last_purchase_at` change needs `python -m performance.migrate_last_purchase` once.
