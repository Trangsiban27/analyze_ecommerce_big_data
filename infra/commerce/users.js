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
