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
| Relational schema (SQL DDL) | `mysql/schema.sql` |
| Document structures (MongoDB JSON Schema validators) | `mongodb/validators.json` |
| Key-value structures (Redis key patterns, types, TTLs, commands) | `redis/key_design.md` |
| Graph model (Neo4j constraints and load statements) | `graph/model.cypher` |

## Creating the schemas

### MySQL 8.0
```
mysql -u root -p < mysql/schema.sql
```
Creates the `ecommerce` database with all tables, primary/foreign/unique keys, CHECK constraints,
the generated column `inventory.quantity_available`, the outbox table and the trigger that keeps
`users.order_count` / `users.last_order_at` up to date.

### MongoDB 7.0
In mongosh, create the two collections with their validators from `mongodb/validators.json`:
```
use ecommerce
const v = JSON.parse(fs.readFileSync("mongodb/validators.json", "utf8"))
db.createCollection("products", { validator: { $jsonSchema: v.products } })
db.createCollection("events",   { validator: { $jsonSchema: v.events } })
```

### Redis
Redis has no schema to create. `redis/key_design.md` documents every key pattern, its data type,
its TTL, which database holds the source of truth, and the commands used. Recommended settings:
`appendonly yes`, `appendfsync everysec`, `maxmemory-policy volatile-lru`.

### Neo4j 5
Run the six `CREATE CONSTRAINT` statements at the top of the constraints section of
`graph/model.cypher` in Neo4j Browser or cypher-shell. The `UNWIND $rows ...` statements below
them are the parameterized load statements for the graph (they need a `$rows` parameter).

## Security note
No card numbers are stored anywhere in the design. `payment_methods` keeps only the payment
provider's token, the card brand, the last 4 digits and the expiry date.
