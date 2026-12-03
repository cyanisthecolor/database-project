| Task | Store | Before (ms) | After (ms) | Speed-up | Same answer | Plan before | Plan after |
|---|---|---:|---:|---:|:---:|---|---|
| Q1 | MongoDB | 31.0 | 29.9 | 1.0x | yes | SORT <- PROJECTION_DEFAULT <- COLLSCAN; docs examined 5000, keys 0 | PROJECTION_DEFAULT <- FETCH <- IXSCAN(ix_products_category_path); docs examined 2000, keys 2000 |
| Q2 | Redis + MongoDB | 1.5 | 1.3 | 1.2x | yes | key lookups (no plan) | key lookups (no plan) |
| Q2-log | MongoDB | 253.3 | 1.9 | 133.3x | yes | GROUP <- SORT <- PROJECTION_SIMPLE <- COLLSCAN; docs examined 1067923, keys 0 | GROUP <- FETCH <- IXSCAN(ix_events_user_type_ts); docs examined 13, keys 13 |
| Q3 | MySQL | 10.2 | 8.3 | 1.2x | yes | Table scan on i | Index range scan on i using ix_inventory_available over |
| Q4 | MongoDB + Redis | 80.3 | 80.5 | 1.0x | yes | PROJECTION_DEFAULT <- COLLSCAN; docs examined 5000, keys 0 | PROJECTION_DEFAULT <- FETCH <- IXSCAN(ix_products_category_path); docs examined 2000, keys 2000 |
| Q5 | MongoDB | 289.1 | 87.0 | 3.3x | yes | GROUP <- COLLSCAN; docs examined 1067923, keys 0 | GROUP <- PROJECTION_COVERED <- IXSCAN(ix_events_type_product); docs examined 0, keys 294064 |
| Q5-redis | Redis + MongoDB | 16.9 | 16.7 | 1.0x | yes | key lookups (no plan) | key lookups (no plan) |
| Q6 | MySQL + MongoDB | 228.3 | 2.3 | 99.3x | yes | PROJECTION_DEFAULT <- COLLSCAN; docs examined 1067923, keys 0 | PROJECTION_DEFAULT <- FETCH <- IXSCAN(ix_events_user_type_ts); docs examined 12, keys 12 |
| Q7 | Redis | 8.1 | 7.7 | 1.1x | yes | key lookups (no plan) | key lookups (no plan) |
| Q7-mysql | MySQL | 29.8 | 3.4 | 8.8x | yes | Table scan on <temporary; Table scan on c; Index lookup on ci using PRIMARY | Table scan on <temporary; Index lookup on c using ix_carts_status_updated; Index lookup on ci using PRIMARY |
| Q8 | MySQL | 1.3 | 1.6 | 0.8x | yes | Index lookup on o using fk_orders_user; Index lookup on s using fk_shipments_order; Index lookup on oi using fk_oi_order | Index lookup on o using fk_orders_user; Index lookup on s using fk_shipments_order; Index lookup on oi using fk_oi_order |
| Q9 | MySQL | 0.9 | 0.8 | 1.1x | yes | Index lookup on r using fk_returns_user; Index lookup on ri using fk_ri_return; Index lookup on rf using fk_refunds_return | Index lookup on r using fk_returns_user; Index lookup on ri using fk_ri_return; Index lookup on rf using fk_refunds_return |
| Q10 | MySQL | 0.9 | 0.8 | 1.1x | yes | Table scan on purchases; Index lookup on orders using fk_orders_user | Table scan on purchases; Index lookup on orders using fk_orders_user |
| Q11 | MySQL | 49.4 | 30.6 | 1.6x | yes | Table scan on c | Covering index range scan on c using ix_carts_created_status over |
| Q12 | Neo4j | 203.3 | 54.2 | 3.8x | yes | 616,864 db hits | 616,864 db hits |
| Q12-mysql | MySQL | 101.5 | 110.1 | 0.9x | yes | Covering index scan on p2 using fk_products_category; Index lookup on oi2 using fk_oi_product; Index lookup on oi using fk_oi_order | Covering index scan on p2 using fk_products_category; Index lookup on oi2 using fk_oi_product; Index lookup on oi using fk_oi_order |
| Q13 | MySQL | 187.9 | 148.8 | 1.3x | yes | Table scan on <temporary; Table scan on u; Index lookup on o using fk_orders_user | Table scan on <temporary; Table scan on u; Covering index lookup on o using ix_orders_user_status_placed |
| Q13-denorm (vs Q13) | MySQL | 187.9 | 34.2 | 5.5x | yes | Table scan on <temporary; Table scan on u; Index lookup on o using fk_orders_user | Index scan on users using PRIMARY |
| Q12-opt (vs Q12) | Neo4j | 203.3 | 30.0 | 6.8x | yes | 616,864 db hits | 170,519 db hits |

Every task finished under 2 s before optimization.
