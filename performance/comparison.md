| Task | Store | Before (ms) | After (ms) | Speed-up | Same answer | Plan before | Plan after |
|---|---|---:|---:|---:|:---:|---|---|
| Q1 | MongoDB | 27.1 | 28.2 | 1.0x | yes | SORT <- PROJECTION_DEFAULT <- COLLSCAN; docs examined 5000, keys 0 | PROJECTION_DEFAULT <- FETCH <- IXSCAN(ix_products_category_path); docs examined 2000, keys 2000 |
| Q2 | Redis + MongoDB | 1.7 | 1.2 | 1.4x | yes | key lookups (no plan) | key lookups (no plan) |
| Q2-log | MongoDB | 260.1 | 2.9 | 89.7x | yes | GROUP <- SORT <- PROJECTION_SIMPLE <- COLLSCAN; docs examined 1067923, keys 0 | GROUP <- FETCH <- IXSCAN(ix_events_user_type_ts); docs examined 13, keys 13 |
| Q3 | MySQL | 13.7 | 14.7 | 0.9x | yes | Table scan on i | Index range scan on i using ix_inventory_available over |
| Q4 | MongoDB + Redis | 80.0 | 79.4 | 1.0x | yes | PROJECTION_DEFAULT <- COLLSCAN; docs examined 5000, keys 0 | PROJECTION_DEFAULT <- FETCH <- IXSCAN(ix_products_category_path); docs examined 2000, keys 2000 |
| Q5 | MongoDB | 349.1 | 86.1 | 4.1x | yes | GROUP <- COLLSCAN; docs examined 1067923, keys 0 | GROUP <- PROJECTION_COVERED <- IXSCAN(ix_events_type_product); docs examined 0, keys 294064 |
| Q5-redis | Redis + MongoDB | 17.1 | 17.2 | 1.0x | yes | key lookups (no plan) | key lookups (no plan) |
| Q6 | MySQL + MongoDB | 265.3 | 3.4 | 78.0x | yes | PROJECTION_DEFAULT <- COLLSCAN; docs examined 1067923, keys 0 | PROJECTION_DEFAULT <- FETCH <- IXSCAN(ix_events_user_type_ts); docs examined 12, keys 12 |
| Q7 | Redis | 8.5 | 8.5 | 1.0x | yes | key lookups (no plan) | key lookups (no plan) |
| Q7-mysql | MySQL | 34.8 | 4.4 | 7.9x | yes | Table scan on <temporary; Table scan on c; Index lookup on ci using PRIMARY | Table scan on <temporary; Index lookup on c using ix_carts_status_updated; Index lookup on ci using PRIMARY |
| Q8 | MySQL | 1.7 | 1.0 | 1.7x | yes | Index lookup on o using fk_orders_user; Index lookup on s using fk_shipments_order; Index lookup on oi using fk_oi_order | Index lookup on o using ix_orders_user_status_placed; Index lookup on s using fk_shipments_order; Index lookup on oi using fk_oi_order |
| Q9 | MySQL | 1.1 | 1.0 | 1.1x | yes | Index lookup on r using fk_returns_user; Index lookup on ri using fk_ri_return; Index lookup on rf using fk_refunds_return | Index lookup on r using fk_returns_user; Index lookup on ri using fk_ri_return; Index lookup on rf using fk_refunds_return |
| Q10 | MySQL | 1.0 | 0.9 | 1.1x | yes | Table scan on purchases; Index lookup on orders using fk_orders_user | Table scan on purchases; Index range scan on orders using ix_orders_user_status_placed over |
| Q11 | MySQL | 54.7 | 30.2 | 1.8x | yes | Table scan on c | Covering index range scan on c using ix_carts_created_status over |
| Q12 | Neo4j | 463.1 | 125.8 | 3.7x | yes | 616,864 db hits | 616,864 db hits |
| Q12-mysql | MySQL | 111.8 | 120.0 | 0.9x | yes | Covering index scan on p2 using fk_products_category; Index lookup on oi2 using fk_oi_product; Index lookup on oi using fk_oi_order | Covering index scan on p2 using fk_products_category; Index lookup on oi2 using fk_oi_product; Index lookup on oi using fk_oi_order |
| Q13 | MySQL | 197.7 | 146.0 | 1.4x | yes | Table scan on <temporary; Table scan on u; Index lookup on o using fk_orders_user | Table scan on <temporary; Table scan on u; Covering index lookup on o using ix_orders_user_status_placed |
| Q13-denorm (vs Q13) | MySQL | 197.7 | 35.2 | 5.6x | NO | Table scan on <temporary; Table scan on u; Index lookup on o using fk_orders_user | Index scan on users using PRIMARY |
| Q12-opt (vs Q12) | Neo4j | 463.1 | 34.7 | 13.3x | yes | 616,864 db hits | 170,519 db hits |

Every task finished under 2 s before optimization.
