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

const v6SnapshotPublisherPassword = process.env.V6_SNAPSHOT_PUBLISHER_DB_PASSWORD;
if (!v6SnapshotPublisherPassword) {
  throw new Error("Missing V6_SNAPSHOT_PUBLISHER_DB_PASSWORD for the V6 snapshot publisher");
}
const v6SnapshotPublisherRole = "olist_v6_snapshot_publisher";
const v6SnapshotPublisherCollections = ["v6_labels", "v6_split_membership", "v6_quality_reports"];
const v6SnapshotPublisherPrivileges = v6SnapshotPublisherCollections.map(collection => ({
  resource: {db: databaseName, collection},
  actions: ["createCollection", "createIndex", "find", "insert", "listIndexes"]
}));
if (!analyticsDb.getRole(v6SnapshotPublisherRole)) {
  analyticsDb.createRole({role: v6SnapshotPublisherRole, privileges: v6SnapshotPublisherPrivileges, roles: []});
} else {
  analyticsDb.updateRole(v6SnapshotPublisherRole, {privileges: v6SnapshotPublisherPrivileges, roles: []});
}
if (!analyticsDb.getUser("v6_snapshot_publisher_service")) {
  analyticsDb.createUser({
    user: "v6_snapshot_publisher_service",
    pwd: v6SnapshotPublisherPassword,
    roles: [{role: v6SnapshotPublisherRole, db: databaseName}]
  });
} else {
  analyticsDb.updateUser("v6_snapshot_publisher_service", {
    pwd: v6SnapshotPublisherPassword,
    roles: [{role: v6SnapshotPublisherRole, db: databaseName}]
  });
}

const repairWriterPassword = process.env.REPAIR_DB_PASSWORD;
if (!repairWriterPassword) {
  throw new Error("Missing REPAIR_DB_PASSWORD for the Olist repair writer");
}
const repairWriterRole = "olist_repair_publisher";
const repairReadCollections = [
  "orders", "products", "sellers", "geo_zip", "geolocation_raw"
];
const repairWriteCollections = [
  "clean_orders", "clean_products", "clean_sellers", "clean_geo_zip", "clean_geo_city",
  "repair_log", "repair_generation_archives", "archive_clean_orders", "archive_clean_products",
  "archive_clean_sellers", "archive_clean_geo_zip", "archive_clean_geo_city", "archive_repair_log"
];
const repairWriterPrivileges = [
  {resource: {db: databaseName, collection: ""}, actions: ["listCollections"]},
  ...repairReadCollections.map(collection => ({
    resource: {db: databaseName, collection},
    // Mongo Spark's default partitioner reads storage stats for each raw input.
    actions: ["find", "listIndexes", "collStats"]
  })),
  ...["source_manifest_registry", "source_manifests"].map(collection => ({
    resource: {db: databaseName, collection},
    actions: ["find", "update"]
  })),
  ...repairWriteCollections.map(collection => ({
    resource: {db: databaseName, collection},
    actions: ["find", "insert", "update", "remove", "createCollection", "createIndex", "listIndexes", "dropCollection"]
  }))
];
if (!analyticsDb.getRole(repairWriterRole)) {
  analyticsDb.createRole({role: repairWriterRole, privileges: repairWriterPrivileges, roles: []});
} else {
  analyticsDb.updateRole(repairWriterRole, {privileges: repairWriterPrivileges, roles: []});
}
if (!analyticsDb.getUser("olist_repair_service")) {
  analyticsDb.createUser({
    user: "olist_repair_service",
    pwd: repairWriterPassword,
    roles: [{role: repairWriterRole, db: databaseName}]
  });
} else {
  analyticsDb.updateUser("olist_repair_service", {
    pwd: repairWriterPassword,
    roles: [{role: repairWriterRole, db: databaseName}]
  });
}

function ensureScopedPipelinePublisher({username, passwordEnv, roleName, readCollections, writeCollections}) {
  const publisherPassword = process.env[passwordEnv];
  if (!publisherPassword) {
    throw new Error(`Missing ${passwordEnv} for ${username}`);
  }
  const privileges = [
    {resource: {db: databaseName, collection: ""}, actions: ["listCollections"]},
    ...readCollections.map(collection => ({
      resource: {db: databaseName, collection},
      actions: ["find", "listIndexes", "collStats"]
    })),
    {resource: {db: databaseName, collection: "source_manifest_registry"}, actions: ["find", "update"]},
    {resource: {db: databaseName, collection: "source_manifests"}, actions: ["find"]},
    ...writeCollections.map(collection => ({
      resource: {db: databaseName, collection},
      actions: ["find", "insert", "update", "remove", "createCollection", "createIndex", "listIndexes", "dropCollection"]
    }))
  ];
  if (!analyticsDb.getRole(roleName)) {
    analyticsDb.createRole({role: roleName, privileges, roles: []});
  } else {
    analyticsDb.updateRole(roleName, {privileges, roles: []});
  }
  if (!analyticsDb.getUser(username)) {
    analyticsDb.createUser({
      user: username,
      pwd: publisherPassword,
      roles: [{role: roleName, db: databaseName}]
    });
  } else {
    analyticsDb.updateUser(username, {
      pwd: publisherPassword,
      roles: [{role: roleName, db: databaseName}]
    });
  }
}

ensureScopedPipelinePublisher({
  username: "olist_feature_publisher_service",
  passwordEnv: "FEATURE_PUBLISHER_DB_PASSWORD",
  roleName: "olist_feature_publisher",
  readCollections: [
    "clean_orders", "clean_products", "clean_sellers", "clean_geo_zip", "clean_geo_city"
  ],
  writeCollections: ["order_features_clean_orders"]
});

ensureScopedPipelinePublisher({
  username: "olist_precompute_publisher_service",
  passwordEnv: "PRECOMPUTE_PUBLISHER_DB_PASSWORD",
  roleName: "olist_precompute_publisher",
  readCollections: [
    "clean_orders", "clean_sellers", "clean_geo_zip", "clean_geo_city",
    "order_features_clean_orders"
  ],
  writeCollections: ["orders_view", "route_matrix", "agg_sellers", "geo_grid"]
});
