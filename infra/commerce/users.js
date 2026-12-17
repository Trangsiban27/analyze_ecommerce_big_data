function ensureRuntimeRole(databaseName, roleName, privileges) {
  const target = db.getSiblingDB(databaseName);
  const definition = {privileges, roles: []};
  if (!target.getRole(roleName)) target.createRole({role: roleName, ...definition});
  else target.updateRole(roleName, definition);
}

ensureRuntimeRole("commerce_orders", "order_service_runtime", [
  {resource: {db: "commerce_orders", collection: "orders"}, actions: ["find", "insert", "update", "createIndex", "createCollection"]},
  {resource: {db: "commerce_orders", collection: "carts"}, actions: ["find", "insert", "update", "createIndex", "createCollection"]},
  {resource: {db: "commerce_orders", collection: "quotes"}, actions: ["find", "insert", "createIndex", "createCollection"]},
  {resource: {db: "commerce_orders", collection: "checkout_keys"}, actions: ["find", "insert", "update", "createCollection"]},
  {resource: {db: "commerce_orders", collection: "outbox_events"}, actions: ["find", "insert", "update", "createIndex", "createCollection"]},
  {resource: {db: "commerce_orders", collection: "risk_assessments"}, actions: ["find", "insert", "update", "createIndex", "createCollection"]},
  // Administrative audit records are append-only at both the app and MongoDB boundaries.
  {resource: {db: "commerce_orders", collection: "audit_events"}, actions: ["find", "insert", "createIndex", "createCollection"]}
]);
ensureRuntimeRole("commerce_customers", "customer_service_runtime", [
  {resource: {db: "commerce_customers", collection: "accounts"}, actions: ["find", "insert", "update", "createIndex", "createCollection"]},
  {resource: {db: "commerce_customers", collection: "customers"}, actions: ["find", "insert", "update", "createIndex", "createCollection"]},
  {resource: {db: "commerce_customers", collection: "sessions"}, actions: ["find", "insert", "remove", "createIndex", "createCollection"]},
  {resource: {db: "commerce_customers", collection: "addresses"}, actions: ["find", "insert", "update", "remove", "createIndex", "createCollection"]},
  // Role-change audit is append-only at the MongoDB privilege boundary.
  {resource: {db: "commerce_customers", collection: "identity_role_audit"}, actions: ["find", "insert", "createIndex", "createCollection"]}
]);
ensureRuntimeRole("commerce_catalog", "catalog_service_runtime", [
  {resource: {db: "commerce_catalog", collection: "categories"}, actions: ["find", "insert", "update", "createIndex", "createCollection"]},
  {resource: {db: "commerce_catalog", collection: "products"}, actions: ["find", "insert", "update", "createIndex", "createCollection"]},
  {resource: {db: "commerce_catalog", collection: "sellers"}, actions: ["find", "insert", "update", "createIndex", "createCollection"]},
  {resource: {db: "commerce_catalog", collection: "catalog_listings"}, actions: ["find", "insert", "update", "createIndex", "createCollection"]},
  {resource: {db: "commerce_catalog", collection: "offers"}, actions: ["find", "insert", "update", "createIndex", "createCollection"]},
  {resource: {db: "commerce_catalog", collection: "inventory"}, actions: ["find", "insert", "update", "createIndex", "createCollection"]},
  {resource: {db: "commerce_catalog", collection: "reservations"}, actions: ["find", "insert", "update", "createIndex", "createCollection"]},
  {resource: {db: "commerce_catalog", collection: "catalog_meta"}, actions: ["find", "insert", "update", "createIndex", "createCollection"]},
  {resource: {db: "commerce_catalog", collection: "catalog_price_facets"}, actions: ["find", "insert", "remove", "createIndex", "createCollection"]},
  // Catalog mutation audit is append-only at the MongoDB privilege boundary.
  {resource: {db: "commerce_catalog", collection: "catalog_audit_events"}, actions: ["find", "insert", "createIndex", "createCollection"]}
]);
ensureRuntimeRole("commerce_payments", "payment_service_runtime", [
  {resource: {db: "commerce_payments", collection: "payments"}, actions: ["find", "insert", "update", "createIndex", "createCollection"]},
  {resource: {db: "commerce_payments", collection: "payment_webhook_events"}, actions: ["find", "insert", "createIndex", "createCollection"]},
  {resource: {db: "commerce_payments", collection: "webhook_security_events"}, actions: ["find", "insert", "createIndex", "createCollection"]},
  {resource: {db: "commerce_payments", collection: "outbox_events"}, actions: ["find", "insert", "createCollection"]}
]);

for (const [username, database, password, role, customRole] of [
  ["catalog_service", "commerce_catalog", process.env.CATALOG_DB_PASSWORD, "readWrite", "catalog_service_runtime"],
  ["customer_service", "commerce_customers", process.env.CUSTOMER_DB_PASSWORD, "readWrite", "customer_service_runtime"],
  ["order_service", "commerce_orders", process.env.ORDER_DB_PASSWORD, "readWrite", "order_service_runtime"],
  ["payment_service", "commerce_payments", process.env.PAYMENT_DB_PASSWORD, "readWrite", "payment_service_runtime"]
]) {
  if (!password) throw new Error("Missing password for " + username);
  const target = db.getSiblingDB(database);
  const assignedRoles = customRole ? [{role: customRole, db: database}] : [{role, db: database}];
  if (!target.getUser(username)) {
    target.createUser({user: username, pwd: password, roles: assignedRoles});
  } else {
    // Reconcile roles on every bootstrap so stale or manually added grants are removed.
    target.updateUser(username, {roles: assignedRoles});
  }
}

// Commerce Analytics connects to the separate Olist Mongo through ANALYTICS_MONGO_URI.
// Remove the unused legacy reader from this Commerce Mongo volume if it exists.
const legacyOlistDb = db.getSiblingDB("olist");
if (legacyOlistDb.getUser("analytics_service")) {
  legacyOlistDb.dropUser("analytics_service");
}

const adminDb = db.getSiblingDB("admin");
const analyticsPassword = process.env.COMMERCE_ANALYTICS_DB_PASSWORD;
if (!analyticsPassword) throw new Error("Missing password for commerce_analytics");
const analyticsPrivileges = [
  {resource: {db: "commerce_orders", collection: "outbox_events"}, actions: ["find"]},
  {resource: {db: "commerce_orders", collection: "risk_assessments"}, actions: ["find"]},
  {resource: {db: "commerce_payments", collection: "outbox_events"}, actions: ["find"]}
];
if (!adminDb.getRole("commerce_outbox_reader")) {
  adminDb.createRole({
    role: "commerce_outbox_reader",
    privileges: analyticsPrivileges,
    roles: []
  });
} else {
  adminDb.updateRole("commerce_outbox_reader", {privileges: analyticsPrivileges, roles: []});
}
if (!adminDb.getUser("commerce_analytics")) {
  adminDb.createUser({
    user: "commerce_analytics",
    pwd: analyticsPassword,
    roles: [{role: "commerce_outbox_reader", db: "admin"}]
  });
} else {
  adminDb.updateUser("commerce_analytics", {roles: [{role: "commerce_outbox_reader", db: "admin"}]});
}
