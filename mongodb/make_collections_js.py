#!/usr/bin/env python3
"""Regenerate mongodb/collections.js (runnable mongosh setup) from mongodb/validators.json."""
import json, os
HERE = os.path.dirname(os.path.abspath(__file__))
v = json.load(open(os.path.join(HERE, "validators.json")))
js = ['// mongosh setup: creates both collections with their validators and integrity indexes.',
      '// Generated from mongodb/validators.json by mongodb/make_collections_js.py - edit that file, not this one.',
      '// Run: mongosh mongodb://localhost:27017 mongodb/collections.js',
      '// (Docker runs it automatically on first start.) Performance indexes: mongodb/indexes_optimized.js',
      'db = db.getSiblingDB("ecommerce");', '']
for c in ("products", "events"):
    js.append(f'db.createCollection("{c}", {{ validator: {{ $jsonSchema: {json.dumps(v[c], indent=2, ensure_ascii=False)} }} }});')
    js.append("")
js.append('db.products.createIndex({ "variants.variant_id": 1 }, { unique: true, name: "variant_id_unique" });')
js.append('db.events.createIndex({ event_id: 1 }, { unique: true, name: "event_id_unique" });')
open(os.path.join(HERE, "collections.js"), "w").write("\n".join(js) + "\n")
print("wrote collections.js")
