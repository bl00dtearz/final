// Run once by the mongo-init container: creates the 3-node replica set rs0.
// Running it again is safe: an existing replica set is left unchanged.
try {
  rs.status();
  print("replica set rs0 already initiated");
} catch (e) {
  rs.initiate({
    _id: "rs0",
    members: [
      { _id: 0, host: "mongo1:27017" },
      { _id: 1, host: "mongo2:27017" },
      { _id: 2, host: "mongo3:27017" },
    ],
  });
  print("replica set rs0 initiated");
}
// Wait for the election, so the services can write as soon as they start.
while (!db.hello().primary) {
  print("waiting for a primary...");
  sleep(1000);
}
print("primary is " + db.hello().primary);
