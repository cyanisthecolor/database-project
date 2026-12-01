// =====================================================================
// Graph model for Neo4j 5 (Cypher).
// Node identifiers are the same ids used in MySQL / MongoDB / Redis.
// =====================================================================
//
// Nodes
//   (:User     {user_id, name, timezone})
//   (:Product  {product_id, name, price})
//   (:Category {category_id, slug, name})
//   (:Brand    {brand_id, name})
//   (:Order    {order_id, placed_at (epoch s), total, status})
//
// Relationships
//   (:User)-[:PLACED]->(:Order)
//   (:Order)-[:CONTAINS {quantity, unit_price}]->(:Product)
//   (:Product)-[:IN_CATEGORY]->(:Category)
//   (:Category)-[:CHILD_OF]->(:Category)
//   (:Product)-[:MADE_BY]->(:Brand)
//   (:User)-[:VIEWED {count, last_viewed (epoch s)}]->(:Product)
//
// Uniqueness constraints on the shared business ids (each also creates an index)
CREATE CONSTRAINT user_id     IF NOT EXISTS FOR (u:User)     REQUIRE u.user_id     IS UNIQUE;
CREATE CONSTRAINT product_id  IF NOT EXISTS FOR (p:Product)  REQUIRE p.product_id  IS UNIQUE;
CREATE CONSTRAINT category_id IF NOT EXISTS FOR (c:Category) REQUIRE c.category_id IS UNIQUE;
CREATE CONSTRAINT category_slug IF NOT EXISTS FOR (c:Category) REQUIRE c.slug      IS UNIQUE;
CREATE CONSTRAINT brand_id    IF NOT EXISTS FOR (b:Brand)    REQUIRE b.brand_id    IS UNIQUE;
CREATE CONSTRAINT order_id    IF NOT EXISTS FOR (o:Order)    REQUIRE o.order_id    IS UNIQUE;

// Bulk-load statements (parameter $rows = list of maps), executed in
// batches of 5,000 by generator/load_graph.py:
UNWIND $rows AS r CREATE (:User {user_id: r.user_id, name: r.name, timezone: r.tz});
UNWIND $rows AS r CREATE (:Category {category_id: r.id, slug: r.slug, name: r.name});
UNWIND $rows AS r MATCH (c:Category {category_id: r.id}), (p:Category {category_id: r.parent})
                  CREATE (c)-[:CHILD_OF]->(p);
UNWIND $rows AS r CREATE (:Brand {brand_id: r.id, name: r.name});
UNWIND $rows AS r MATCH (c:Category {category_id: r.cat}), (b:Brand {brand_id: r.brand})
                  CREATE (p:Product {product_id: r.id, name: r.name, price: r.price})
                  CREATE (p)-[:IN_CATEGORY]->(c), (p)-[:MADE_BY]->(b);
UNWIND $rows AS r MATCH (u:User {user_id: r.uid})
                  CREATE (u)-[:PLACED]->(:Order {order_id: r.oid, placed_at: r.ts, total: r.total, status: r.status});
UNWIND $rows AS r MATCH (o:Order {order_id: r.oid}), (p:Product {product_id: r.pid})
                  CREATE (o)-[:CONTAINS {quantity: r.q, unit_price: r.price}]->(p);
UNWIND $rows AS r MATCH (u:User {user_id: r.uid}), (p:Product {product_id: r.pid})
                  CREATE (u)-[:VIEWED {count: r.n, last_viewed: r.last}]->(p);
