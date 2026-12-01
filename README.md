# E-commerce platform database backend - Part 1: Database design

This repository contains Part 1 of the project: the design of the database backend for the
e-commerce platform in Sarah's story, using four databases, each for the work it fits best.
The design is explained in the report `docs/Part1_Database_Design.docx` (PDF copy alongside).

## Databases and products

| Type | Product | Used for |
|---|---|---|
| Relational | MySQL 8.0 | users, addresses, payment tokens, product variants and stock, carts (durable copy), orders, payments, shipments, returns, refunds |
| Document | MongoDB 7.0 | product catalog with category-specific attributes; behavior events (views, searches, clicks, cart actions) |
| Key-value | Redis 7/8 | sessions, live cross-device carts, stock counters, page-view counters, recently viewed products, product-card cache |
| Graph | Neo4j 5 | users, orders, products, categories and brands for co-purchase and recommendation queries |

The same identifiers (user_id, product_id, variant_id, order_id, cart_id, category_id) are used in all four databases.

## Contents

| Part 1 item | File |
|---|---|
| Database choice per feature, approach comparisons, session management, denormalization, challenges (incl. payment security), in-memory storage, behavior tracking, graph discussion | `docs/Part1_Database_Design.docx` |
| ERD (crow's foot notation) | `docs/img/erd.png`, `docs/img/erd.svg` |
| Data flow diagram | `docs/img/dataflow.png`, `docs/img/dataflow.svg` |
| Graph model diagram | `docs/img/graph_model.png`, `docs/img/graph_model.svg` |
| Relational schema (SQL DDL, 22 tables) | `mysql/schema.sql` |
| Revision log | `docs/Revision_Log.docx` |
| Document structures (MongoDB validators and integrity indexes) | `mongodb/collections.js` (runnable), generated from `mongodb/validators.json` |
| Key-value structures (Redis key patterns, types, TTLs, commands) | `redis/key_design.md`, `redis/cart_refresh.lua` (stale-write guard for carts) |
| Graph model (Neo4j) | `graph/constraints.cypher`, `graph/model.cypher` (nodes, relationships, load statements) |

## Creating the schemas

### MySQL 8.0
```
mysql -u root -p < mysql/schema.sql
```
Creates the `ecommerce` database: 22 tables with primary/foreign/unique keys, CHECK constraints,
the outbox table, the trigger that keeps `users.order_count` / `users.last_order_at` up to date, and:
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

### Neo4j 5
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
