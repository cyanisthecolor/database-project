// mongosh setup: creates both collections with their validators and integrity indexes.
// Generated from mongodb/validators.json by mongodb/make_collections_js.py - edit that file, not this one.
// Run: mongosh mongodb://localhost:27017 mongodb/collections.js
// (Docker runs it automatically on first start.) Performance indexes: mongodb/indexes_optimized.js
db = db.getSiblingDB("ecommerce");

db.createCollection("products", { validator: { $jsonSchema: {
  "bsonType": "object",
  "required": [
    "_id",
    "product_id",
    "name",
    "category",
    "brand",
    "base_price",
    "attributes",
    "variants"
  ],
  "properties": {
    "_id": {
      "bsonType": "int",
      "description": "= products.product_id in MySQL"
    },
    "product_id": {
      "bsonType": "int"
    },
    "name": {
      "bsonType": "string"
    },
    "category": {
      "bsonType": "object",
      "required": [
        "id",
        "slug",
        "path"
      ],
      "properties": {
        "id": {
          "bsonType": "int",
          "description": "= categories.category_id (leaf)"
        },
        "slug": {
          "bsonType": "string"
        },
        "path": {
          "bsonType": "array",
          "items": {
            "bsonType": "string"
          },
          "description": "ancestor slugs, e.g. ['fashion','dresses']"
        }
      }
    },
    "brand": {
      "bsonType": "object",
      "required": [
        "id",
        "name"
      ]
    },
    "base_price": {
      "bsonType": [
        "double",
        "int",
        "decimal"
      ]
    },
    "attributes": {
      "bsonType": "object",
      "description": "category-specific: tech specs, material, care, dimensions ..."
    },
    "variants": {
      "bsonType": "array",
      "minItems": 1,
      "items": {
        "bsonType": "object",
        "required": [
          "variant_id",
          "sku",
          "price"
        ],
        "properties": {
          "variant_id": {
            "bsonType": "int",
            "description": "= product_variants.variant_id"
          },
          "sku": {
            "bsonType": "string"
          },
          "size": {
            "bsonType": [
              "string",
              "null"
            ]
          },
          "color": {
            "bsonType": [
              "string",
              "null"
            ]
          },
          "color_family": {
            "bsonType": [
              "string",
              "null"
            ]
          },
          "price": {
            "bsonType": [
              "double",
              "int",
              "decimal"
            ]
          }
        }
      }
    },
    "options": {
      "bsonType": "object"
    },
    "media": {
      "bsonType": "object"
    },
    "created_at": {
      "bsonType": "date"
    }
  }
} } });

db.createCollection("events", { validator: { $jsonSchema: {
  "bsonType": "object",
  "required": [
    "event_id",
    "ts",
    "user_id",
    "session_id",
    "device",
    "type"
  ],
  "properties": {
    "event_id": {
      "bsonType": "string",
      "description": "unique; a re-sent event is rejected instead of counted twice"
    },
    "ts": {
      "bsonType": "date"
    },
    "user_id": {
      "bsonType": "int",
      "description": "= users.user_id"
    },
    "session_id": {
      "bsonType": "string",
      "description": "= Redis session:{id}"
    },
    "device": {
      "enum": [
        "desktop",
        "laptop",
        "tablet",
        "mobile"
      ]
    },
    "type": {
      "enum": [
        "view",
        "click",
        "search",
        "add_to_cart",
        "remove_from_cart",
        "cart_view",
        "checkout_start"
      ]
    },
    "product_id": {
      "bsonType": "int"
    },
    "variant_id": {
      "bsonType": "int"
    },
    "category": {
      "bsonType": "string"
    },
    "dwell_ms": {
      "bsonType": "int",
      "description": "time spent on the product page"
    },
    "query": {
      "bsonType": "string"
    },
    "results_count": {
      "bsonType": "int"
    },
    "source": {
      "bsonType": "string"
    },
    "position": {
      "bsonType": "int"
    },
    "quantity": {
      "bsonType": "int"
    }
  }
} } });

db.products.createIndex({ "variants.variant_id": 1 }, { unique: true, name: "variant_id_unique" });
db.events.createIndex({ event_id: 1 }, { unique: true, name: "event_id_unique" });
