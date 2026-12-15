const databaseName = process.env.MONGO_INITDB_DATABASE || "olist";
const username = "analytics_service";
const password = process.env.ANALYTICS_DB_PASSWORD;

if (!password) {
  throw new Error("Missing ANALYTICS_DB_PASSWORD for the Olist analytics user");
}

const analyticsDb = db.getSiblingDB(databaseName);
if (!analyticsDb.getUser(username)) {
  analyticsDb.createUser({
    user: username,
    pwd: password,
    roles: [{ role: "read", db: databaseName }]
  });
}
