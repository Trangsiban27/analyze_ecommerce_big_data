const databaseName = process.env.MONGO_INITDB_DATABASE || "olist";
const username = "analytics_service";
const password = process.env.ANALYTICS_DB_PASSWORD;

if (!password) {
  throw new Error("Missing ANALYTICS_DB_PASSWORD for the Olist analytics user");
}

const analyticsDb = db.getSiblingDB(databaseName);
const analyticsReaderRole = "olist_analytics_reader";
const analyticsCollections = [
  "orders",
  "products",
  "sellers",
  "geo_zip",
  "geolocation_raw",
  "clean_orders",
  "clean_products",
  "clean_sellers",
  "clean_geo_zip",
  "clean_geo_city",
  "order_features_orders",
  "order_features_clean_orders",
  "orders_view",
  "route_matrix",
  "agg_sellers",
  "geo_grid",
  "source_manifest_registry",
  "source_manifests",
  "repair_log",
  "experiment_results",
  "shap_summary",
  "mapreduce_benchmarks",
  "mapreduce_results",
  "week7_experiments",
  "pipeline_benchmarks",
  "api_benchmarks",
  "shap_values",
  "predictions",
  "agg_monthly_revenue",
  "agg_late_by_state",
  "agg_review_by_delivery",
  "agg_low_rating_by_category",
  "agg_distance_delivery_review",
  "agg_payment_mix",
  "agg_state_comparison",
  "query_timings"
];
const analyticsReaderPrivileges = [
  {resource: {db: databaseName, collection: ""}, actions: ["listCollections"]},
  ...analyticsCollections.map(collection => ({
    resource: {db: databaseName, collection},
    actions: ["find", "listIndexes"]
  }))
];
if (!analyticsDb.getRole(analyticsReaderRole)) {
  analyticsDb.createRole({role: analyticsReaderRole, privileges: analyticsReaderPrivileges, roles: []});
} else {
  analyticsDb.updateRole(analyticsReaderRole, {privileges: analyticsReaderPrivileges, roles: []});
}
if (!analyticsDb.getUser(username)) {
  analyticsDb.createUser({
    user: username,
    pwd: password,
    roles: [{ role: analyticsReaderRole, db: databaseName }]
  });
} else {
  analyticsDb.updateUser(username, {roles: [{role: analyticsReaderRole, db: databaseName}]});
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

const mapreducePublisherPassword = process.env.MAPREDUCE_PUBLISHER_DB_PASSWORD;
if (!mapreducePublisherPassword) {
  throw new Error("Missing MAPREDUCE_PUBLISHER_DB_PASSWORD for the Olist MapReduce publisher");
}
const mapreducePublisherRole = "olist_mapreduce_publisher";
const mapreducePublisherPrivileges = [
  "mapreduce_results",
  "mapreduce_benchmarks"
].map(collection => ({
  resource: {db: databaseName, collection},
  actions: ["find", "insert", "remove", "createCollection"]
}));
if (!analyticsDb.getRole(mapreducePublisherRole)) {
  analyticsDb.createRole({role: mapreducePublisherRole, privileges: mapreducePublisherPrivileges, roles: []});
} else {
  analyticsDb.updateRole(mapreducePublisherRole, {privileges: mapreducePublisherPrivileges, roles: []});
}
if (!analyticsDb.getUser("mapreduce_publisher_service")) {
  analyticsDb.createUser({
    user: "mapreduce_publisher_service",
    pwd: mapreducePublisherPassword,
    roles: [{role: mapreducePublisherRole, db: databaseName}]
  });
} else {
  analyticsDb.updateUser("mapreduce_publisher_service", {
    pwd: mapreducePublisherPassword,
    roles: [{role: mapreducePublisherRole, db: databaseName}]
  });
}
