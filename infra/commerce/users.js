for (const [username, database, password, role] of [
  ["catalog_service", "commerce_catalog", process.env.CATALOG_DB_PASSWORD, "readWrite"],
  ["customer_service", "commerce_customers", process.env.CUSTOMER_DB_PASSWORD, "readWrite"],
  ["order_service", "commerce_orders", process.env.ORDER_DB_PASSWORD, "readWrite"],
  ["payment_service", "commerce_payments", process.env.PAYMENT_DB_PASSWORD, "readWrite"],
  ["analytics_service", "olist", process.env.ANALYTICS_DB_PASSWORD, "read"]
]) {
  if (!password) throw new Error("Missing password for " + username);
  const target = db.getSiblingDB(database);
  if (!target.getUser(username)) {
    target.createUser({user: username, pwd: password, roles: [{role, db: database}]});
  }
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
}
