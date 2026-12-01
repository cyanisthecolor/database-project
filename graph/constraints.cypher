// Neo4j 5: run once before loading (cypher-shell or Neo4j Browser).
// Each uniqueness constraint also creates the index used by MATCH/MERGE on that id.
CREATE CONSTRAINT user_user_id         IF NOT EXISTS FOR (u:User)     REQUIRE u.user_id     IS UNIQUE;
CREATE CONSTRAINT product_product_id   IF NOT EXISTS FOR (p:Product)  REQUIRE p.product_id  IS UNIQUE;
CREATE CONSTRAINT category_category_id IF NOT EXISTS FOR (c:Category) REQUIRE c.category_id IS UNIQUE;
CREATE CONSTRAINT category_slug        IF NOT EXISTS FOR (c:Category) REQUIRE c.slug        IS UNIQUE;
CREATE CONSTRAINT brand_brand_id       IF NOT EXISTS FOR (b:Brand)    REQUIRE b.brand_id    IS UNIQUE;
CREATE CONSTRAINT order_order_id       IF NOT EXISTS FOR (o:Order)    REQUIRE o.order_id    IS UNIQUE;
