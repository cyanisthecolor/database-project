-- Write a cart into Redis only if it is not older than what Redis already holds.
-- Used when the cart is rehydrated from MySQL or written by a second device at the same time:
-- a late, older write (lower revision) can never overwrite a newer cart.
--
-- KEYS[1] = cart:<cart_id>          (hash: user_id, status, created_device, last_device, revision, ...)
-- KEYS[2] = cart:<cart_id>:items    (hash: variant_id -> JSON {product_id, qty, unit_price})
-- KEYS[3] = carts:active            (zset: cart_id scored by updated_at)
-- ARGV[1] = revision, ARGV[2] = cart_id, ARGV[3] = updated_at (epoch s)
-- ARGV[4] = meta JSON object, ARGV[5] = items JSON object
-- Returns 1 if written, 0 if skipped because Redis already has a newer revision.
local cached = redis.call('HGET', KEYS[1], 'revision')
if cached and tonumber(cached) > tonumber(ARGV[1]) then
  return 0
end
redis.call('DEL', KEYS[1], KEYS[2])
local meta = cjson.decode(ARGV[4])
for k, v in pairs(meta) do
  redis.call('HSET', KEYS[1], k, tostring(v))
end
redis.call('HSET', KEYS[1], 'revision', ARGV[1], 'updated_at', ARGV[3])
local items = cjson.decode(ARGV[5])
for variant_id, item in pairs(items) do
  redis.call('HSET', KEYS[2], variant_id, cjson.encode(item))
end
redis.call('ZADD', KEYS[3], tonumber(ARGV[3]), ARGV[2])
return 1
