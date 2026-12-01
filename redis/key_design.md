# Redis key-value design (Redis 7/8)

Redis holds **hot, short-lived or high-frequency** state. Every value can be rebuilt
from MySQL (carts, stock, product cards) or MongoDB (view counters, recently viewed),
so losing Redis loses speed, not data. Production setting: `appendonly yes`,
`appendfsync everysec`, `maxmemory-policy volatile-lru` (only keys with a TTL may be evicted;
carts, sessions and stock are protected by having no TTL or by being re-hydrated).

| Key pattern | Type | Fields / members | TTL | Written by | Source of truth |
|---|---|---|---|---|---|
| `session:{session_id}` | HASH | `user_id, device, user_agent, created_at, last_seen, cart_id` | 30 days, sliding (refreshed on each request) | login / every request | Redis (sessions are ephemeral) |
| `user:{user_id}:sessions` | SET | session ids of all devices currently signed in | 30 days | login / logout | Redis |
| `user:{user_id}:cart` | STRING | `cart_id` of the user's single active cart | none | first add-to-cart | MySQL `carts` |
| `cart:{cart_id}` | HASH | `user_id, status, created_device, last_device, created_at, updated_at` | none (deleted on checkout) | cart service | write-behind to MySQL `carts` |
| `cart:{cart_id}:items` | HASH | field `variant_id` → JSON `{"product_id","qty","unit_price"}` | none | cart service | write-behind to MySQL `cart_items` |
| `carts:active` | ZSET | member `cart_id`, score = `updated_at` (epoch s) | none | cart service | derived |
| `stock:{variant_id}` | STRING (int) | units available = on_hand − reserved | none | outbox relay from MySQL `inventory` | MySQL `inventory` |
| `product:views` | ZSET | member `product_id`, score = total page views | none | event collector (`ZINCRBY`) | MongoDB `events` (rebuildable) |
| `user:{user_id}:recent` | ZSET | member `product_id`, score = last view (epoch ms); capped at 20 | 180 days | event collector | MongoDB `events` |
| `product:{product_id}` | HASH | `name, category, price, thumbnail` (product card) | 1 h (cache-aside) | read path on miss | MongoDB `products` / MySQL |

## Cross-device cart
The cart is keyed by **user**, not by device or session. Any session on any device
resolves `session:{sid}.user_id → user:{uid}:cart → cart:{cart_id}`; adding an item from
the laptop updates `last_device`. A guest cart (keyed by `session_id`) is merged into the
user cart at login (`HINCRBY` quantities, capped by `stock:{variant_id}`).

## Typical commands
```
# add to cart (atomic with MULTI/EXEC)
MULTI
HSET  cart:330412:items 77345 '{"product_id":6,"qty":1,"unit_price":"89.99"}'
HSET  cart:330412 last_device laptop updated_at 1764525600
ZADD  carts:active 1764525600 330412
EXEC
# real-time stock counter shown on the product page
GET stock:77345
# record a product view (event collector)
ZINCRBY product:views 1 6
ZADD    user:4271:recent 1764525600000 6
ZREMRANGEBYRANK user:4271:recent 0 -21
```
