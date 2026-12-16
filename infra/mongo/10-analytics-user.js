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
} else {
  analyticsDb.updateUser(username, {roles: [{role: "read", db: databaseName}]});
}

const sourceApprovalPassword = process.env.SOURCE_APPROVAL_DB_PASSWORD;
if (!sourceApprovalPassword) {
  throw new Error("Missing SOURCE_APPROVAL_DB_PASSWORD for the Olist source-review user");
}
const sourceApprovalRole = "source_manifest_approver";
const sourceApprovalPrivileges = [
  {resource: {db: databaseName, collection: "source_manifest_registry"}, actions: ["find", "update"]},
  {resource: {db: databaseName, collection: "source_manifests"}, actions: ["find", "update"]},
  {resource: {db: databaseName, collection: "source_manifest_audit"}, actions: ["find", "insert", "createCollection"]}
];
if (!analyticsDb.getRole(sourceApprovalRole)) {
  analyticsDb.createRole({role: sourceApprovalRole, privileges: sourceApprovalPrivileges, roles: []});
} else {
  analyticsDb.updateRole(sourceApprovalRole, {privileges: sourceApprovalPrivileges, roles: []});
}
if (!analyticsDb.getUser("source_approval_service")) {
  analyticsDb.createUser({
    user: "source_approval_service",
    pwd: sourceApprovalPassword,
    roles: [{role: sourceApprovalRole, db: databaseName}]
  });
} else {
  analyticsDb.updateUser("source_approval_service", {roles: [{role: sourceApprovalRole, db: databaseName}]});
}
